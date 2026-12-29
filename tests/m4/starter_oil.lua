-- Disposable probe. Check seeded wells and extract oil after the freeplay crash.
local crash = require("crash-site")
local sites = {
  {region="oceania", key="fe_04_oceania", id="tasmania", lon=147.33, lat=-42.88},
  {region="east_asia", key="fe_05_east_asia", id="taipei", lon=121.53, lat=24.99},
  {region="africa", key="fe_12_africa", id="madagascar", lon=49.1, lat=-18.1}
}
local function sample(site, scale, seed, options)
  options = options or {}
  local settings = game.surfaces.nauvis.map_gen_settings
  local names = settings.property_expression_names
  for key, value in pairs(options.oil or {}) do
    settings.autoplace_controls["crude-oil"][key] = value
  end
  if options.stress then
    for _, ore in ipairs({"iron-ore","copper-ore","coal","stone"}) do
      settings.autoplace_controls[ore].size = 6
    end
  end
  names.fe_02_scale = "fe_scale_" .. scale
  names.fe_03_region = "fe_region_" .. site.region
  names[site.key] = "fe_start_" .. site.id
  if options.inactive then names.fe_01_layout, names.elevation = nil, nil end
  if options.override then
    names.fe_lon0, names.fe_lat0 = "-135", "-25"
  end
  settings.seed = seed
  local tag = options.tag or (site.id .. "-" .. scale .. "-" .. seed)
  local s = game.create_surface("oil-test-" .. tag, settings)
  local p = s.calculate_tile_properties({
    "fe_atlas_active", "fe_scale", "fe_lon0", "fe_lat0", "fe_well_x", "fe_well_y", "fe_well_mask"
  }, {{0,0}})
  assert(p.fe_atlas_active[1] == (options.inactive and 0 or 1))
  if not options.inactive then
    assert(p.fe_scale[1] == scale, "wrong oil test scale")
    if options.override then
      assert(math.abs(p.fe_lon0[1] + 135) < 0.001
             and math.abs(p.fe_lat0[1] + 25) < 0.001, "wrong override coords")
      assert(p.fe_well_x[1] == 10 and p.fe_well_y[1] == 0,
             "overridden coordinates did not use fallback well")
    else
      assert(math.abs(p.fe_lon0[1] - site.lon) < 0.001
             and math.abs(p.fe_lat0[1] - site.lat) < 0.001, "wrong oil test site")
    end
  end
  local wx, wy = p.fe_well_x[1], p.fe_well_y[1]
  assert(wx*wx + wy*wy < 30^2, "well outside dry core")
  assert((wx == 10 and wy == 0) == (p.fe_well_mask[1] == 0), "unexpected fallback")
  s.request_to_generate_chunks({0,0}, 1)
  s.force_generate_chunk_requests()
  local wells = s.find_entities_filtered{name="crude-oil", position={0,0}, radius=32}
  local amount = options.amount or 450000
  assert(#wells == (amount > 0 and 1 or 0), "unexpected oil count at " .. site.id .. "/" .. seed)
  if amount > 0 then
    local well = wells[1]
    assert(well.amount == amount
           and math.abs(well.position.x - (wx + 0.5)) < 0.0001
           and math.abs(well.position.y - (wy + 0.5)) < 0.0001,
           "well does not match map-constant tile")
    local pad = {{wx - 1, wy - 1}, {wx + 2, wy + 2}}
    assert(s.count_entities_filtered{area=pad, type="resource"} == 1,
           "occupied pump footprint")
    -- A tree rooted outside the clearing can overlap its edge. Check the
    -- actual pumpjack footprint after the wreck, without removing obstacles.
    crash.create_crash_site(s, {-5,-6}, {}, {})
    local spec = {name="pumpjack", position=well.position, force="player"}
    assert(s.can_place_entity(spec), "pumpjack blocked after crash at " .. tag)
    if options.stress then
      storage.pump = assert(s.create_entity(spec))
      storage.well = well
    end
  end
  if not options.stress then game.delete_surface(s) end
  return wx, wy
end

script.on_init(function()
  for _,site in ipairs(sites) do
    local positions = {}
    for _,seed in ipairs({3436522328,42,963,42}) do
      local x,y = sample(site, 32, seed, positions[seed] and {tag="repeat-"..site.id})
      local key = x .. "," .. y
      assert(not positions[seed] or positions[seed] == key, "same seed moved the well")
      positions[seed] = key
    end
    assert(positions[42] ~= positions[963] or positions[42] ~= positions[3436522328],
           "well did not vary with seed at " .. site.id)
  end
  for _,scale in ipairs({45,64,91,128,181,256}) do sample(sites[1], scale, 42) end
  sample(sites[1], 32, 42, {override=true, tag="override"})
  for _,key in ipairs({"frequency", "size", "richness"}) do
    sample(sites[1], 32, 42, {oil={[key]=0}, amount=0, tag=key})
  end
  sample(sites[1], 32, 42, {oil={richness=2}, amount=900000, tag="rich"})
  sample(sites[1], 32, 42, {inactive=true, amount=0, tag="inactive"})
  -- Check clearance and oil production with oversized starting deposits.
  sample(sites[1], 32, 6, {stress=true})
end)

script.on_event(defines.events.on_tick, function(event)
  local pump = storage.pump
  pump.energy = 1000000
  if event.tick == 121 then
    local fluid = pump.get_fluid(1)
    assert(pump.mining_target == storage.well and fluid and fluid.name == "crude-oil")
    assert(fluid.amount > 0 and storage.well.amount < 450000, "starter well did not produce")
    log("FE_OIL " .. helpers.table_to_json({pumped=fluid.amount, remaining=storage.well.amount}))
  end
end)
