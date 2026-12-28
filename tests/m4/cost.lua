-- QA only. Read the actual registered startup controls in the loaded engine.
script.on_init(function()
  local names, booleans = {}, {}
  for name,setting in pairs(settings.startup) do
    if name:sub(1,8) == "f-earth-" then
      names[#names+1] = name:sub(9)
      if type(setting.value) == "boolean" then booleans[#booleans+1] = name:sub(9) end
    end
  end
  table.sort(names)
  table.sort(booleans)
  local m = game.surfaces.nauvis.map_gen_settings
  local p = m.property_expression_names
  assert(p.fe_atlas_active == "fe_atlas_nauvis")
  for key,_ in pairs(p) do assert(not key:match("^fe_.*_on$")) end
  log("FE_PROBE base="..script.active_mods.base)
  log("FE_PROBE version="..script.active_mods["f-earth"])
  log("FE_PROBE seed="..m.seed)
  log("FE_PROBE scale="..p.fe_scale)
  log("FE_PROBE settings="..table.concat(names,","))
  log("FE_PROBE booleans="..table.concat(booleans,","))
  log("FE_PROBE done=1")
end)
