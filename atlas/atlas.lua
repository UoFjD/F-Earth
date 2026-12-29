-- All geography belongs to the Nauvis map. Other surfaces retain their own defaults.
local noise = data.raw["noise-expression"]
local map_gen = data.raw.planet.nauvis.map_gen_settings
local props = map_gen.property_expression_names

local function define(name, expression, locals)
  data:extend({{type = "noise-expression", name = name,
                expression = expression, local_expressions = locals}})
end

-- The preset selects the layout. Other planets can inherit that property,
-- so only Nauvis binds the active expression.
define("fe_atlas_active", "0")
define("fe_atlas_nauvis", "fe_01_layout >= 0")
props.fe_atlas_active = "fe_atlas_nauvis"
require("prototypes.generated.volcanoes")
local biomes = mods["alien-biomes"] and require("prototypes.biomes")(define) or {}

if not mods["alien-biomes"] then
  -- A dark cone and rust-coloured crater using ordinary Nauvis ground.
  local function ash(name, threshold, priority)
    local tile = data.raw.tile[name]
    local ap = tile and tile.autoplace
    if ap and type(ap.probability_expression) == "string" then
      ap.probability_expression = "if(fe_atlas_active * (fe_volcano > " .. threshold
        .. "), " .. priority .. ", " .. ap.probability_expression .. ")"
    end
  end
  ash("dirt-7", 0, 50)
  ash("red-desert-2", 0.68, 60)
end

-- Cut channels before spawn assistance. Keep the coarse resource mask
-- independent of all detailed coast and channel terms.
require("prototypes.generated.water")
local natural = noise.fe_natural_elevation
natural.expression = "min(" .. natural.expression .. ", fe_water_cut)"
local shallow = data.raw.tile["water-shallow"]
shallow.autoplace = shallow.autoplace or {}
local prior = shallow.autoplace.probability_expression or "-inf"
if prior == "" then prior = "-inf" end
shallow.autoplace.probability_expression =
  "if(fe_atlas_active, if((fe_d_box > 1) * (fe_earth_fine > 0)"
  .. " * (elevation < 0) * (fe_ford_mask > 0)"
  .. " * (fe_spawn_floor < 0), 10000, " .. (biomes.shallow or prior) .. "), " .. prior .. ")"
map_gen.autoplace_settings.tile.settings["water-shallow"] = {}

local function bind(key, expression)
  -- A planet property would override the explicit choices of island/lakes.
  -- Gate the default instead. Keep the original expression's locals in scope.
  local source, original = noise[key], "fe_original_" .. key
  define(original, source.expression, source.local_expressions)
  source.expression = "if(fe_atlas_active, " .. expression .. ", " .. original .. ")"
  source.local_expressions = nil
end

require("prototypes.generated.climate")
bind("temperature", biomes.temperature or
     "clamp(max(fe_climate_temperature, 7 + 0.5 * fe_climate_temperature) + temperature_basic - 15, -20, 50)")
bind("moisture", biomes.moisture or
     "clamp(1.08 * fe_climate_moisture - 0.11 + moisture_adjusted_bias"
     .. " + (0.13 + min(fe_climate_moisture, 1 - fe_climate_moisture)) * moisture_noise, 0, 1)")
bind("aux", biomes.aux or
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
bind("cliff_elevation",
     "clamp(cliff_elevation_0, -1000, 1000) + fe_cliff_spacing * clamp(fe_ridge_bank / 42, -0.45, 0.45)")
bind("cliffiness", "fe_mountain_density")

local patch, finish = require("prototypes.spawn")(define)
require("prototypes.atlas_resources")(props, define, patch)
finish()
