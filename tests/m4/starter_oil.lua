-- Disposable probe. Check actual wells and extract oil after the freeplay crash.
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
  names.fe_02_scale = "fe_scale_" .. scale
  names.fe_03_region = "fe_region_" .. site.region
  names[site.key] = "fe_start_" .. site.id
  if options.inactive then names.fe_01_layout, names.elevation = nil, nil end
  settings.seed = seed
  for k,v in pairs(options.oil or {}) do settings.autoplace_controls["crude-oil"][k] = v end
  if options.stress then
    for _, ore in ipairs({"iron-ore", "copper-ore", "coal", "stone"}) do
      settings.autoplace_controls[ore].size = 6
    end
  end
  local s = game.create_surface("oil-test-" .. (options.tag or (site.id .. "-" .. scale .. "-" .. seed)), settings)
  local p = s.calculate_tile_properties({"fe_atlas_active", "fe_scale", "fe_lon0", "fe_lat0"}, {{0,0}})
  assert(p.fe_atlas_active[1] == (options.inactive and 0 or 1))
  if not options.inactive then
    assert(p.fe_scale[1] == scale and math.abs(p.fe_lon0[1] - site.lon) < 0.001
           and math.abs(p.fe_lat0[1] - site.lat) < 0.001, "wrong oil test site")
  end
  s.request_to_generate_chunks({0,0}, 1)
  s.force_generate_chunk_requests()
  local wells = s.find_entities_filtered{name="crude-oil", position={0,0}, radius=32}
  local amount = options.amount or 450000
  assert(#wells == (amount > 0 and 1 or 0), "unexpected oil count at " .. site.id .. "/" .. seed)
  if amount > 0 then
    local well = wells[1]
    assert(well.amount == amount and well.position.x == 10.5 and well.position.y == 0.5)
    local pad = {{9,-1},{12,2}}
    assert(s.count_entities_filtered{area=pad, type="resource"} == 1, "occupied pump footprint")
    if options.stress then
      crash.create_crash_site(s, {-5,-6}, {}, {})
      for _,e in pairs(s.find_entities_filtered{area=pad, type={"tree","simple-entity"}}) do e.destroy() end
      local spec = {name="pumpjack", position=well.position, force="player"}
      assert(s.can_place_entity(spec), "pumpjack blocked after crash")
      storage.pump = assert(s.create_entity(spec))
      storage.well = well
      return
    end
  end
  game.delete_surface(s)
end

script.on_init(function()
  for _,site in ipairs(sites) do
    for _,seed in ipairs({3436522328, 42, 963}) do sample(site, 32, seed) end
  end
  for _,scale in ipairs({45, 64, 91, 128, 181, 256}) do sample(sites[1], scale, 42) end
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
