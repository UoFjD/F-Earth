"""The runtime experiment can flood an overestimate, but must not hide lost land."""
from pathlib import Path
import sys
import unittest

import shapely as sh

sys.path.insert(0, str(Path(__file__).parent / "m4"))
from coast_delta import delta_index, lua_index, outer_coast


class CoastDeltaTests(unittest.TestCase):
    def test_outward_chord_cannot_swallow_island_or_fill_lake(self):
        island = sh.Polygon([(0, 0), (4, 0), (4, 4), (2, 3.7), (0, 4)],
                            holes=[[(1, 1), (2, 1), (2, 2), (1, 2)]])
        expanded = outer_coast(island, .35)
        self.assertTrue(expanded.covers(island))
        self.assertGreater(expanded.area, island.area)
        self.assertFalse(expanded.covers(sh.Point(1.5, 1.5)))
        offshore = sh.box(1.9, 3.85, 2.1, 3.95)
        together = sh.MultiPolygon([island, offshore])
        self.assertTrue(outer_coast(together, .35).equals(together))

    def test_index_tracks_sign_holes_and_both_sides_of_zero(self):
        land = sh.box(-.5, -.5, .5, .5)
        patches, cells = delta_index(land, sh.box(-.25, -.25, .25, .25))
        self.assertEqual(len(patches), 1)
        self.assertEqual(patches[0][0], 1)
        self.assertEqual(len(patches[0]), 5+4*5)  # two vertical edges per ring
        self.assertEqual(cells[-4097], [1])
        self.assertEqual(cells[4097], [1])
        self.assertIn("b[-4097]={p[1]}", lua_index(patches, cells))
        flood, _ = delta_index(sh.box(-.25, -.25, .25, .25), land)
        self.assertEqual(flood[0][0], -1)
        self.assertEqual(delta_index(land, land), ([], {}))
