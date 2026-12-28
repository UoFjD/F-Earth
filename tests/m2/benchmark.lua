-- Same sites and log markers as M0. Wrap longitudes into the active Pacific cut.
local sites = {{151.2,-33.86},{139.76,35.68},{106.83,-6.1},{-82.37,23.12},
               {135,-25},{-150,-20},{130.4,33.6},{18.9,69.7}}
local before, bounds
local function read_bounds(s)
  local props = s.map_gen_settings.property_expression_names
  local names = {"fe_scale", "fe_lon0", "fe_lat0",
                 "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax"}
  local values, missing = {}, {}
  for _, name in ipairs(names) do
    local value = tonumber(props[name])
    if value then
      values[name] = value
    else
      missing[#missing + 1] = name
    end
  end
  if #missing > 0 then
    local computed = s.calculate_tile_properties(missing, {{0, 0}})
    for _, name in ipairs(missing) do
      local value = computed[name] and computed[name][1]
      assert(type(value) == "number" and value == value, "missing " .. name)
      values[name] = value
    end
  end
  return {
    scale = values.fe_scale, lon0 = values.fe_lon0, lat0 = values.fe_lat0,
    xmin = values.fe_xmin, xmax = values.fe_xmax,
    ymin = values.fe_ymin, ymax = values.fe_ymax,
  }
end
local function verify_requests(s, expected, bounds)
  for _, p in ipairs(sites) do
    local cx = math.floor(((p[1] + 30) % 360 - 30 - bounds.lon0)
      * bounds.scale / 32)
    local cy = math.floor((bounds.lat0 - p[2]) * bounds.scale / 32)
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
    bounds = read_bounds(s)
    log("GEO_BOUNDS " .. string.format("%.17g", bounds.ymin)
        .. "," .. string.format("%.17g", bounds.ymax))
    verify_requests(s, false, bounds)
    before = count(s)
    log("GEO_START")
  else
    log("GEO_BATCH " .. (i - 1))
  end
  if i > #sites then
    verify_requests(s, true, bounds)
    log("GEO_COUNT " .. (count(s) - before))
    return
  end
  local p = sites[i]
  local longitude = (p[1] + 30) % 360 - 30
  local x = (longitude - bounds.lon0) * bounds.scale
  local y = (bounds.lat0 - p[2]) * bounds.scale
  assert(math.abs(bounds.scale - 450) < 1e-5)
  assert(bounds.xmin + 160 < x and x < bounds.xmax - 160)
  assert(bounds.ymin + 160 < y and y < bounds.ymax - 160)
  s.request_to_generate_chunks({x, y}, 4)
  s.force_generate_chunk_requests()
  assert(s.get_tile(x, y).name ~= "out-of-map")
end)
