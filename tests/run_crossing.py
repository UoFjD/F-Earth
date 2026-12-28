"""Replay a scripted, seed-42 Bass Strait production and delivery assay."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

from run_headless_tests import prepare_case, run_factorio


PROBE = Path(__file__).with_name("crossing.lua")
# Allow time for the last items to travel down one lane of a basic belt.
TICKS = {150: 255000, 270: 385000, 450: 610000}


def crossing(root, game, archive, scale):
    label = f"bass-{scale}"
    case, config, mods = prepare_case(
        root, label, game, archive, {"f-earth-scale": scale}, probe_script=PROBE)
    save = case / "start.zip"
    run_factorio(game, config, mods, [
        "--create", save, "--map-gen-seed", 42,
    ], label)
    output = run_factorio(game, config, mods, [
        "--benchmark", save, "--benchmark-ticks", TICKS[scale],
    ], label)
    entries = [s.partition("FE_CROSSING ")[2] for s in output.splitlines()
               if "FE_CROSSING " in s]
    if len(entries) != 1:
        status = [s.partition("FE_PROGRESS ")[2] for s in output.splitlines()
                  if "FE_PROGRESS " in s]
        raise RuntimeError(f"{label}: incomplete delivery, last status {status[-2:]}")
    result = json.loads(entries[0])
    if (result["scale"] != scale or result["received"] < 20
            or result["received"] > result["loaded"]
            or not 0 < result["research_tick"] < result["bridge_tick"]
            < result["first_tick"] < result["finish_tick"] < TICKS[scale]):
        raise RuntimeError(f"{label}: invalid result {result}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game", required=True, type=Path, help="Factorio 2.1.24 directory")
    parser.add_argument("--zip", required=True, type=Path, help="F-Earth 0.1.0 archive")
    parser.add_argument("--scales", type=int, choices=list(TICKS), nargs="+",
                        default=list(TICKS), help="Replay selected fixture scales")
    args = parser.parse_args()
    try:
        with tempfile.TemporaryDirectory(prefix="f-earth-crossing-") as directory:
            for scale in dict.fromkeys(args.scales):
                result = crossing(Path(directory), args.game.resolve(),
                                  args.zip.resolve(), scale)
                print(json.dumps(result, sort_keys=True), flush=True)
    except (OSError, KeyError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
