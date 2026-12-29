-- Disposable probe. Check seeded wells and extract oil after the freeplay crash.
local crash = require("crash-site")
local sites = {
  {region="oceania", key="fe_04_oceania", id="tasmania", lon=147.33, lat=-42.88},
  {region="east_asia", key="fe_05_east_asia", id="taipei", lon=121.53, lat=24.99},
  {region="africa", key="fe_12_africa", id="madagascar", lon=49.1, lat=-18.1}
}
local solid_ores = {"iron-ore", "copper-ore", "coal", "stone"}
local well_tiles = {
  {12, -4}, {8, -10}, {0, -14}, {-6, -13},
  {-10, 9}, {-4, 13}, {5, 12}, {11, 6}, {10, 0}
}
local function known_tile(x, y)
  for _, tile in ipairs(well_tiles) do
    if tile[1] == x and tile[2] == y then return true end
  end
  return false
end
local seen_tiles = {}
local function remember(x, y)
  seen_tiles[x .. "," .. y] = true
end

local function sample(site, scale, seed, options)
  options = options or {}
  local settings = game.surfaces.nauvis.map_gen_settings
  local names = settings.property_expression_names
  local saved_layout, saved_elevation = names.fe_01_layout, names.elevation
  local saved_lon, saved_lat = names.fe_lon0, names.fe_lat0
  local oil = settings.autoplace_controls["crude-oil"]
  oil.frequency, oil.size, oil.richness = 1, 1, 1
  for key, value in pairs(options.oil or {}) do oil[key] = value end
  for _, ore in ipairs(solid_ores) do
    local control = settings.autoplace_controls[ore]
    control.frequency, control.richness = 1, 1
    control.size = options.stress and 6 or 1
  end
  names.fe_02_scale = "fe_scale_" .. scale
  names.fe_03_region = "fe_region_" .. site.region
  for _, other in ipairs(sites) do names[other.key] = nil end
  names[site.key] = "fe_start_" .. site.id
  if options.inactive then names.fe_01_layout, names.elevation = nil, nil end
  if options.override then
    names.fe_lon0, names.fe_lat0 = "-135", "-25"
  else
    names.fe_lon0, names.fe_lat0 = nil, nil
  end
  settings.seed = seed
  local tag = options.tag or (site.id .. "-" .. scale .. "-" .. seed)
  local s = game.create_surface("oil-test-" .. tag, settings)
  local p = s.calculate_tile_properties({
    "fe_atlas_active", "fe_scale", "fe_lon0", "fe_lat0", "fe_well_x", "fe_well_y"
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
  assert(known_tile(wx, wy), "well tile outside candidate pool")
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
    local clearing = {{wx - 2, wy - 2}, {wx + 3, wy + 3}}
    assert(s.count_entities_filtered{
      area=clearing, type={"tree", "simple-entity"}} == 0,
      "starter clearing contains vegetation or rocks")
    if not options.inactive and not options.override then remember(wx, wy) end
    if options.stress then
      crash.create_crash_site(s, {-5,-6}, {}, {})
      for _, e in pairs(s.find_entities_filtered{
          area=clearing, type={"tree","simple-entity"}}) do e.destroy() end
      local spec = {name="pumpjack", position=well.position, force="player"}
      assert(s.can_place_entity(spec), "pumpjack blocked after crash")
      storage.pump = assert(s.create_entity(spec))
      storage.well = well
    end
  end
  if not options.stress then game.delete_surface(s) end
  names.fe_01_layout, names.elevation = saved_layout, saved_elevation
  names.fe_lon0, names.fe_lat0 = saved_lon, saved_lat
  oil.frequency, oil.size, oil.richness = 1, 1, 1
  for _, ore in ipairs(solid_ores) do
    local control = settings.autoplace_controls[ore]
    control.frequency, control.size, control.richness = 1, 1, 1
  end
  return wx, wy
end

script.on_init(function()
  for _,site in ipairs(sites) do
    for _,seed in ipairs({3436522328, 42, 963}) do sample(site, 32, seed) end
  end
  for _,scale in ipairs({45, 64, 91, 128, 181, 256}) do sample(sites[1], scale, 42) end
  local first_x, first_y = sample(sites[1], 32, 42, {tag="repeat-a"})
  local repeat_x, repeat_y = sample(sites[1], 32, 42, {tag="repeat-b"})
  assert(first_x == repeat_x and first_y == repeat_y, "well seed not repeatable")
  local distinct = 0
  for _ in pairs(seen_tiles) do distinct = distinct + 1 end
  assert(distinct > 1, "seeded wells did not vary across seeds/sites/scales")
  sample(sites[1], 32, 42, {override=true, tag="override"})
  for _,key in ipairs({"frequency", "size", "richness"}) do
    sample(sites[1], 32, 42, {oil={[key]=0}, amount=0, tag=key})
  end
  sample(sites[1], 32, 42, {oil={richness=2}, amount=900000, tag="rich"})
  sample(sites[1], 32, 42, {inactive=true, amount=0, tag="inactive"})
  -- At 600% size this seed puts iron on the pad without the reservation.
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
