-- Pure constants and preset spawn coordinates shared by settings, data,
-- control and offline tests. No Factorio globals are referenced here.

local config = {}

config.mod_name = "f-earth"
config.version = "0.1.0"

config.max_coordinate = 990000
config.spawn_assist_clearance = 192.0
config.latitude_margin = 1.0
config.minimum_longitude_margin = 0.5

config.latitude_limits = {
  min = -90.0,
  max = 90.0,
  spawn_min = -85.0,
  spawn_max = 85.0,
}

config.longitude_limits = {
  min = -180.0,
  max = 180.0,
}

config.cut_modes = {
  "pacific",
  "atlantic",
  "auto-symmetric",
  "custom",
}

config.cut_longitudes = {
  pacific = -30.0,
  atlantic = 180.0,
}

config.boundary_tiles = {
  "out-of-map",
  "deepwater",
}

config.custom_preset = "custom"

-- All fourteen named spawn presets from the design specification (table 4.1).
-- Table order here is also the setting dropdown order, after "custom".
config.preset_order = {
  "custom",
  "tasmania",
  "sydney",
  "perth",
  "pearl-river",
  "yangtze-delta",
  "beijing",
  "tokyo",
  "singapore",
  "london",
  "paris",
  "cairo",
  "new-york",
  "san-francisco",
  "sao-paulo",
}

config.presets = {
  tasmania = { lon = 147.33, lat = -42.88 },
  sydney = { lon = 151.00, lat = -33.85 },
  perth = { lon = 116.05, lat = -31.95 },
  ["pearl-river"] = { lon = 113.26, lat = 23.13 },
  ["yangtze-delta"] = { lon = 120.90, lat = 31.15 },
  beijing = { lon = 116.40, lat = 39.90 },
  tokyo = { lon = 139.55, lat = 35.85 },
  singapore = { lon = 103.80, lat = 1.55 },
  london = { lon = -0.45, lat = 51.50 },
  paris = { lon = 2.35, lat = 48.85 },
  cairo = { lon = 31.15, lat = 30.10 },
  ["new-york"] = { lon = -74.15, lat = 40.75 },
  ["san-francisco"] = { lon = -121.90, lat = 37.90 },
  ["sao-paulo"] = { lon = -46.65, lat = -23.55 },
}

config.defaults = {
  ["f-earth-cut-mode"] = "pacific",
  ["f-earth-custom-cut-lon"] = -30.0,
  ["f-earth-spawn-preset"] = "tasmania",
  ["f-earth-spawn-lat"] = 23.13,
  ["f-earth-spawn-lon"] = 113.26,
  ["f-earth-scale"] = 450.0,
  ["f-earth-lat-north"] = 85.0,
  ["f-earth-lat-south"] = -60.0,
  ["f-earth-boundary-tile"] = "out-of-map",
  ["f-earth-spawn-assist"] = true,
}

config.settings = {
  {
    type = "string-setting",
    name = "f-earth-cut-mode",
    setting_type = "startup",
    order = "a-1",
    default_value = config.defaults["f-earth-cut-mode"],
    allowed_values = config.cut_modes,
  },
  {
    type = "double-setting",
    name = "f-earth-custom-cut-lon",
    setting_type = "startup",
    order = "a-2",
    default_value = config.defaults["f-earth-custom-cut-lon"],
    minimum_value = -180.0,
    maximum_value = 180.0,
  },
  {
    type = "string-setting",
    name = "f-earth-spawn-preset",
    setting_type = "startup",
    order = "b-1",
    default_value = config.defaults["f-earth-spawn-preset"],
    allowed_values = config.preset_order,
  },
  {
    type = "double-setting",
    name = "f-earth-spawn-lat",
    setting_type = "startup",
    order = "b-2",
    default_value = config.defaults["f-earth-spawn-lat"],
    minimum_value = -85.0,
    maximum_value = 85.0,
  },
  {
    type = "double-setting",
    name = "f-earth-spawn-lon",
    setting_type = "startup",
    order = "b-3",
    default_value = config.defaults["f-earth-spawn-lon"],
    minimum_value = -180.0,
    maximum_value = 180.0,
  },
  {
    type = "double-setting",
    name = "f-earth-scale",
    setting_type = "startup",
    order = "c-1",
    default_value = config.defaults["f-earth-scale"],
    minimum_value = 30.0,
    maximum_value = 5500.0,
  },
  {
    type = "double-setting",
    name = "f-earth-lat-north",
    setting_type = "startup",
    order = "d-1",
    default_value = config.defaults["f-earth-lat-north"],
    minimum_value = 10.0,
    maximum_value = 90.0,
  },
  {
    type = "double-setting",
    name = "f-earth-lat-south",
    setting_type = "startup",
    order = "d-2",
    default_value = config.defaults["f-earth-lat-south"],
    minimum_value = -90.0,
    maximum_value = -10.0,
  },
  {
    type = "string-setting",
    name = "f-earth-boundary-tile",
    setting_type = "startup",
    order = "e-1",
    default_value = config.defaults["f-earth-boundary-tile"],
    allowed_values = config.boundary_tiles,
  },
  {
    type = "bool-setting",
    name = "f-earth-spawn-assist",
    setting_type = "startup",
    order = "e-2",
    default_value = config.defaults["f-earth-spawn-assist"],
  },
}

return config
