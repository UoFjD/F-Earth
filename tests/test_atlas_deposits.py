import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np
from shapely.geometry import box

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_deposits as deposits
import snapshot_uranium


class DepositTests(unittest.TestCase):
    def test_capacity_is_not_a_positive_production_report(self):
        def rows(values):
            return {"features": [{"properties": {
                "status": "operating", "location-accuracy": "",
                "Longitude": x, "Latitude": 10, "prod-coal": value,
                "prod-oil": value, "capacity": 8}}
                for x, value in enumerate(values)]}

        data = rows([0, "0.00", " 0 ", -1, "invalid", None, "", "  ", "0.25"])
        self.assertEqual(list(deposits.gem_sites(data, "coal")), [
            (5, 10, 8), (6, 10, 8), (7, 10, 8), (8, 10, .25)])
        self.assertEqual(list(deposits.gem_sites(data, "oil")), [(8, 10, .25)])

    def test_reviewed_ids_are_layer_specific_and_cannot_move_a_point(self):
        p = {"status": "operating", "location-accuracy": "exact",
             "Longitude": 118, "Latitude": 33, "capacity": 2, "prod-coal": 3}
        data = {"features": [{"properties": dict(p, **{"project-id": key})}
                             for key in ("P100000128342", "valid")]}
        self.assertEqual(len(list(deposits.gem_sites(data, "iron"))), 1)
        self.assertEqual(len(list(deposits.gem_sites(data, "coal"))), 2)

    def test_candidate_needs_land_on_both_shorelines_before_ranking(self):
        sites = [(-4, 0, 200), (0, 0, 2), (4, 0, 100), (2, 0, 7)]
        coasts = (box(-5, -1, 2, 1), box(-1, -1, 5, 1))
        chosen = deposits.select(sites, np.ones((8, 16)), 3, coasts=coasts)
        self.assertEqual(chosen, [(0, 0)])

    def test_operating_sites_and_coal_capacity_fallback(self):
        def feature(**values):
            p = {"Longitude": "2.6", "Latitude": "-8.2", "status": "operating",
                 "location-accuracy": "exact", "prod-coal": 3, "capacity": 8}
            return {"properties": {**p, **values}}

        data = {"features": [
            feature(status="closed"), feature(**{"location-accuracy": "country-level only"}),
            feature(Latitude=None), feature(**{"prod-coal": "nan", "capacity": -1}),
            feature(**{"prod-coal": None}), feature()]}
        self.assertEqual(list(deposits.gem_sites(data, "coal")), [(2.6, -8.2, 8), (2.6, -8.2, 3)])
        with self.assertRaises(ValueError):
            deposits.site(999, 0, 2)

    def test_land_filter_and_spherical_separation(self):
        land = np.ones((180, 360))
        land[90, 180] = -1
        sites = [(0, 0, 1000), (179.9, 0, 70), (-179.9, 0, 50), (179.9, 0, 40),
                 (4, -40, 2), (15, 52, 5)]
        chosen = deposits.select(sites, land, 8)
        self.assertEqual(chosen, deposits.select(sites[::-1], land, 8))
        self.assertEqual(chosen[0], (179.9, 0))
        self.assertEqual(set(chosen), {(179.9, 0), (4, -40), (15, 52)})
        with self.assertRaises(ValueError):
            deposits.select(sites, -np.ones_like(land), 2)

    def test_longitude_pruning_preserves_every_reachable_district(self):
        for site in (-180., -178.5, -174.5, -174.49, -30., 0., 174.49, 177., 180.):
            code = deposits._offset(site)
            self.assertEqual("360 -" in code, abs(site) >= 174.5)
            for x in (-180, -179.5, -176, -41, 0, 167, 177, 179.99):
                dx = abs(x - site)
                exact = min(dx, 360-dx)
                proposed = abs(eval(code, {"__builtins__": {}},
                                    {"abs": abs, "min": min, "fe_lon": x}))
                for scale in (30, 150, 450, 5500):
                    reach = min(max(3.5*scale, 160), 1800)
                    self.assertAlmostEqual(min(reach, proposed*scale), min(reach, exact*scale))

    def test_distances_and_counts(self):
        samples = {key: [(179.98, -1, 2), (-50, 5, 1)] for key in deposits.LIMITS}
        with patch.object(deposits, "raw_sites", return_value=samples) as read:
            lua, info = deposits.compile_deposits("cache", np.ones((2, 4)), fetch=True)
            read.assert_called_once_with("cache", fetch=True)
        for key in deposits.LIMITS:
            self.assertIn(f'fe_ore_{key}_distance', lua)
            self.assertEqual(info[key], dict(source_sites=2, centres=2, north=1, south=1))
        self.assertIn("360 - abs(fe_lon", lua)
        self.assertNotIn("fe_earth", lua)
        self.assertLessEqual(sum(deposits.LIMITS.values()), 600)

    def test_primary_deposits_follow_scale_and_source_rank(self):
        sites = [(float(i), 0.) for i in range(80)]
        scores = {p: i + 1 for i, p in enumerate(sites)}
        tiers = deposits.deposit_tiers(sites, scores, 16)
        self.assertEqual(len(tiers), len(sites))
        self.assertEqual(tiers[-1], 32)
        self.assertEqual(sum(t <= 32 for t in tiers), 16)
        self.assertEqual(sum(t <= 64 for t in tiers), 64)
        self.assertEqual(sum(t <= 128 for t in tiers), 80)
        self.assertGreater(tiers[-2], tiers[-1])
        self.assertEqual(tiers, deposits.deposit_tiers(sites, dict(reversed(list(scores.items()))), 16))
        # Equal grades are common for uranium. Preserve the input's spatial tie break.
        equal = deposits.deposit_tiers(sites, dict.fromkeys(sites, 1), 6)
        self.assertEqual(equal[0], 32)
        self.assertEqual(sum(t <= 32 for t in equal), 6)

    def test_global_core_footprint_scales_with_area(self):
        for key, (target, radius) in deposits.PRIMARY.items():
            count = deposits.LIMITS[key]
            sites = [(i * 2 - 150., 0.) for i in range(count)]
            levels = deposits.deposit_tiers(sites, dict.fromkeys(sites, 1.), target)
            for scale in deposits.SCALES:
                n = sum(level <= scale for level in levels)
                r = radius * max(1, scale / 32 * (target / count)**0.5)
                relative = n * r**2 / scale**2 / (target * radius**2 / 32**2)
                self.assertAlmostEqual(relative, 1, delta=.03, msg=(key, scale))
            self.assertEqual(n, count)

    def test_wikidata_query_and_ambiguous_sites(self):
        payload = json.loads(deposits.WIKIDATA.read_bytes())
        self.assertEqual(payload["query"], snapshot_uranium.QUERY)
        self.assertEqual(len(payload["mines"]), len({i for i, _, _ in payload["mines"]}))
        points = [("Q1", "1 2"), ("Q1", "1 2"), ("Q2", "2 4"), ("Q2", "2 8"), ("Q3", "200 18")]
        data = [{"site": {"value": "http://www.wikidata.org/entity/" + key},
                 "coord": {"value": "Point(" + xy + ")"}} for key, xy in points]
        self.assertEqual(snapshot_uranium.normalize(data), [["Q1", 1., 2.]])
        with self.assertRaises(ValueError):
            snapshot_uranium.normalize(data[2:])
