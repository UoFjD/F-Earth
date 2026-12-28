import json
from pathlib import Path
import re
import sys
import tempfile
import unittest
import warnings
from unittest import mock

import numpy as np
from scipy.io import netcdf_file

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_climate  # noqa: E402
import atlas_sources  # noqa: E402

PROTO_RE = re.compile(
    r'^  \{\n    type = "noise-expression",\n'
    r'    name = "([^"]+)",\n'
    r'    expression = "((?:\\.|[^"])*)",\n'
    r'    local_expressions = \{\n(.*?)\n    \},\n  \},',
    re.M | re.S)
LOCAL_RE = re.compile(r'^\s+([A-Za-z_][A-Za-z0-9_]*) = "((?:\\.|[^"])*)",$',
                      re.M)


def write_nc(path, variable, data, lat, lon, *,
             scale=None, offset=None, fill=None, typecode="f"):
    data = np.asarray(data)
    with netcdf_file(path, "w", version=1) as nc:
        nc.createDimension("time", data.shape[0])
        nc.createDimension("lat", len(lat))
        nc.createDimension("lon", len(lon))
        if scale is None and offset is None:
            values = data.astype(np.float32)
        else:
            values = np.rint(
                (data - (0.0 if offset is None else offset))
                / (1.0 if scale is None else scale)).astype(typecode)
            if fill is not None:
                values = values.copy()
                values[0, 0, 0] = fill
        var = nc.createVariable(variable, typecode, ("time", "lat", "lon"))
        var[:] = values
        if scale is not None:
            var.scale_factor = np.float64(scale)
        if offset is not None:
            var.add_offset = np.float64(offset)
        if fill is not None:
            var.missing_value = np.array(fill, dtype=typecode)
            var._FillValue = np.array(fill, dtype=typecode)
        lat_var = nc.createVariable("lat", "d", ("lat",))
        lat_var[:] = lat
        lon_var = nc.createVariable("lon", "d", ("lon",))
        lon_var[:] = lon


def parse_climate_lua(text):
    assert text.startswith("data:extend({\n")
    assert text.endswith("})\n")
    prototypes = {}
    for name, expression, body in PROTO_RE.findall(text):
        locals_ = {}
        for key, value in LOCAL_RE.findall(body):
            locals_[key] = json.loads('"' + value + '"')
        prototypes[name] = {
            "expression": json.loads('"' + expression + '"'),
            "locals": locals_,
        }
    return prototypes


def evaluate_prototype(prototype, lon, lat):
    env = {"fe_lon": float(lon), "fe_lat": float(lat)}
    functions = {
        "min": min,
        "max": max,
        "abs": abs,
        "clamp": lambda value, low, high: max(low, min(high, value)),
    }
    for key, expression in prototype["locals"].items():
        code = expression.replace("^", "**")
        env[key] = eval(code, {"__builtins__": {}}, {**functions, **env})
    code = prototype["expression"].replace("^", "**")
    return eval(code, {"__builtins__": {}}, {**functions, **env})


def synth_fields():
    lat = np.array([60.0, 0.0, -60.0], dtype=float)
    lon = np.array([0.0, 90.0, 180.0, 270.0], dtype=float)
    temperature_k = np.empty((12, 3, 4), dtype=float)
    for month in range(12):
        temperature_k[month, 0, :] = 300.0 + month
        temperature_k[month, 1, :] = 285.0 + month
        temperature_k[month, 2, :] = 270.0 + month
    precipitation = np.empty((12, 3, 4), dtype=float)
    for month in range(12):
        precipitation[month, 0, :] = (month + 1) * 1.5e-6
        precipitation[month, 1, :] = (month + 1) * 4.0e-6
        precipitation[month, 2, :] = (month + 1) * 2.0e-6
    return lat, lon, temperature_k, precipitation


def make_patch(paths, calls=None, expect_fetch=None):
    def source(data_dir, name, *, fetch=False):
        if calls is not None:
            calls.append((data_dir, name, fetch))
        if expect_fetch is not None:
            assert fetch is expect_fetch
        return paths[name]
    return source


class AtlasClimateTests(unittest.TestCase):
    def test_compile_synthetic_files_report_lua_and_determinism(self):
        lat, lon, temperature_k, precipitation = synth_fields()
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            temp_path = work / "air.nc"
            precip_path = work / "prate.nc"
            write_nc(temp_path, "air", temperature_k, lat, lon)
            write_nc(precip_path, "prate", precipitation, lat, lon)
            paths = {"temperature": temp_path, "precipitation": precip_path}
            calls = []
            filters_before = list(warnings.filters)
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch(paths, calls, expect_fetch=True)):
                with warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    lua, report = atlas_climate.compile_climate(
                        work / "data", fetch=True)
            self.assertEqual(calls, [
                (work / "data", "temperature", True),
                (work / "data", "precipitation", True),
            ])
            self.assertEqual(warnings.filters, filters_before)
            self.assertFalse(any(
                issubclass(item.category, RuntimeWarning)
                for item in caught))
            self.assertEqual(lua.startswith("data:extend({\n"), True)
            self.assertEqual(lua.endswith("})\n"), True)
            self.assertNotIn("planet", lua)
            for forbidden in ("fe_earth_fine", "fe_u", "fe_elevation",
                              "fe_coast", "fe_water", "fe_natural"):
                self.assertNotIn(forbidden, lua)
            prototypes = parse_climate_lua(lua)
            self.assertEqual(set(prototypes), {
                "fe_climate_temperature", "fe_climate_moisture"})
            self.assertEqual(lua.count('type = "noise-expression"'), 2)
            for key, size in (("temperature", (36, 19)), ("moisture", (48, 25))):
                grid = report[key]
                self.assertEqual((grid["width"], grid["height"]), size)
                self.assertTrue(0 < grid["terms"] <= size[0]*size[1])
            self.assertEqual(report["terms"], sum(report[k]["terms"]
                                                  for k in ("temperature", "moisture")))
            self.assertLessEqual(report["terms"], 1884)
            json.dumps(report, sort_keys=True)
            for name in ("fe_climate_temperature", "fe_climate_moisture"):
                locals_ = prototypes[name]["locals"]
                self.assertIn("U", locals_)
                self.assertIn("V", locals_)
                self.assertIn("fe_lon", locals_["U"])
                self.assertIn("fe_lat", locals_["V"])
            # Independent grids: 36x19 versus 48x25 node terms.
            temp = prototypes["fe_climate_temperature"]
            moist = prototypes["fe_climate_moisture"]
            self.assertTrue(any(key.startswith("u1_35")
                                for key in temp["locals"]))
            self.assertTrue(any(key.startswith("v1_18")
                                for key in temp["locals"]))
            self.assertFalse(any(key.startswith("u1_36")
                                 for key in temp["locals"]))
            self.assertTrue(any(key.startswith("u1_47")
                                for key in moist["locals"]))
            self.assertTrue(any(key.startswith("v1_24")
                                for key in moist["locals"]))
            self.assertFalse(any(key.startswith("u1_48")
                                 for key in moist["locals"]))
            # Deterministic and continuous/periodic in longitude.
            paths_same = dict(paths)
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch(paths_same)):
                lua2, report2 = atlas_climate.compile_climate(work / "data")
            self.assertEqual((lua2, report2), (lua, report))
            for name, prototype in prototypes.items():
                for lat_q in (-80.0, 0.0, 37.5, 80.0):
                    at_left = evaluate_prototype(prototype, -180.0, lat_q)
                    at_right = evaluate_prototype(prototype, 180.0, lat_q)
                    self.assertAlmostEqual(at_left, at_right, places=7)
                    near_left = evaluate_prototype(prototype, -179.999, lat_q)
                    near_right = evaluate_prototype(prototype, 179.999, lat_q)
                    self.assertLess(abs(near_left - near_right), 0.02)
                for lon_q in (-180.0, -45.0, 0.0, 123.4):
                    value = evaluate_prototype(prototype, lon_q, 12.0)
                    if name == "fe_climate_temperature":
                        self.assertGreaterEqual(value, -20.0)
                        self.assertLessEqual(value, 50.0)
                    else:
                        self.assertGreaterEqual(value, 0.0)
                        self.assertLessEqual(value, 1.0)
            # Hemisphere ordering from synthetic north/south temperature.
            north = evaluate_prototype(temp, 0.0, 80.0)
            south = evaluate_prototype(temp, 0.0, -80.0)
            self.assertGreater(north, south)

    def test_precipitation_changes_only_moisture_and_scales_offsets(self):
        lat, lon, temperature_k, precipitation = synth_fields()
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            temp_path = work / "air.nc"
            precip_path = work / "prate.nc"
            write_nc(temp_path, "air", temperature_k, lat, lon)
            write_nc(precip_path, "prate", precipitation, lat, lon)
            paths = {"temperature": temp_path, "precipitation": precip_path}
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch(paths)):
                lua, _ = atlas_climate.compile_climate(work)
                changed = dict(paths)
                wet_path = work / "wet.nc"
                write_nc(wet_path, "prate",
                         precipitation * 1.25 + 2.0e-7, lat, lon)
                changed["precipitation"] = wet_path
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch(changed)):
                lua_wet, _ = atlas_climate.compile_climate(work)
            first = parse_climate_lua(lua)
            second = parse_climate_lua(lua_wet)
            self.assertEqual(first["fe_climate_temperature"],
                             second["fe_climate_temperature"])
            self.assertNotEqual(first["fe_climate_moisture"],
                                second["fe_climate_moisture"])

            # Packed variables with scale/offset must decode identically.
            packed_temp = work / "air_packed.nc"
            packed_precip = work / "prate_packed.nc"
            write_nc(packed_temp, "air", temperature_k, lat, lon,
                     scale=0.01, offset=250.0, typecode="h")
            write_nc(packed_precip, "prate", precipitation, lat, lon,
                     scale=1.0e-8, offset=0.0, typecode="i")
            packed_paths = {
                "temperature": packed_temp,
                "precipitation": packed_precip,
            }
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch(packed_paths)):
                packed_lua, packed_report = atlas_climate.compile_climate(
                    work)
            # Encoded values are rounded to the scale grid, so verify reader
            # values directly and output determinism instead of exact match.
            decoded = atlas_climate._read_variable(
                packed_temp, "air", "temperature")
            np.testing.assert_allclose(
                decoded, np.rint(
                    (temperature_k - 250.0) / 0.01) * 0.01 + 250.0,
                rtol=0, atol=1e-6)
            self.assertLessEqual(packed_report["terms"], 1884)
            self.assertIn("fe_climate_moisture", packed_lua)

    def test_constant_residual_preserves_periodic_bilinear_values(self):
        values = np.array([[.98, .98, .98, .98], [.2, .98, .98, .5], [.98, .98, .98, .98]])
        text, count = atlas_climate._emit_grid("test", 4, 3, values)
        self.assertEqual(count, 3)
        prototype = parse_climate_lua("data:extend({\n"+text+"\n})\n")["test"]
        for lon, lat, expected in ((-180, 0, .2), (180, 0, .2), (135, 0, .35),
                                   (135, 45, .665), (179, 90, .98), (-123, -90, .98)):
            self.assertAlmostEqual(evaluate_prototype(prototype, lon, lat), expected)
        for level in (-20., 0., .98):
            text, count = atlas_climate._emit_grid("test", 4, 3, np.full((3, 4), level))
            self.assertEqual(count, int(level != 0))
            self.assertEqual(evaluate_prototype(parse_climate_lua("data:extend({\n"+text+"\n})\n")["test"], -1, 2), level)

    def test_day_weighting_integration_and_degree_conversion(self):
        temperature_k = np.empty((12, 2, 2), dtype=float)
        precipitation = np.empty((12, 2, 2), dtype=float)
        for month in range(12):
            temperature_k[month] = 273.15 + month * 2.0
            precipitation[month] = (month + 1) * 1.0e-6
        mean_c, annual_mm = atlas_climate._annual_fields(
            temperature_k, precipitation)
        days = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31],
                        dtype=float)
        expected_mean = float(
            np.dot(days, np.arange(12) * 2.0) / days.sum())
        expected_mm = float(
            np.dot(days, (np.arange(12) + 1) * 1.0e-6 * 86400.0))
        np.testing.assert_allclose(mean_c, expected_mean, atol=1e-10)
        np.testing.assert_allclose(annual_mm, expected_mm, atol=1e-8)

        temps, moisture = atlas_climate._gameplay_fields(
            np.array([[0.0, 10.0, 60.0, -100.0]]),
            np.array([[60.0, 700.0, 1.0e6, 0.0]]))
        self.assertAlmostEqual(temps[0, 0], 4.0)
        self.assertAlmostEqual(temps[0, 1], 12.2)
        self.assertAlmostEqual(temps[0, 2], 45.0)
        self.assertAlmostEqual(temps[0, 3], -20.0)
        self.assertAlmostEqual(moisture[0, 0], 0.025)
        self.assertAlmostEqual(
            moisture[0, 1], 0.025 + 0.93 * 640.0 / 870.0)
        self.assertAlmostEqual(moisture[0, 2], 0.98)
        self.assertAlmostEqual(moisture[0, 3], 0.025)

    def test_periodic_longitude_hemisphere_and_polar_clamping(self):
        lat = np.array([-60.0, 0.0, 60.0])
        lon = np.array([0.0, 90.0, 180.0, 270.0])
        values = np.array([
            [0.0, 1.0, 2.0, 3.0],
            [10.0, 11.0, 12.0, 13.0],
            [20.0, 21.0, 22.0, 23.0],
        ])
        sampled = atlas_climate._resample(values, lat, lon, 4, 3)
        np.testing.assert_allclose(
            sampled, np.array([[22.0, 23.0, 20.0, 21.0],
                               [12.0, 13.0, 10.0, 11.0],
                               [2.0, 3.0, 0.0, 1.0]]), atol=1e-10)
        # Gaussian descending latitude orientation gives the same result.
        sampled_desc = atlas_climate._resample(
            values[::-1, :], lat[::-1], lon, 4, 3)
        np.testing.assert_allclose(sampled_desc, sampled, atol=1e-10)

        # Intermediate longitudes interpolate across the +-180 seam and poles
        # clamp to the nearest observed latitude.
        two_lat = np.array([-30.0, 30.0])
        line = np.array([[1.0, 0.0, -1.0, 0.0]])
        line = np.tile(line, (2, 1))
        seam = atlas_climate._resample(line, two_lat, lon, 3, 2)
        # Targets: lat 90/30 clamped to 30; lat -90/-30 clamped to -30.
        # Longitudes for width=3: -180, -60, 60.
        np.testing.assert_allclose(
            seam[0], np.array([-1.0, 1.0 / 3.0, 1.0 / 3.0]),
            atol=1e-10)
        np.testing.assert_allclose(seam[1], seam[0], atol=1e-10)

    def test_invalid_axes_data_and_missing_values(self):
        for values, name, low, high in (
                ([0.0, 0.0], "latitude", -90, 90),
                ([0.0, 95.0], "latitude", -90, 90),
                ([0.0, -95.0], "latitude", -90, 90),
                ([0.0, float("nan")], "latitude", -90, 90),
                ([0.0, 10.0, 5.0], "latitude", -90, 90),
                ([0.0, 0.0], "longitude", -360, 360),
                ([0.0, 360.0], "longitude", -360, 360),
                ([-180.0, 180.0], "longitude", -360, 360),
                ([0.0, 10.0, 5.0], "longitude", -360, 360),
                ([0.0, 361.0], "longitude", -360, 360),
                ([], "longitude", -360, 360)):
            with self.subTest(values=values, name=name):
                with self.assertRaises(ValueError):
                    atlas_climate._validate_axis(values, name, low, high)

        lat, lon, temperature_k, precipitation = synth_fields()
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            temp_path = work / "air.nc"
            precip_path = work / "prate.nc"
            write_nc(temp_path, "air", temperature_k, lat, lon)
            write_nc(precip_path, "prate", precipitation, lat, lon)
            paths = {"temperature": temp_path, "precipitation": precip_path}

            # Axes must agree between temperature and precipitation.
            bad_lat = lat.copy()
            bad_lat[1] = 1.0
            other_precip = work / "prate_bad_axis.nc"
            write_nc(other_precip, "prate", precipitation, bad_lat, lon)
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch({
                        "temperature": temp_path,
                        "precipitation": other_precip,
                    })):
                with self.assertRaises(ValueError):
                    atlas_climate.compile_climate(work)

            # Missing and non-finite samples must fail closed.
            missing_temp = work / "air_missing.nc"
            write_nc(missing_temp, "air", temperature_k, lat, lon,
                     scale=0.01, offset=250.0, fill=-32767, typecode="h")
            with self.assertRaises(ValueError):
                atlas_climate._read_variable(
                    missing_temp, "air", "temperature")

            nan_temp = work / "air_nan.nc"
            write_nc(nan_temp, "air", temperature_k, lat, lon)
            with netcdf_file(nan_temp, "a", version=1) as nc:
                raw = nc.variables["air"]
                raw[0, 0, 0] = np.float32("nan")
            with self.assertRaises(ValueError):
                atlas_climate._read_variable(nan_temp, "air", "temperature")

            # Wrong number of bands and mismatched grid shape are rejected.
            short_temp = work / "air_11.nc"
            with netcdf_file(short_temp, "w", version=1) as nc:
                nc.createDimension("time", 11)
                nc.createDimension("lat", 3)
                nc.createDimension("lon", 4)
                var = nc.createVariable(
                    "air", "f", ("time", "lat", "lon"))
                var[:] = temperature_k[:11].astype(np.float32)
                nc.createVariable("lat", "d", ("lat",))[:] = lat
                nc.createVariable("lon", "d", ("lon",))[:] = lon
            with self.assertRaises(ValueError):
                atlas_climate._read_variable(
                    short_temp, "air", "temperature")

            wrong_shape = work / "prate_shape.nc"
            write_nc(wrong_shape, "prate", precipitation[:, :2, :], lat[:2],
                     lon)
            with mock.patch.object(
                    atlas_sources, "source",
                    side_effect=make_patch({
                        "temperature": temp_path,
                        "precipitation": wrong_shape,
                    })):
                with self.assertRaises(ValueError):
                    atlas_climate.compile_climate(work)


if __name__ == "__main__":
    unittest.main()
