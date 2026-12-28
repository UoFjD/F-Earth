-- Same sites and log markers as M0. Wrap longitudes into the active Pacific cut.
local sites = {{151.2,-33.86},{139.76,35.68},{106.83,-6.1},{-82.37,23.12},
               {135,-25},{-150,-20},{130.4,33.6},{18.9,69.7}}
local before
local function verify_requests(s, expected)
  for _, p in ipairs(sites) do
    local cx = math.floor(((p[1] + 30) % 360 - 30 - 147.33) * 450 / 32)
    local cy = math.floor((-42.88 - p[2]) * 450 / 32)
    for y = cy - 4, cy + 4 do
      for x = cx - 4, cx + 4 do
        assert(s.is_chunk_generated({x, y}) == expected)
      end
    end
  end
end
local function count(s)
  local n = 0
  for _ in s.get_chunks() do n = n + 1 end
  return n
end
script.on_event(defines.events.on_tick, function(event)
  local i = event.tick - 9
  if i < 1 or i > #sites + 1 then return end
  local s = game.surfaces.nauvis
  if i == 1 then
    local props = s.map_gen_settings.property_expression_names
    log("GEO_BOUNDS " .. props.fe_ymin .. "," .. props.fe_ymax)
    verify_requests(s, false)
    before = count(s)
    log("GEO_START")
  else
    log("GEO_BATCH " .. (i - 1))
  end
  if i > #sites then
    verify_requests(s, true)
    log("GEO_COUNT " .. (count(s) - before))
    return
  end
  local p = sites[i]
  local longitude = (p[1] + 30) % 360 - 30
  local x, y = (longitude - 147.33) * 450, (-42.88 - p[2]) * 450
  local props = s.map_gen_settings.property_expression_names
  assert(tonumber(props.fe_scale) == 450)
  assert(tonumber(props.fe_xmin) + 160 < x and x < tonumber(props.fe_xmax) - 160)
  assert(tonumber(props.fe_ymin) + 160 < y and y < tonumber(props.fe_ymax) - 160)
  s.request_to_generate_chunks({x, y}, 4)
  s.force_generate_chunk_requests()
  assert(s.get_tile(x, y).name ~= "out-of-map")
end)
