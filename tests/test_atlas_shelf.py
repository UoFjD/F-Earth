"""Guard the separation of optional depth hints and the signed coastline."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import atlas_shelf as shelf


class AtlasShelfTests(unittest.TestCase):
    def test_hint_endpoints_never_participate_in_winding(self):
        # The two unjoined words must not overwrite a real vertex or connect
        # to it. An even-length prefix needs a blank before the odd start.
        real = [1023, 2**21-1]
        index = {(0, 0): real}
        direct = {(0, 0): [(2.2, 3, 4, 5), (1023, 0, 1023, 6)],
                  (1, 1): [(1, 2, 3, 4)]}
        result, added = shelf.supplement(index, direct)
        self.assertEqual(added, 2)
        self.assertEqual(result[0, 0], [1023, 2**21-1, 0, 3074, 5124])
        self.assertEqual(result[1, 1], [0, 2049, 4099])
        self.assertEqual(index, {(0, 0): [1023, 2**21-1]})

    def test_never_allocates_an_extra_native_lookup_or_an_unpaired_word(self):
        for n in (15, 16, 17):
            real = [1] + [2**20+v for v in range(n-1)]
            result, added = shelf.supplement({(2, 4): real},
                                             {(2, 4): [(2, 0, 3, 1)] * 2})
            self.assertEqual(added, int(n == 15))
            self.assertEqual(result[2, 4][:n], real)
            self.assertEqual(len(result[2, 4]), n+2*added)

    def test_distance_uses_the_segment_and_not_the_infinite_line(self):
        expr = shelf.distance_squared("a", "b", "c", "d")
        for px, py, expected in [(4, 2, 0), (4, 6, 16), (0, 2, 1), (8, 6, 25)]:
            result = eval(expr, {"__builtins__": {}}, dict(
                a=1, b=2, c=5, d=2, fx=px, fy=py, max=max,
                clamp=lambda v, lo, hi: min(hi, max(lo, v))))
            self.assertEqual(result, expected)

    def test_band_reuses_the_selected_warp_and_is_bounded(self):
        text = (Path(__file__).resolve().parents[1] / "atlas/shelf.lua").read_text()
        limit = next(line.split('"')[1] for line in text.splitlines()
                     if line.startswith("fields.limit = "))
        for scale in (30, 270, 450, 900, 5500):
            for strength, expected in [(-2, 5), (-1, 5), (0, 7.5), (1, 10), (2, 10)]:
                offset = strength * 0.011 / max(1, scale/900)
                result = eval(limit.replace("^", "**"), {"__builtins__": {}}, dict(
                    max=max, clamp=lambda v, lo, hi: min(hi, max(lo, v)),
                    fe_scale=scale, fe_bend_u2=10+offset, fe_bend_u1=10))
                self.assertAlmostEqual(result**0.5 * scale/1023, expected)
