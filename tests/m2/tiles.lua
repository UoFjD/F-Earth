-- Standalone QA probe. Only remote evaluation windows are sampled.
local windows = require("windows")
script.on_event(defines.events.on_tick, function(event)
  local r = windows[event.tick - 9]
  if not r then return end
  local surface = game.surfaces.nauvis
  local props = surface.map_gen_settings.property_expression_names
  if r.seed then assert(surface.map_gen_settings.seed == r.seed) end
  assert(tonumber(props.fe_scale) == (r.scale or 270))
  assert(math.abs(tonumber(props.fe_lon0) - 147.33) < 1e-6)
  assert(math.abs(tonumber(props.fe_lat0) + 42.88) < 1e-6)
  for y = r.y, r.y + r.h - 1, 32 do
    for x = r.x, r.x + r.w - 1, 32 do
      surface.request_to_generate_chunks({x, y}, 0)
    end
  end
  surface.force_generate_chunk_requests()
  local rows = {}
  for y = r.y, r.y + r.h - 1 do
    local edges, previous = {}, false
    for x = r.x, r.x + r.w - 1 do
      local tile = surface.get_tile(x, y)
      assert(tile.name ~= "out-of-map")
      local dry = not tile.collides_with("water_tile")
      if dry ~= previous then
        edges[#edges + 1] = x - r.x
        previous = dry
      end
    end
    if previous then edges[#edges + 1] = r.w end
    rows[#rows + 1] = table.concat(edges, ",")
  end
  helpers.write_file(r.key .. ".txt", table.concat(rows, "\n") .. "\n", false)
end)
