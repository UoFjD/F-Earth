-- Atlas is staged only for this profile. Keep inputs on the surface so an
-- existing world keeps its flags when the player's startup defaults change.
local noise = data.raw["noise-expression"]
local map_gen = data.raw.planet.nauvis.map_gen_settings
local props = map_gen.property_expression_names

local function define(name, expression, locals)
  data:extend({{type = "noise-expression", name = name,
                expression = expression, local_expressions = locals}})
end

local function switch(property, setting)
  if not noise[property] then define(property, "0") end
  props[property] = settings.startup["f-earth-" .. setting].value and "1" or "0"
end

define("fe_atlas_on", "0")
props.fe_atlas_on = "1"
define("fe_atlas_active", "(fe_atlas_on > 0.5) * (fe_earth_exempt < 0.5)")
switch("fe_rivers_on", "rivers")
switch("fe_canals_on", "canals")
switch("fe_fords_on", "river-fords")
switch("fe_climate_on", "climate")
switch("fe_ridges_on", "mountains")
switch("fe_ores_on", "resources")

-- Cut channels before spawn assistance. Keep the coarse resource mask
-- independent of all detailed coast and channel terms.
require("prototypes.generated.water")
local natural = noise.fe_natural_elevation
natural.expression = "if(fe_atlas_active * (fe_rivers_on + fe_canals_on > 0.5), min("
                     .. natural.expression .. ", fe_water_cut), " .. natural.expression .. ")"
local shallow = data.raw.tile["water-shallow"]
shallow.autoplace = shallow.autoplace or {}
local prior = shallow.autoplace.probability_expression or "-inf"
if prior == "" then prior = "-inf" end
shallow.autoplace.probability_expression =
  "if(fe_atlas_active * (fe_rivers_on > 0.5) * (fe_fords_on > 0.5),"
  .. " if((fe_d_box > 1) * (fe_earth_fine > 0) * (elevation < 0) * (fe_ford_mask > 0)"
  .. " * ((fe_spawn_assist < 0.5) + (fe_spawn_dist > 185)), 10000, " .. prior .. "), " .. prior .. ")"
map_gen.autoplace_settings.tile.settings["water-shallow"] = {}

-- Only map Nauvis properties. Use the original expression when a layer is
-- disabled or a preset explicitly chooses its own elevation.
local function bind(key, flag, expression)
  local fallback = props[key] or noise[key].expression
  local name = "fe_atlas_" .. key
  define(name, "if(fe_atlas_active * (" .. flag .. " > 0.5), " .. expression .. ", " .. fallback .. ")")
  props[key] = name
end

require("prototypes.generated.climate")
bind("temperature", "fe_climate_on",
     "clamp(max(fe_climate_temperature, 7 + 0.5 * fe_climate_temperature) + temperature_basic - 15, -20, 50)")
bind("moisture", "fe_climate_on",
     "clamp(1.08 * fe_climate_moisture - 0.11 + moisture_adjusted_bias"
     .. " + (0.13 + min(fe_climate_moisture, 1 - fe_climate_moisture)) * moisture_noise, 0, 1)")
bind("aux", "fe_climate_on",
     "clamp(aux_nauvis + 0.25 * (0.45 - fe_climate_moisture), 0, 1)")

require("prototypes.generated.relief")
-- One contour surrounds each band. Interrupt it in both directions so that
-- long ranges leave regular crossings, in addition to seeded natural breaks.
define("fe_mountain_pass", "min(abs(x - 432 * floor(x / 432 + 0.5)),"
       .. " abs(y - 432 * floor(y / 432 + 0.5))) < 12")
-- Turning cliffs off can set the interval to infinity. Keep both sampled
-- properties finite even when the engine skips cliff placement.
define("fe_cliff_spacing", "clamp(cliff_elevation_interval, 1, 160)")
define("fe_mountain_density",
       "10 * (distance > 245) * (fe_mountain_pass < 0.5) * (cliff_richness > 0)"
       .. " * (gaps < clamp(0.52 + 0.35 * log2(max(0.01, cliff_richness))"
       .. " + 0.25 * log2(40 / fe_cliff_spacing), -1, 1))",
       {gaps = "basis_noise(x / 45, y / 45, map_seed, 8341, 1, 1)"})
bind("cliff_elevation", "fe_ridges_on",
     "clamp(cliff_elevation_0, -1000, 1000) + fe_cliff_spacing * clamp(fe_ridge_bank / 42, -0.45, 0.45)")
bind("cliffiness", "fe_ridges_on", "fe_mountain_density")

require("prototypes.atlas_resources")(props, define)
