"""Check the Pacific longitude wrap with matched offshore chunk requests."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from run_headless_tests import prepare_case, run_factorio

# The two maps must request the same windows in the same order. At scale 32
# the surrounding, partially generated chunks of these windows overlap.
PROBE = """
local cols = {171, 180, 189}
script.on_event(defines.events.on_tick, function(event)
  local lon = cols[event.tick - 9]
  if not lon then return end
  local s = game.surfaces.nauvis
  local props = s.calculate_tile_properties({"fe_lon0","fe_lat0","fe_scale"}, {{0,0}})
  local scale = props.fe_scale[1]
  local x = math.floor((lon-props.fe_lon0[1])*scale)
  local y = math.floor((props.fe_lat0[1]+15)*scale)
  local count = 0
  for _ in s.get_chunks() do count = count-1 end
  log("EDGE START "..lon)
  s.request_to_generate_chunks({x,y}, 3)
  s.force_generate_chunk_requests()
  log("EDGE STOP "..lon)
  for _ in s.get_chunks() do count = count+1 end
  assert(s.get_tile(x,y).name ~= "out-of-map")
  log("EDGE RESULT "..helpers.table_to_json({
    x=x, y=y, scale=scale, lon=lon, added=count, wet=s.get_tile(x,y).prototype.fluid~=nil
  }))
end)
"""


def measure(game, package, scale):
    with tempfile.TemporaryDirectory(prefix="fe-date-") as tmp:
        root = Path(tmp)
        script = root/"probe.lua"
        script.write_text(PROBE)
        folder, config, mods = prepare_case(root, "edge", game, package, {}, script)
        settings = folder/"settings.json"
        settings.write_text(json.dumps({"property_expression_names": {
            "fe_01_layout": "fe_pacific", "elevation": "fe_elevation_earth",
            "fe_02_scale": str(scale)}}))
        save = folder/"world.zip"
        run_factorio(game, config, mods, [
            "--create", save, "--map-gen-settings", settings, "--map-gen-seed", "42"], "create")
        log = run_factorio(game, config, mods, [
            "--benchmark", save, "--benchmark-ticks", "14", "--benchmark-runs", "1"], "date")
    marks = re.findall(r"(?m)^\s*([\d.]+).*?EDGE (START|STOP) (\d+)", log)
    rows = [json.loads(row) for row in re.findall(r"EDGE RESULT (.+)", log)]
    if (len(marks) != 6 or [r["lon"] for r in rows] != [171, 180, 189]
            or not all(r["scale"] == scale and r["added"] >= 49 and r["wet"] for r in rows)):
        raise ValueError("Incomplete or unexpected date line test")
    for i, row in enumerate(rows):
        a, b = marks[i*2:i*2+2]
        if a[1:] != ("START", str(row["lon"])) or b[1:] != ("STOP", str(row["lon"])):
            raise ValueError("Unexpected marker order")
        row["elapsed_s"] = round(float(b[0])-float(a[0]), 3)
    return dict(name=package.name, sha256=sha256(package.read_bytes()).hexdigest(), windows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("game", "baseline", "candidate", "output"):
        parser.add_argument("--"+key, required=True, type=Path)
    args = parser.parse_args()
    old, new = args.baseline, args.candidate
    results = [measure(args.game.resolve(), z, s)
               for z, s in ((old, 128), (new, 128), (new, 32), (old, 32))]
    args.output.write_text(json.dumps(results, indent=2)+"\n")
