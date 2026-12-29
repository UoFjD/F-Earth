-- QA only. Read the actual registered startup controls in the loaded engine.
script.on_init(function()
  local names, booleans = {}, {}
  for name, setting in pairs(settings.startup) do
    if name:sub(1, 8) == "f-earth-" then
      names[#names + 1] = name:sub(9)
      if type(setting.value) == "boolean" then
        booleans[#booleans + 1] = name:sub(9)
      end
    end
  end
  table.sort(names)
  table.sort(booleans)
  assert(#names == 0 and #booleans == 0, "unexpected f-earth startup settings")
  local s = game.surfaces.nauvis
  local m = s.map_gen_settings
  local p = m.property_expression_names
  assert(p.fe_atlas_active == "fe_atlas_nauvis")
  for key, _ in pairs(p) do assert(not key:match("^fe_.*_on$")) end
  local values = s.calculate_tile_properties(
    {"fe_atlas_active", "fe_scale", "fe_lon0", "fe_lat0", "fe_ymin", "fe_ymax"}, {{0, 0}})
  assert(values.fe_atlas_active[1] == 1)
  local scale = values.fe_scale[1]
  assert(type(scale) == "number" and math.abs(scale - 128) < 1e-5)
  log("FE_PROBE base=" .. script.active_mods.base)
  for _, mod in ipairs({"alien-biomes", "alien-biomes-graphics"}) do
    if script.active_mods[mod] then log("FE_PROBE " .. mod .. "=" .. script.active_mods[mod]) end
  end
  log("FE_PROBE version=" .. script.active_mods["f-earth"])
  log("FE_PROBE seed=" .. m.seed)
  log("FE_PROBE scale=" .. string.format("%.17g", scale))
  log("FE_PROBE settings=" .. table.concat(names, ","))
  log("FE_PROBE booleans=" .. table.concat(booleans, ","))
  log("FE_PROBE done=1")
end)
