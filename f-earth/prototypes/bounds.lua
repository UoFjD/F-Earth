-- Pure coordinate, crop and safety-limit math shared by the data and control
-- stages. The module holds no mutable state and performs no external access.

local config = require("prototypes.config")

local clamp = function(value, low, high)
  if value < low then
    return low
  elseif value > high then
    return high
  end
  return value
end

local pmod = function(value, modulus)
  return value - modulus * math.floor(value / modulus)
end

local function setting_value(startup, name)
  if startup ~= nil then
    local entry = startup[name]
    if entry ~= nil then
      local value = entry.value
      if value ~= nil then
        return value
      end
    end
  end
  return config.defaults[name]
end

local function resolve_spawn(preset, custom_lat, custom_lon)
  if preset == config.custom_preset then
    local lon = clamp(custom_lon,
      config.longitude_limits.min, config.longitude_limits.max)
    local lat = clamp(custom_lat,
      config.latitude_limits.spawn_min, config.latitude_limits.spawn_max)
    return lon, lat
  end

  local coordinates = config.presets[preset]
  if coordinates == nil then
    error("f-earth: unknown spawn preset '" .. tostring(preset) .. "'", 2)
  end
  return coordinates.lon, coordinates.lat
end

local function cut_longitude(mode, custom_cut_lon)
  if mode == "custom" then
    return clamp(custom_cut_lon,
      config.longitude_limits.min, config.longitude_limits.max)
  end

  local cut = config.cut_longitudes[mode]
  if cut == nil then
    error("f-earth: unknown cut mode '" .. tostring(mode) .. "'", 2)
  end
  return cut
end

local function snap_near_integer(value)
  local nearest = math.floor(value + 0.5)
  if math.abs(value - nearest) < 1e-7 then
    return nearest
  end
  return value
end

local function boundary_floor(value)
  local snapped = snap_near_integer(value)
  local limit = config.max_coordinate
  return clamp(math.floor(snapped), -limit, limit)
end

local function boundary_ceil(value)
  local snapped = snap_near_integer(value)
  local limit = config.max_coordinate
  return clamp(math.ceil(snapped), -limit, limit)
end

local function compute(startup)
  local cut_mode = setting_value(startup, "f-earth-cut-mode")
  local custom_cut_lon = setting_value(startup, "f-earth-custom-cut-lon")
  local preset = setting_value(startup, "f-earth-spawn-preset")
  local custom_lat = setting_value(startup, "f-earth-spawn-lat")
  local custom_lon = setting_value(startup, "f-earth-spawn-lon")
  local requested_scale = setting_value(startup, "f-earth-scale")
  local user_lat_north = setting_value(startup, "f-earth-lat-north")
  local user_lat_south = setting_value(startup, "f-earth-lat-south")
  local boundary_tile = setting_value(startup, "f-earth-boundary-tile")
  local spawn_assist = setting_value(startup, "f-earth-spawn-assist")

  if boundary_tile ~= "out-of-map" and boundary_tile ~= "deepwater" then
    error("f-earth: unknown boundary tile '" .. tostring(boundary_tile) .. "'", 2)
  end

  local lon0, lat0 = resolve_spawn(preset, custom_lat, custom_lon)

  -- Assisted play boosts the requested scale enough to keep the spawn at least
  -- 192 tiles from the north/south edge at any latitude.
  local scale0 = requested_scale
  if spawn_assist then
    local minimum_assisted_scale =
      config.spawn_assist_clearance / (90.0 - math.abs(lat0))
    if minimum_assisted_scale > scale0 then
      scale0 = minimum_assisted_scale
    end
  end

  local clearance_deg = 0.0
  if spawn_assist then
    clearance_deg = config.spawn_assist_clearance / scale0
  end

  local lat_margin = math.max(config.latitude_margin, clearance_deg)
  local lon_margin = math.max(config.minimum_longitude_margin, clearance_deg)

  -- Effective latitude limits always contain the spawn with the required margin.
  local lat_north = math.min(config.latitude_limits.max,
    math.max(user_lat_north, lat0 + lat_margin))
  local lat_south = math.max(config.latitude_limits.min,
    math.min(user_lat_south, lat0 - lat_margin))
  local d_lat_north = lat_north - lat0
  local d_lat_south = lat0 - lat_south

  local d_lon_west, d_lon_east
  if cut_mode == "auto-symmetric" then
    d_lon_west = 180.0
    d_lon_east = 180.0
  else
    local lon_cut = cut_longitude(cut_mode, custom_cut_lon)
    d_lon_west = pmod(lon0 - lon_cut, 360.0)
    d_lon_west = clamp(d_lon_west, lon_margin, 360.0 - lon_margin)
    d_lon_east = 360.0 - d_lon_west
  end

  local max_span = math.max(d_lon_west, d_lon_east, d_lat_north, d_lat_south)
  local max_scale = config.max_coordinate / max_span
  local scale = math.min(scale0, max_scale)

  local xmin = boundary_floor(-d_lon_west * scale)
  local xmax = boundary_ceil(d_lon_east * scale)
  local ymin = boundary_floor(-d_lat_north * scale)
  local ymax = boundary_ceil(d_lat_south * scale)

  return {
    fe_lon0 = lon0,
    fe_lat0 = lat0,
    fe_scale = scale,
    fe_xmin = xmin,
    fe_xmax = xmax,
    fe_ymin = ymin,
    fe_ymax = ymax,
    fe_use_oom = boundary_tile == "out-of-map" and 1 or 0,
    fe_spawn_assist = spawn_assist and 1 or 0,
    fe_canals_on = 0,
    fe_fords_on = 0,
  }
end

return {
  compute = compute,
}
