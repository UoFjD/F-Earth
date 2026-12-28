from pathlib import Path
import sys
import unittest

import numpy as np
import shapely as sh

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_canals as canals
from vector_coast import winding_edges


class CanalTests(unittest.TestCase):
    def test_reversed_and_disjoint_parts(self):
        parts = [[(.1, 0), (0, 0)], [(.101, 0), (.2, .1)]]
        line = canals.stitch(parts)
        self.assertEqual((line[0], line[-1]), ((0., 0.), (.2, .1)))
        with self.assertRaisesRegex(ValueError, "gap"):
            canals.stitch([parts[0], [(.12, 0), (.21, .15)]])

    def test_outlets_pass_through_land_to_open_water(self):
        land = sh.box(-.2, -1., .2, 1.)
        path = [(-.1, .01), (.1, -.01)]
        result = canals.connect(path, winding_edges(land))
        self.assertLess(result[0][0], -.26)
        self.assertGreater(result[-1][0], .26)
        self.assertEqual(result[1:-1], path)

    def test_inland_water_is_not_an_outlet(self):
        land = sh.box(-.5, -1., .5, 1.).difference(sh.box(-.13, -.15, .14, .12))
        edges = winding_edges(land)
        x = np.linspace(-.58, .58, 37)
        y = np.linspace(-.4, .4, 23)
        np.testing.assert_array_equal(canals.land_grid(edges, x, y),
                                      sh.contains_xy(land, x[None, :], y[:, None]))
        with self.assertRaisesRegex(ValueError, "outlets"):
            canals.connect([(-.05, 0), (.04, 0)], edges)


if __name__ == "__main__":
    unittest.main()
