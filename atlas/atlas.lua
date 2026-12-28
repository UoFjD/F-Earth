-- Atlas preview: native rivers, canals and shallow river fords on Nauvis.
local atlas = {}

local function setting_on(settings_table, name)
  local startup = settings_table
  if type(startup) == "table" and type(startup.startup) == "table" then
    startup = startup.startup
  end
  local entry = nil
  if type(startup) == "table" then
    entry = startup[name]
  end
  local value = nil
  if type(entry) == "table" then
    value = entry.value
  end
  if value == nil then
    return true
  end
  return value == true or value == 1
end

function atlas.apply(data_table, settings_table)
  data_table:extend({
    {
      type = "noise-expression",
      name = "fe_atlas_on",
      expression = "0",
    },
    {
      type = "noise-expression",
      name = "fe_rivers_on",
      expression = "0",
    },
    {
      type = "noise-expression",
      name = "fe_atlas_active",
      expression = "(fe_atlas_on > 0.5) * (fe_earth_exempt < 0.5)",
    },
  })
  require("prototypes.generated.water")

  local planet = data_table.raw.planet and data_table.raw.planet.nauvis
  local map_gen = planet and planet.map_gen_settings
  if not map_gen then
    return
  end
  map_gen.property_expression_names = map_gen.property_expression_names or {}
  local props = map_gen.property_expression_names
  props.fe_atlas_on = "1"
  props.fe_rivers_on = setting_on(settings_table, "f-earth-rivers") and "1" or "0"
  props.fe_canals_on = setting_on(settings_table, "f-earth-canals") and "1" or "0"
  props.fe_fords_on = setting_on(settings_table, "f-earth-river-fords") and "1" or "0"

  local noise = data_table.raw["noise-expression"]
  local natural = noise and noise.fe_natural_elevation
  if natural then
    natural.expression = "min(" .. natural.expression
      .. ", if(fe_atlas_active, fe_water_cut,100))"
  end

  local shallow = data_table.raw.tile and data_table.raw.tile["water-shallow"]
  if shallow then
    shallow.autoplace = shallow.autoplace or {}
    local prior = shallow.autoplace.probability_expression
    if prior == nil or prior == "" then
      prior = "-inf"
    end
    shallow.autoplace.probability_expression =
      "if(fe_atlas_active * (fe_d_box > 1) * (fe_earth_fine > 0)"
      .. " * (elevation < 0) * (fe_ford_mask > 0)"
      .. " * ((fe_spawn_assist < 0.5) + (fe_spawn_dist > 185)),"
      .. " 10000, " .. prior .. ")"
  end
  map_gen.autoplace_settings = map_gen.autoplace_settings or {}
  map_gen.autoplace_settings.tile = map_gen.autoplace_settings.tile or {}
  map_gen.autoplace_settings.tile.settings =
    map_gen.autoplace_settings.tile.settings or {}
  map_gen.autoplace_settings.tile.settings["water-shallow"] = {}
end

if data then
  atlas.apply(data, settings)
end

return atlas
