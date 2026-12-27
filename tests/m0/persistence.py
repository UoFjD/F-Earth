"""Check numeric property overrides across a changed prototype default."""
import subprocess
import tempfile
from run import ROOT, Path, make_mod


def probe():
    work = Path(tempfile.mkdtemp(prefix="fe-save-"))
    print(work)
    game = ROOT / "factorio"
    config = work / "config.ini"
    config.write_text(f"[path]\nread-data={game}/data\nwrite-data={work}\n")
    mod = work / "mods/fe-probe"
    make_mod(mod, "base")
    command = [str(game / "bin/x64/factorio"), "-c", str(config),
               "--mod-directory", str(mod.parent)]
    (mod / "control.lua").write_text("""
script.on_init(function()
  local s = game.surfaces.nauvis
  local m = s.map_gen_settings
  m.property_expression_names.fe_edge = "8192"
  s.map_gen_settings = m
end)
script.on_event(defines.events.on_tick, function(e)
  if e.tick ~= 10 then return end
  local s = game.surfaces.nauvis
  local m = s.map_gen_settings.property_expression_names
  assert(m.fe_edge == "8192", "override lost")
  s.request_to_generate_chunks({8192,0}, 1)
  s.force_generate_chunk_requests()
  local left = s.get_tile(8176,0).collides_with("water_tile")
  local right = s.get_tile(8208,0).collides_with("water_tile")
  assert(not left and right, "coast shifted")
  log("FE_SAVE_OK")
end)
""")
    for edge in (8192, 16384):
        (mod / "data.lua").write_text(f"""
data:extend({{
  {{type="noise-expression", name="fe_edge", expression="{edge}"}},
  {{type="noise-expression", name="fe_coast", expression="clamp(fe_edge - x,-10,10)"}}
}})
data.raw.planet.nauvis.map_gen_settings.property_expression_names.elevation="fe_coast"
""")
        save = str(work / "world.zip")
        if edge == 8192:
            subprocess.run(command + ["--create", save, "--map-gen-seed", "42"],
                           stdout=(work/"create.log").open("w"), check=True, timeout=60)
        log = subprocess.check_output(command + ["--benchmark", save, "--benchmark-ticks", "15"],
                                      text=True, timeout=60)
        (work/f"{edge}.log").write_text(log)
        assert "FE_SAVE_OK" in log, log[-800:]
        print(f"default={edge} stored=8192 coast check passed")


if __name__ == "__main__":
    probe()
