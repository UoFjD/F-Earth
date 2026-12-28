import json
import math
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "m4"))
import check_regions  # noqa: E402


def blank_tiles(size):
    row = ",".join(["grass"] * size)
    return "\n".join([row] * size)


def tiles(size, placements):
    rows = [["grass"] * size for _ in range(size)]
    for (row, col), name in placements.items():
        rows[row][col] = name
    return "\n".join(",".join(row) for row in rows)


def run_probe(*, windows=None, tile_masks=None, builder=None):
    captured = {}

    def fake_prepare(root, name, game, package, overrides, probe):
        folder = Path(root) / name
        probe_dir = folder / "mods" / "fe-probe_0.1.0"
        probe_dir.mkdir(parents=True)
        return folder, folder / "config.ini", folder / "mods"

    def fake_run(game, config, mods, arguments, label):
        text = (mods / "fe-probe_0.1.0" / "regions_input.lua").read_text()
        captured["text"] = text
        entries = [
            (match.group(1), 'resource="' in match.group(2))
            for match in re.finditer(r'\{key="([^"]+)"([^{}]*)\}', text)
        ]
        output = Path(config).parent / "script-output"
        (output / "ore").mkdir(parents=True)
        (output / "tiles").mkdir()
        report = {"version": "0.4.2", "base": "2.1.24",
                  "expansion": "off", "regions": {}}
        for key, is_resource in entries:
            size = 90 if is_resource else 128
            content = (builder(key, size, is_resource)
                       if builder else blank_tiles(size))
            (output / "tiles" / (key + ".txt")).write_text(content)
            (output / "ore" / (key + ".txt")).write_text("")
            report["regions"][key] = {}
        (output / "regions.json").write_text(json.dumps(report))
        return ""

    with mock.patch.object(check_regions, "prepare_case",
                           side_effect=fake_prepare), \
            mock.patch.object(check_regions, "run_factorio",
                              side_effect=fake_run), \
            mock.patch.object(check_regions, "vector_version",
                              return_value="0.4.2"):
        report = check_regions.probe(
            "synthetic-game", "synthetic-package.zip",
            windows=windows, tile_masks=tile_masks)
    return report, captured


class SurfaceMaskTests(unittest.TestCase):
    def test_custom_windows_only_and_mask_codes(self):
        windows = {"zeta": (12.5, -7.25), "alpha": (-22.75, 31.5)}
        placements = {
            "zeta": {
                (0, 0): "frozen-ice", (0, 1): "volcanic-vent",
                (0, 2): "water", (0, 3): "deepwater",
                (0, 4): "water-shallow", (0, 5): "water-mud",
                (1, 0): "frozen", (1, 1): "volcanic-",
                (1, 2): "water-mud-extra", (1, 3): "frozen-tundra",
                (127, 127): "volcanic-rock",
            },
            "alpha": {
                (0, 0): "volcanic-ash", (63, 64): "water",
                (127, 127): "frozen-snow",
            },
        }

        def builder(key, size, resource):
            self.assertFalse(resource)
            self.assertEqual(size, 128)
            return tiles(size, placements[key])

        masks = {}
        report, captured = run_probe(
            windows=windows, tile_masks=masks, builder=builder)
        self.assertEqual(list(masks), list(windows))
        for key in windows:
            self.assertEqual(masks[key].shape, (128, 128))
            self.assertEqual(masks[key].dtype, np.uint8)
        zeta = masks["zeta"]
        self.assertEqual(zeta[0, :6].tolist(), [1, 2, 3, 3, 3, 3])
        self.assertEqual(zeta[1, :4].tolist(), [0, 2, 0, 1])
        self.assertEqual(zeta[127, 127], 2)
        self.assertEqual(int(np.count_nonzero(zeta)), 9)
        alpha = masks["alpha"]
        self.assertEqual(alpha[0, 0], 2)
        self.assertEqual(alpha[63, 64], 3)
        self.assertEqual(alpha[127, 127], 1)
        self.assertEqual(int(np.count_nonzero(alpha)), 3)

        text = captured["text"]
        self.assertEqual(text.count("{key="), 2)
        self.assertLess(text.index('key="zeta"'), text.index('key="alpha"'))
        self.assertNotIn('resource="', text)
        for key in windows:
            self.assertRegex(report["regions"][key]["tiles_sha256"], r"^[0-9a-f]{64}$")
            self.assertRegex(report["regions"][key]["ore_sha256"], r"^[0-9a-f]{64}$")

    def test_default_probe_uses_128_and_90_masks(self):
        masks = {}
        _, captured = run_probe(tile_masks=masks)
        entries = [
            (match.group(1), 'resource="' in match.group(2))
            for match in re.finditer(
                r'\{key="([^"]+)"([^{}]*)\}', captured["text"])
        ]
        self.assertTrue(any(resource for _, resource in entries))
        self.assertTrue(any(not resource for _, resource in entries))
        self.assertEqual(list(masks), [key for key, _ in entries])
        for key, resource in entries:
            size = 90 if resource else 128
            self.assertEqual(masks[key].shape, (size, size))
            self.assertEqual(masks[key].dtype, np.uint8)

    def test_mask_decoder_rejects_malformed_files(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "mask.txt"
            rows = [
                ["grass", "frozen-ice", "volcanic-ash", "water"],
                ["deepwater", "water-shallow", "water-mud", "frozen"],
                ["volcanic-x", "sand", "water-mud-extra", "frozen-snow"],
                ["grass", "grass", "grass", "grass"],
            ]
            path.write_text("\n".join(",".join(row) for row in rows))
            mask = check_regions._read_tile_mask(path, 4)
            np.testing.assert_array_equal(mask, np.array([
                [0, 1, 2, 3],
                [3, 3, 3, 0],
                [2, 0, 0, 1],
                [0, 0, 0, 0],
            ], dtype=np.uint8))
            self.assertEqual(mask.dtype, np.uint8)

            valid = "grass,grass,grass,grass"
            cases = [
                ("\n".join([valid] * 3), "mask rows"),
                ("\n".join([valid] * 4 + [valid]), "mask rows"),
                ("\n".join([valid, "grass,grass,grass"] + [valid] * 2),
                 "mask columns"),
                ("\n".join([valid, "grass,,grass,grass"] + [valid] * 2),
                 "empty tile name"),
                ("\n".join([valid, "grass, ,grass,grass"] + [valid] * 2),
                 "empty tile name"),
                ("\n".join([valid, valid, "grass,out-of-map,grass,grass",
                            valid]), "out-of-map"),
            ]
            for content, message in cases:
                with self.subTest(message=message):
                    path.write_text(content)
                    with self.assertRaisesRegex(ValueError, message):
                        check_regions._read_tile_mask(path, 4)

    def test_probe_malformed_mask_leaves_masks_untouched(self):
        def builder(key, size, resource):
            if key == "second":
                return "\n".join(["grass," * (size - 1) + "grass"]
                                 * (size - 1))
            return blank_tiles(size)

        masks = {}
        with self.assertRaisesRegex(ValueError, "mask rows"):
            run_probe(windows={"first": (0, 0), "second": (10, 10)},
                      tile_masks=masks, builder=builder)
        self.assertEqual(masks, {})

    def test_invalid_windows_and_masks_rejected_before_game(self):
        bad_windows = [
            ({}, "windows must"),
            (["not", "a", "dict"], "windows must"),
            ({"": (0, 0)}, "unsafe window label"),
            ({"has space": (0, 0)}, "unsafe window label"),
            ({"../escape": (0, 0)}, "unsafe window label"),
            ({"a/b": (0, 0)}, "unsafe window label"),
            ({"a\\b": (0, 0)}, "unsafe window label"),
            ({"quote\"x": (0, 0)}, "unsafe window label"),
            ({"newline\n": (0, 0)}, "unsafe window label"),
            ({"bad=\"..os.exit()": (0, 0)}, "unsafe window label"),
            ({1: (0, 0)}, "unsafe window label"),
            ({"ok": (math.nan, 0)}, "invalid coordinates"),
            ({"ok": (0, math.inf)}, "invalid coordinates"),
            ({"ok": (-math.inf, 0)}, "invalid coordinates"),
            ({"ok": (181, 0)}, "invalid coordinates"),
            ({"ok": (-181, 0)}, "invalid coordinates"),
            ({"ok": (0, 91)}, "invalid coordinates"),
            ({"ok": (0, -91)}, "invalid coordinates"),
            ({"ok": ("10", 0)}, "invalid coordinates"),
            ({"ok": (True, 0)}, "invalid coordinates"),
            ({"ok": (0,)}, "invalid coordinates"),
            ({"ok": (0, 0, 0)}, "invalid coordinates"),
            ({"ok": "0,0"}, "invalid coordinates"),
        ]
        with mock.patch.object(check_regions, "prepare_case") as prep, \
                mock.patch.object(check_regions, "run_factorio") as run, \
                mock.patch.object(check_regions, "vector_version") as version:
            for windows, message in bad_windows:
                with self.subTest(windows=windows):
                    with self.assertRaisesRegex(ValueError, message):
                        check_regions.probe("game", "package", windows=windows)
            for masks in ([], {"already": True}):
                with self.subTest(tile_masks=masks):
                    with self.assertRaisesRegex(ValueError, "tile_masks"):
                        check_regions.probe(
                            "game", "package", windows={"ok": (0, 0)},
                            tile_masks=masks)
            prep.assert_not_called()
            run.assert_not_called()
            version.assert_not_called()


if __name__ == "__main__":
    unittest.main()
