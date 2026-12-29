-- Installed only by the test runner. Observe the same native choices a client loads.
local names = {"fe_01_layout", "fe_03_region", "fe_requested_scale", "fe_scale",
  "fe_lon0", "fe_lat0", "fe_start_index", "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
  "fe_atlas_active", "fe_oom_enabled"}

local function inspect()
  for key in pairs(settings.startup) do
    assert(key:sub(1, 8) ~= "f-earth-", "unexpected startup setting " .. key)
  end
  local s = game.surfaces.nauvis
  local m = s.map_gen_settings
  local ex = helpers.parse_map_exchange_string(game.get_map_exchange_string()).map_gen_settings
  local out = {base=script.active_mods.base, mod=script.active_mods["f-earth"],
    expansion=script.active_mods["space-age"] or "off", seed=m.seed, choices={}}
  assert(ex.seed == m.seed)
  assert(m.property_expression_names.fe_atlas_active == "fe_atlas_nauvis",
    "missing Nauvis atlas property")
  for k,v in pairs(m.property_expression_names) do
    if k:match("^fe_%d%d_") or k == "fe_lon0" or k == "fe_lat0" or k == "elevation" then
      assert(ex.property_expression_names[k] == v, "lost exchange option " .. k)
      out.choices[k] = v
    end
  end
  local values = s.calculate_tile_properties(names, {{0,0},{480,-321}})
  for _,k in ipairs(names) do
    assert(values[k][1] == values[k][2], "spatially varying parameter " .. k)
    out[k] = values[k][1]
  end
  local active = out.fe_atlas_active > 0.5
  if active then
    assert(out.fe_oom_enabled > 0.5, "missing active out-of-map flag")
    assert(out.fe_01_layout == 0 or out.fe_01_layout == 1, "invalid active layout")
    local natural = s.calculate_tile_properties({"fe_natural_elevation"}, {{0,0}}).fe_natural_elevation[1]
    if out.fe_start_index == 0 then
      -- A random land start must not be an island built by spawn assistance.
      assert(natural > 0, "random land selected water before protection")
    end
    local ocean = out.choices.fe_lon0 ~= nil
    s.request_to_generate_chunks({0,0}, ocean and 6 or 3)
    s.force_generate_chunk_requests()
    assert(s.get_tile(44,12).prototype.fluid, "missing pond")
    for y=-32,32 do
      for x=-32,32 do
        if x*x+y*y <= 32*32 then
          local tile = s.get_tile(x,y)
          assert(tile.name ~= "out-of-map" and not tile.prototype.fluid, "wet spawn core")
        end
      end
    end
    local well = s.calculate_tile_properties({"fe_well_x", "fe_well_y"}, {{0,0}})
    local wx, wy = well.fe_well_x[1], well.fe_well_y[1]
    assert(wx == math.floor(wx) and wy == math.floor(wy), "non-integer well tile")
    if out.choices.fe_lon0 ~= nil or out.choices.fe_lat0 ~= nil then
      assert(wx == 10 and wy == 0, "overridden coordinates must use the fallback well")
    end
    local oils = s.find_entities_filtered{name="crude-oil", position={0,0}, radius=50}
    assert(#oils == 1, "missing starter oil well")
    local oil = oils[1]
    assert(math.abs(oil.position.x - (wx + 0.5)) < 0.0001
           and math.abs(oil.position.y - (wy + 0.5)) < 0.0001, "starter oil moved")
    assert(oil.amount == 450000, "starter oil amount")
    local pad = {{wx - 1, wy - 1}, {wx + 2, wy + 2}}
    for _, entity in pairs(s.find_entities_filtered{area=pad, type="resource"}) do
      assert(entity.name == "crude-oil", "starter oil conflicts with " .. entity.name)
    end
    out.oil = oil.amount
    if ocean then
      out.natural = natural
      assert(out.natural < 0, "ocean regression fixture on land")
      out.ores = {}
      for _,name in ipairs({"iron-ore","copper-ore","coal","stone"}) do
        local amount = 0
        for _,r in pairs(s.find_entities_filtered{name=name,position={0,0},radius=150}) do
          amount = amount + r.amount
        end
        assert(amount > 0, "missing starting resource " .. name)
        out.ores[name] = amount
      end
    end
  else
    assert(out.fe_oom_enabled == 0, "inactive out-of-map flag")
    assert(out.fe_01_layout == -1, "inactive layout default")
  end
  assert(out.fe_xmin >= -990000 and out.fe_xmax <= 990000)
  assert(out.fe_ymin >= -990000 and out.fe_ymax <= 990000)
  assert(out.fe_xmin <= -192 and out.fe_xmax >= 192 and out.fe_ymin <= -192 and out.fe_ymax >= 192)
  log("FE_START " .. helpers.table_to_json(out))
end
script.on_init(inspect)
script.on_event(defines.events.on_tick, function(e)
  if e.tick == 5 then inspect() end
end)
