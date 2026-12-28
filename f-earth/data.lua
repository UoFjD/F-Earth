-- Entry point for explicit research profiles only. Atlas ships atlas/data.lua.
local bounds = require("prototypes.bounds")
local terrain = require("prototypes.terrain")
local earth = require("prototypes.generated.earth")

terrain.apply(data, earth)
local params = bounds.compute(settings.startup)
local props = data.raw.planet.nauvis.map_gen_settings.property_expression_names
local noise = data.raw["noise-expression"]
local scale = settings.startup["f-earth-scale"]
params.fe_requested_scale = scale and scale.value or require("prototypes.config").defaults["f-earth-scale"]
for _, key in ipairs({"fe_lon0", "fe_lat0", "fe_scale", "fe_xmin", "fe_xmax", "fe_ymin",
                      "fe_ymax", "fe_use_oom", "fe_spawn_assist", "fe_requested_scale"}) do
  local value = string.format("%.17g", params[key])
  data:extend({{type="noise-expression", name=key, expression=value}})
  props[key] = value
end
props.fe_oom_enabled = props.fe_use_oom
noise.fe_elevation_composed.expression =
  "if(fe_spawn_assist > 0.5, fe_spawn_assisted_elevation, fe_natural_elevation)"
noise.fe_elevation_earth.expression =
  "if(fe_d_box < 0, -50, if((fe_use_oom < 0.5) * (fe_d_box < 2), -1.2, max(-30, fe_elevation_composed)))"
noise.fe_earth_mask.expression = "if(fe_spawn_assist > 0.5, " .. noise.fe_earth_mask.expression .. ", fe_coarse_land)"
