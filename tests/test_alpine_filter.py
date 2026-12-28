"""Climate culling must cover a complete warped segment at any supported scale."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_relief as ridges


def segment(row, col):
    a = ridges.Peak(0, 0, row, col, 900, 1800)
    b = ridges.Peak(0, 1, row + 1, col + 9, 900, 1800)
    return ridges.Link(a, b, 10., 20.)


class AlpineFilterTests(unittest.TestCase):
    def test_entire_support_and_all_grid_knots_are_checked(self):
        grid = np.full((19, 36), 25.)
        grid[9, 18] = 19.
        # Both segment endpoints are hot, the middle crosses a cold grid node.
        self.assertTrue(ridges.needs_snow((-9, 0), (9, 0), grid))
        self.assertTrue(ridges.needs_snow((3.7, 0), (4, 0), grid))
        self.assertFalse(ridges.needs_snow((5, 0), (6, 0), grid))
        grid[9, 0] = 12.
        self.assertTrue(ridges.needs_snow((179, 0), (179.9, 0), grid))
        self.assertTrue(ridges.needs_snow((-179, 0), (-179.9, 0), grid))

    def test_support_bounds_cover_every_scale_and_both_strengths(self):
        for s in (30, 90, 150, 270, 450, 600, 900, 1800, 2700, 5500):
            for c in (ridges.STRENGTH_WEAK, ridges.STRENGTH_STRONG):
                max_radius = .28 + (ridges.WARP_TILES + min(46, max(5, c*s))) / s
                self.assertLess(max_radius, ridges.SNOW_MARGIN)
        for heat, expected in ((-11, False), (-10, True), (3, True), (21, True), (22, False)):
            self.assertEqual(ridges.needs_snow((3,1), (4,1), np.full((19,36), heat)), expected)

    def test_export_keeps_all_cliffs_without_duplicating_segments(self):
        grid = np.full((19, 36), 26.)
        grid[9, 18] = 4.
        links = [segment(540, 520), segment(540, 1079), segment(541, 1084), segment(540, 222)]
        with patch.object(ridges, "_extract_links", return_value=links):
            lua, stats = ridges.compile_relief(".", temperature=grid)
        self.assertEqual((stats["segments"], stats["snow_segments"]), (4, 2))
        self.assertEqual(lua.count("axis_seg("), 4)
        self.assertEqual(lua.count("basis_noise("), 2)
        self.assertIn('name = "fe_snow_bank"', lua)
        self.assertIn('name = "fe_ridge_bank"', lua)
        self.assertEqual(stats["terms"], 6)
        self.assertIn("0.095", lua)
        self.assertIn("0.055", lua)

    def test_uniform_climates_keep_the_original_cliff_set(self):
        links = [segment(400, 500), segment(510, 1077)]
        for temp, count in ((-12, 0), (24, 0), (10, 2)):
            text, kept = ridges._emit_lua(links, np.full((19, 36), temp))
            self.assertEqual(kept, count)
            self.assertEqual(text.count("axis_seg("), len(links))
            snow, cliffs = text.split('name = "fe_ridge_bank"')
            self.assertEqual(snow.count("axis_seg("), count)
            self.assertEqual("fe_snow_bank" in cliffs, bool(count))
