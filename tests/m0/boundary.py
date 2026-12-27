"""Probe both sides of the half-open box at the extreme coordinate budget."""
from pathlib import Path
import subprocess
import tempfile
from run import ROOT, make_mod


def probe():
    work = Path(tempfile.mkdtemp(prefix="fe-edge-"))
    print(work)
    game = ROOT / "factorio"
    config = work / "config.ini"
    config.write_text(f"[path]\nread-data={game}/data\nwrite-data={work}\n")
    mod = work / "mods/fe-probe"
    make_mod(mod, "base")
    (mod / "data.lua").write_text("""
local mgs = data.raw.planet.nauvis.map_gen_settings
data:extend({
  {type="noise-expression", name="fe_out", expression="max(abs(x + 0.5), abs(y + 0.5)) >= 990000"},
  {type="noise-expression", name="fe_box", expression="if(fe_out, -50, 10)"}
})
mgs.property_expression_names.elevation = "fe_box"
data.raw.tile["out-of-map"].autoplace = {probability_expression="if(fe_out, inf, -inf)"}
mgs.autoplace_settings.tile.settings["out-of-map"] = {}
""")
    (mod / "control.lua").write_text("""
script.on_init(function()
  local s = game.surfaces.nauvis
  local count = 0
  for _, x0 in ipairs({-990000,0,990000}) do
    for _, y0 in ipairs({-990000,0,990000}) do
      if x0 ~= 0 or y0 ~= 0 then
        s.request_to_generate_chunks({x0,y0}, 1)
        s.force_generate_chunk_requests()
        for x = x0-2,x0+2 do
          for y = y0-2,y0+2 do
            local tile = s.get_tile(x,y).name
            local out = x < -990000 or x >= 990000 or y < -990000 or y >= 990000
            if out ~= (tile == "out-of-map") then
              log("FE_MISMATCH " .. x .. "," .. y .. " " .. tile)
            end
            count = count + 1
          end
        end
      end
    end
  end
  log("FE_EDGE " .. count)
end)
""")
    cmd = [str(game / "bin/x64/factorio"), "-c", str(config),
           "--mod-directory", str(mod.parent), "--map-gen-seed", "42",
           "--create", str(work / "world.zip")]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=60)
    (work / "run.log").write_text(proc.stdout)
    if proc.returncode or "FE_EDGE 200" not in proc.stdout:
        raise RuntimeError(proc.stdout[-1000:])
    errors = proc.stdout.count("FE_MISMATCH")
    if errors:
        raise RuntimeError(f"{errors} of 200 edge tiles mismatched")
    print("200 edge tiles passed")


if __name__ == "__main__":
    probe()
