import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

import numpy as np
from scipy.ndimage import gaussian_filter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_relief  # noqa: E402
import terra_segments as ts  # noqa: E402

PROTO_RE = re.compile(
    r'^  \{\n    type = "noise-expression",\n'
    r'    name = "([^"]+)",\n'
    r'    expression = "((?:\\.|[^"])*)",\n'
    r'(.*?)^  \},',
    re.M | re.S)
LOCAL_RE = re.compile(r'^\s+([A-Za-z_][A-Za-z0-9_]*) = "((?:\\.|[^"])*)",$',
                      re.M)


class FakeDataset:
    def __init__(self, raw, *, scales=(0.5,), offsets=(-100.0,),
                 count=1, width=2160, height=1080,
                 bounds=(-180.0, -90.0, 180.0, 90.0),
                 transform=None, missing=None):
        self.raw = raw
        self.scales = scales
        self.offsets = offsets
        self.count = count
        self.width = width
        self.height = height
        self.bounds = bounds
        self.transform = (
            SimpleNamespace(a=1.0 / 6.0, b=0.0, c=-180.0,
                            d=0.0, e=-1.0 / 6.0, f=90.0)
            if transform is None else transform)
        self.missing = missing
        self.entered = 0
        self.exited = 0

    def __enter__(self):
        self.entered += 1
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.exited += 1
        return False

    def read(self, band=1, masked=False):
        if band != 1:
            raise IndexError(band)
        data = self.raw
        if self.missing is not None:
            mask = np.zeros(data.shape, dtype=bool)
            mask[self.missing] = True
            result = np.ma.array(data, mask=mask)
        else:
            result = np.ma.array(data, mask=False)
        return result if masked else np.asarray(data)


def ridge_raw():
    raw = np.zeros((1080, 2160), dtype=np.int16)
    # scale 0.5, offset -100 -> raw 3800 decodes to 1800 m.
    raw[35:40, 15:75] = 3800
    raw[1000:1005, 800:860] = 3800
    return raw


def parse_prototypes(text):
    assert text.startswith("data:extend({\n")
    assert text.endswith("})\n")
    prototypes = {}
    for name, expression, body in PROTO_RE.findall(text):
        locals_ = {}
        if "local_expressions = {" in body:
            block = body.split("local_expressions = {", 1)[1]
            block = block.split("\n    },", 1)[0]
            for key, value in LOCAL_RE.findall(block):
                locals_[key] = json.loads('"' + value + '"')
        prototypes[name] = {
            "expression": json.loads('"' + expression + '"'),
            "locals": locals_,
            "body": body,
        }
    return prototypes


def evaluate_bank(prototype, lon, lat, *, scale=270.0):
    env = {
        "fe_lon": float(lon),
        "fe_lat": float(lat),
        "fe_scale": float(scale),
        "x": 0.0, "y": 0.0, "map_seed": 42,
    }

    def clamp(value, low, high):
        return min(high, max(low, value))

    def axis_seg(px, py, ax, ay, m, lo, hi, fac):
        dx, dy = px - ax, py - ay
        p = dx + m * dy
        along = p - clamp(p, lo, hi)
        off = dy - m * dx
        return (along * along + off * off) * fac

    functions = {
        "min": min, "max": max, "abs": abs, "clamp": clamp,
        "sqrt": math.sqrt, "axis_seg": axis_seg,
        "basis_noise": lambda *args: 0.0,
    }
    for key, expression in prototype["locals"].items():
        code = expression.replace("^", "**")
        env[key] = eval(code, {"__builtins__": {}}, {**functions, **env})
    code = prototype["expression"].replace("^", "**")
    return eval(code, {"__builtins__": {}}, {**functions, **env})


def peak(block_row, block_col, row, col, salience=600.0, height=500.0):
    return atlas_relief.Peak(
        block_row, block_col, row, col, salience, height)


def link(start, end, score, midlat=0.0):
    return atlas_relief.Link(start, end, score, midlat)


class AtlasReliefTests(unittest.TestCase):
    def test_compile_synthetic_relief_reader_report_and_output(self):
        raw = ridge_raw()
        raw_before = raw.copy()
        with tempfile.TemporaryDirectory() as work:
            data_dir = Path(work) / "data"
            data_dir.mkdir()
            fake = FakeDataset(raw)
            lua, report = None, None
            with mock.patch.object(
                    atlas_relief.atlas_sources, "source",
                    return_value=Path(work) / "earth_relief.grd") as source, \
                    mock.patch.object(
                        atlas_relief.rasterio, "open",
                        return_value=fake):
                lua, report = atlas_relief.compile_relief(
                    data_dir, fetch=True)
                lua2, report2 = atlas_relief.compile_relief(data_dir)
            source.assert_any_call(data_dir, "relief", fetch=True)
            source.assert_any_call(data_dir, "relief", fetch=False)
            self.assertEqual((lua2, report2), (lua, report))
            self.assertEqual(fake.entered, 2)
            self.assertEqual(fake.exited, 2)
        np.testing.assert_array_equal(raw, raw_before)
        self.assertEqual(lua.startswith("data:extend({\n"), True)
        self.assertEqual(lua.endswith("})\n"), True)
        self.assertEqual(lua.count('type = "noise-expression"'), 1)
        prototypes = parse_prototypes(lua)
        self.assertEqual(set(prototypes), {"fe_ridge_bank"})
        bank = prototypes["fe_ridge_bank"]
        self.assertEqual(set(bank["locals"]), {"X", "Y"})
        self.assertIn(ts.AXIS_SEG_FN, bank["body"])
        self.assertNotIn(ts.SEG_FN, bank["body"])
        self.assertEqual(lua.count("axis_seg("), report["segments"])
        self.assertEqual(
            len(re.findall(r"(?<!axis_)seg\(", lua)), 0)
        self.assertEqual(lua.count("basis_noise("), 2)
        self.assertEqual(report["terms"], report["segments"] + 2)
        self.assertLessEqual(report["terms"], 622)
        self.assertLessEqual(report["segments"], 620)
        self.assertGreater(report["segments"], 0)
        self.assertEqual(
            report["strong"] + report["weak"], report["segments"])
        self.assertEqual(
            report["hemispheres"]["north"]
            + report["hemispheres"]["south"], report["segments"])
        self.assertGreater(report["hemispheres"]["north"], 0)
        self.assertGreater(report["hemispheres"]["south"], 0)
        self.assertIn("0.095", bank["expression"])
        self.assertIn("0.055", bank["expression"])
        self.assertIn("min(", bank["expression"])
        self.assertIn("max(", bank["expression"])
        json.dumps(report, sort_keys=True)

        # No unwanted terrain/water/coast/elevation dependencies.
        for token in ("fe_earth", "fe_coast", "fe_elevation", "fe_water",
                      "fe_river", "fe_climate", "geology", "moisture"):
            self.assertNotIn(token, lua)
        for key in ("X", "Y"):
            expression = bank["locals"][key]
            self.assertIn("basis_noise(x / 40.0, y / 40.0, map_seed,",
                          expression)
            self.assertIn("/ fe_scale", expression)
        self.assertIn("fe_lon + 6.5 *", bank["locals"]["X"])
        self.assertIn("fe_lat + 6.5 *", bank["locals"]["Y"])
        self.assertNotEqual(
            bank["locals"]["X"].split("basis_noise(")[1],
            bank["locals"]["Y"].split("basis_noise(")[1])

        # The standalone field is positive on a selected link and negative far
        # from every selected link when the warp is neutralised.
        selected = None
        with mock.patch.object(
                atlas_relief.atlas_sources, "source",
                return_value=Path(work) / "earth_relief.grd"), \
                mock.patch.object(
                    atlas_relief.rasterio, "open", return_value=FakeDataset(raw)):
            selected = atlas_relief.select_segments(data_dir)
        self.assertEqual(len(selected), report["segments"])
        self.assertEqual(
            sum(1 for item in selected
                if item["coefficient"] == 0.095), report["strong"])
        self.assertEqual(
            sum(1 for item in selected
                if item["coefficient"] == 0.055), report["weak"])
        for item in selected:
            lon1, lat1 = item["start"]
            lon2, lat2 = item["end"]
            self.assertLess(abs(lon1 - lon2), 180.0)
            self.assertGreater(
                evaluate_bank(bank, lon1, lat1), 0.0)
        end = selected[0]["end"]
        self.assertLess(evaluate_bank(bank, 0.0, 0.0), 0.0)
        self.assertGreater(evaluate_bank(bank, end[0], end[1]), 0.0)

        # Flat relief emits the neutral negative field with two warp makes and
        # no segment function.
        flat = FakeDataset(np.zeros((1080, 2160), dtype=np.int16))
        with mock.patch.object(
                atlas_relief.atlas_sources, "source",
                return_value=Path(work) / "flat.grd"), \
                mock.patch.object(
                    atlas_relief.rasterio, "open", return_value=flat):
            flat_lua, flat_report = atlas_relief.compile_relief(data_dir)
        self.assertEqual(flat_report["segments"], 0)
        self.assertEqual(flat_report["terms"], 2)
        self.assertNotIn("seg(", flat_lua)
        self.assertNotIn("axis_seg(", flat_lua)
        self.assertNotIn("local_functions", flat_lua)
        flat_bank = parse_prototypes(flat_lua)["fe_ridge_bank"]
        self.assertEqual(flat_bank["expression"], "-1000")
        self.assertLess(evaluate_bank(flat_bank, 0.0, 0.0), 0.0)

    def test_reader_scale_offset_bounds_and_failures(self):
        raw = np.zeros((1080, 2160), dtype=np.int16)
        raw[0, 0] = 5000
        raw[0, 1] = 100
        raw[0, 2] = 3800
        z = atlas_relief._read_relief(FakeDataset(raw))
        self.assertAlmostEqual(z[0, 0], 2400.0)
        self.assertEqual(z[0, 1], 0.0)
        self.assertAlmostEqual(z[0, 2], 1800.0)
        self.assertEqual(np.count_nonzero(z), 2)

        # Different valid finite scale/offset are also decoded from the
        # dataset rather than hardcoded.
        raw2 = np.zeros((1080, 2160), dtype=np.float64)
        raw2[4, 5] = 10.0
        fake2 = FakeDataset(raw2, scales=(2.0,), offsets=(3.0,))
        z2 = atlas_relief._read_relief(fake2)
        self.assertAlmostEqual(z2[4, 5], 23.0)

        base = dict(
            raw=np.zeros((1080, 2160), dtype=np.float32))
        cases = [
            FakeDataset(base["raw"], count=2),
            FakeDataset(np.zeros((10, 10), dtype=np.float32),
                        width=10, height=10),
            FakeDataset(base["raw"], bounds=(-180, -80, 180, 90)),
            FakeDataset(base["raw"], transform=SimpleNamespace(
                a=1.0 / 6.0, b=0.0, c=-180.0,
                d=0.0, e=1.0 / 6.0, f=-90.0)),
            FakeDataset(base["raw"], scales=(0.5, 0.5)),
            FakeDataset(base["raw"], offsets=(float("nan"),)),
            FakeDataset(base["raw"], scales=(float("inf"),)),
            FakeDataset(base["raw"], missing=(0, 0)),
            FakeDataset(np.full((1080, 2160), np.nan, dtype=np.float32)),
        ]
        for dataset in cases:
            with self.subTest(dataset=dataset):
                with self.assertRaises(ValueError):
                    atlas_relief._read_relief(dataset)

    def test_flat_fields_thresholds_peak_choice_and_smoothing(self):
        flat = np.zeros((60, 90), dtype=float)
        h, mean, sd, salience = atlas_relief._compute_fields(flat)
        np.testing.assert_array_equal(h, flat)
        np.testing.assert_array_equal(mean, flat)
        np.testing.assert_array_equal(sd, flat)
        np.testing.assert_array_equal(salience, flat)
        self.assertEqual(atlas_relief._find_peaks(h, salience), [])
        self.assertEqual(
            atlas_relief._select_from_fields(flat, h, salience), [])

        # Salience formula and smoothing modes match the documented fields.
        z = np.zeros((30, 30), dtype=float)
        z[5:8, 6:9] = 1700.0
        h, mean, sd, salience = atlas_relief._compute_fields(z)
        h_ref = gaussian_filter(z, 1.3, mode=("nearest", "wrap"))
        mean_ref = gaussian_filter(z, 8.0, mode=("nearest", "wrap"))
        sd_ref = np.sqrt(np.maximum(
            0.0, gaussian_filter(z * z, 8.0, mode=("nearest", "wrap"))
            - mean_ref ** 2))
        sal_ref = np.maximum(
            0.0, 0.75 * (h_ref - mean_ref)
            + 0.12 * np.minimum(2400.0, h_ref) + 0.6 * sd_ref)
        np.testing.assert_allclose(h, h_ref, atol=1e-12)
        np.testing.assert_allclose(mean, mean_ref, atol=1e-12)
        np.testing.assert_allclose(sd, sd_ref, atol=1e-12)
        np.testing.assert_allclose(salience, sal_ref, atol=1e-12)

        # Height threshold is strict >350, salience threshold inclusive >=450.
        h = np.zeros((15, 45), dtype=float)
        s = np.zeros((15, 45), dtype=float)
        h[2, 2], s[2, 2] = 350.0, 900.0
        h[2, 17], s[2, 17] = 350.1, 449.99
        h[2, 32], s[2, 32] = 350.1, 450.0
        peaks = atlas_relief._find_peaks(h, s)
        self.assertEqual([(p.row, p.col) for p in peaks], [(2, 32)])

        # Strongest salience wins, ties prefer height then earlier row/col.
        h = np.zeros((15, 15), dtype=float)
        s = np.zeros((15, 15), dtype=float)
        h[4, 4], s[4, 4] = 800.0, 500.0
        h[5, 5], s[5, 5] = 600.0, 700.0
        peak_item = atlas_relief._find_peaks(h, s)[0]
        self.assertEqual((peak_item.row, peak_item.col), (5, 5))
        s[5, 5] = 500.0
        peak_item = atlas_relief._find_peaks(h, s)[0]
        self.assertEqual((peak_item.row, peak_item.col), (4, 4))

    def test_path_height_sea_rejection_distance_and_dateline(self):
        h = np.full((30, 30), 500.0)
        z = np.ones((30, 30), dtype=float)
        s = np.full((30, 30), 600.0)
        left = peak(0, 0, 7, 7)
        right = peak(0, 1, 7, 22)
        links = atlas_relief._link_candidates([left, right], z, h, s)
        self.assertEqual(len(links), 1)
        self.assertAlmostEqual(
            links[0].score,
            600.0 * math.cos(math.radians(
                (90 - 7.5 / 6 + 90 - 7.5 / 6) / 2)) ** 0.8,
            places=5)

        rows, cols = atlas_relief._segment_samples(7, 7, 7, 22)
        self.assertEqual(len(rows), 11)
        # Cross-sea sample rejects the link.
        sea_z = z.copy()
        sea_z[rows[5], cols[5]] = 0.0
        self.assertEqual(
            atlas_relief._link_candidates([left, right], sea_z, h, s), [])
        # Low path sample rejects; exactly 220 m and positive land pass.
        low_h = h.copy()
        low_h[rows[4], cols[4]] = 219.9
        self.assertEqual(
            atlas_relief._link_candidates([left, right], z, low_h, s), [])
        edge_h = h.copy()
        edge_h[rows[4], cols[4]] = 220.0
        edge_z = z.copy()
        edge_z[rows[4], cols[4]] = 1e-9
        self.assertEqual(len(atlas_relief._link_candidates(
            [left, right], edge_z, edge_h, s)), 1)

        # Distance limit rejects far peaks in adjacent blocks.
        far_right = peak(0, 1, 29, 29)
        self.assertEqual(atlas_relief._link_candidates(
            [left, far_right], z, h, s), [])

        # Full-width longitude blocks never connect block 0 to block 143.
        dateline_h = np.full((30, 2160), 500.0)
        dateline_z = np.ones((30, 2160), dtype=float)
        dateline_s = np.full((30, 2160), 600.0)
        west = peak(0, 0, 7, 7)
        east = peak(0, 143, 7, 2152)
        neighbor = peak(0, 1, 7, 22)
        links = atlas_relief._link_candidates(
            [west, east, neighbor], dateline_z, dateline_h, dateline_s)
        self.assertEqual(len(links), 1)
        pairs = {
            (link.start_peak.block_row, link.start_peak.block_col,
             link.end_peak.block_row, link.end_peak.block_col)
            for link in links
        }
        self.assertEqual(pairs, {(0, 0, 0, 1)})

    def test_greedy_angle_degree_polar_rank_and_budget(self):
        # Positive dot with incumbent edge is an acute turn and is rejected.
        a = peak(0, 0, 10, 0)
        b = peak(0, 1, 10, 10)
        c_sharp = peak(0, 2, 10, 5)
        c_straight = peak(0, 2, 10, 20)
        c_right = peak(1, 2, 0, 10)
        self.assertTrue(atlas_relief._acute_turn(b, a, c_sharp))
        self.assertFalse(atlas_relief._acute_turn(b, a, c_straight))
        self.assertFalse(atlas_relief._acute_turn(b, a, c_right))
        selected = atlas_relief._greedy_select([
            link(a, b, 100.0), link(b, c_sharp, 90.0)])
        self.assertEqual(len(selected), 1)
        selected = atlas_relief._greedy_select([
            link(a, b, 100.0), link(b, c_straight, 90.0)])
        self.assertEqual(len(selected), 2)
        selected = atlas_relief._greedy_select([
            link(a, b, 100.0), link(b, c_right, 90.0)])
        self.assertEqual(len(selected), 2)

        # Endpoint degree cannot exceed two.
        d = peak(2, 0, 20, 10)
        selected = atlas_relief._greedy_select([
            link(a, b, 100.0), link(b, c_right, 90.0),
            link(b, d, 80.0)])
        self.assertEqual(len(selected), 2)
        degrees = {}
        for item in selected:
            for endpoint in (item.start_peak, item.end_peak):
                degrees[endpoint] = degrees.get(endpoint, 0) + 1
        self.assertTrue(all(value <= 2 for value in degrees.values()))

        # Polar cosine correction lowers equal-salience scores near the pole.
        polar_h = np.full((1080, 60), 500.0)
        polar_z = np.ones((1080, 60), dtype=float)
        polar_s = np.full((1080, 60), 600.0)
        north = atlas_relief._link_candidates(
            [peak(0, 0, 7, 7), peak(0, 1, 7, 22)],
            polar_z, polar_h, polar_s)[0]
        equatorial = atlas_relief._link_candidates(
            [peak(36, 0, 540, 7), peak(36, 1, 540, 22)],
            polar_z, polar_h, polar_s)[0]
        self.assertGreater(equatorial.score, north.score)
        equator_mid_lat = 90.0 - 540.5 / 6.0
        self.assertAlmostEqual(
            equatorial.score,
            600.0 * math.cos(math.radians(equator_mid_lat)) ** 0.8,
            places=5)
        self.assertLess(north.score, equatorial.score)

        # Greedy budget cap and deterministic tie/order handling.
        many = []
        for index in range(700):
            start = peak(2 * index, 0, index, 0)
            end = peak(2 * index, 1, index, 10)
            many.append(link(start, end, 1000.0 - index))
        forward = atlas_relief._greedy_select(many)
        backward = atlas_relief._greedy_select(list(reversed(many)))
        self.assertEqual(len(forward), 620)
        self.assertEqual(forward, backward)

        equal = [
            link(peak(1, 0, 1, 0), peak(1, 1, 1, 10), 5.0),
            link(peak(0, 2, 0, 20), peak(2, 2, 2, 20), 5.0),
        ]
        self.assertEqual(
            atlas_relief._greedy_select(equal),
            atlas_relief._greedy_select(list(reversed(equal))))

    def test_strength_split_and_budget_helpers(self):
        self.assertEqual(atlas_relief._split_strength([]), ([], []))
        self.assertEqual(
            atlas_relief._split_strength([0, 1, 2, 3]),
            ([0, 1], [2, 3]))
        self.assertEqual(
            atlas_relief._split_strength([0, 1, 2]),
            ([0], [1, 2]))
        self.assertEqual(
            atlas_relief._split_strength([0]), ([0], []))


if __name__ == "__main__":
    unittest.main()
