-- Same sites and log markers as M0. Pacific wraps longitudes; Atlantic is as-is.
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
local function read_number(s, name)
  local props = s.map_gen_settings.property_expression_names or {}
  local value = tonumber(props[name])
  if not value then
    local computed = s.calculate_tile_properties({name}, {{0, 0}})
    value = computed[name] and computed[name][1]
  end
  assert(type(value) == "number" and value == value, "missing " .. name)
  return value
end
local function require_startup(key, expected)
  local setting = settings.startup[key]
  assert(setting ~= nil and setting.value == expected,
         "unexpected startup " .. key)
end
local function terra_bounds(s)
  require_startup("terra-nauvis-exact-coast", true)
  require_startup("terra-nauvis-spawn-city-atlantic", "london")
  local map, scale, city = read_number(s, "tn_map"),
      read_number(s, "tn_scale"), read_number(s, "tn_city_atlantic")
  assert(map == 2 and scale == 4 and city == 3, "unexpected Terra map")
  local west, north, pixels = -168.6444, 87.1778, 45
  local col = math.floor((0.256 - west) * pixels)
  local row = math.floor((north - 51.611) * pixels)
  local xmin, ymin = -(col + 0.5) * scale, -(row + 0.5) * scale
  return {
    scale = pixels * scale,
    lon0 = west + (col + 0.5) / pixels,
    lat0 = north - (row + 0.5) / pixels,
    xmin = xmin, xmax = xmin + 15689 * scale,
    ymin = ymin, ymax = ymin + 6524 * scale,
    wrap = false,
  }
end
local function configure(s)
  local mods = script.active_mods
  if mods["terra-nauvis"] then return terra_bounds(s) end
  if not mods["f-earth"] then
    assert(mods["alien-biomes"] and mods["alien-biomes-graphics"],
           "expected Alien Biomes and its graphics plugin")
    return {
      scale = 270, lon0 = -0.45, lat0 = 51.5,
      xmin = -990000, xmax = 990000, ymin = -990000, ymax = 990000,
      wrap = false,
    }
  end
  local b = read_bounds(s)
  local props = s.map_gen_settings.property_expression_names
  local layout = 0
  if props.fe_atlas_active ~= nil then
    local values = s.calculate_tile_properties({"fe_01_layout"}, {{0, 0}})
    layout = values.fe_01_layout and values.fe_01_layout[1]
    assert(type(layout) == "number" and layout == layout,
           "missing fe_01_layout")
  end
  if layout == 1 then
    assert(b.scale == 128 or b.scale == 180 or b.scale == 270, "unexpected Atlantic scale")
    assert(math.abs(b.lon0 + 0.45) < 2e-5 and math.abs(b.lat0 - 51.5) < 2e-5,
           "unexpected Atlantic origin")
    b.wrap = false
  else
    assert(layout == 0, "unexpected Atlas layout")
    assert(math.abs(b.scale - 450) < 1e-5, "expected Pacific scale 450")
    b.wrap = true
  end
  return b
end
local function tile_position(p, b)
  local longitude = p[1]
  if b.wrap then longitude = (p[1] + 30) % 360 - 30 end
  return (longitude - b.lon0) * b.scale, (b.lat0 - p[2]) * b.scale
end
local function verify_requests(s, expected, bounds)
  for _, p in ipairs(sites) do
    local x, y = tile_position(p, bounds)
    local cx, cy = math.floor(x / 32), math.floor(y / 32)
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
    bounds = configure(s)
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
    local mods = script.active_mods
    log("MAPCHECK " .. helpers.table_to_json({
      base = mods.base, fe = mods["f-earth"], terra = mods["terra-nauvis"],
      ab = mods["alien-biomes"], gfx = mods["alien-biomes-graphics"],
      seed = s.map_gen_settings.seed, lon = bounds.lon0, lat = bounds.lat0,
      scale = bounds.scale,
    }))
    return
  end
  local x, y = tile_position(sites[i], bounds)
  assert(bounds.xmin + 160 < x and x < bounds.xmax - 160)
  assert(bounds.ymin + 160 < y and y < bounds.ymax - 160)
  s.request_to_generate_chunks({x, y}, 4)
  s.force_generate_chunk_requests()
  assert(s.get_tile(x, y).name ~= "out-of-map")
end)
