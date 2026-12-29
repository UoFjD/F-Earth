-- Focused starter crude-oil regression across scales, seeds, locations and controls.
local scales = {32, 45, 64, 91, 128, 181, 256}
local seeds = {3436522328, 42, 963}
local sites = {
  {id="tasmania", lon=147.33, lat=-42.88,
   props={fe_03_region="fe_region_oceania", fe_04_oceania="fe_start_tasmania"}},
  {id="taipei", lon=121.53, lat=24.99,
   props={fe_03_region="fe_region_east_asia", fe_05_east_asia="fe_start_taipei"}},
  {id="madagascar", lon=49.1, lat=-18.1,
   props={fe_03_region="fe_region_africa", fe_12_africa="fe_start_madagascar"}},
}

local function set_site(names, site)
  for _, other in ipairs(sites) do
    for key in pairs(other.props) do names[key] = nil end
  end
  for key, value in pairs(site.props) do names[key] = value end
end

local function inspect_surface(s, site, scale)
  local values = s.calculate_tile_properties(
    {"fe_atlas_active", "fe_lon0", "fe_lat0", "fe_scale"}, {{0, 0}})
  assert(values.fe_atlas_active[1] == 1, "inactive earth surface")
  assert(math.abs(values.fe_lon0[1] - site.lon) < 0.001, "wrong site longitude")
  assert(math.abs(values.fe_lat0[1] - site.lat) < 0.001, "wrong site latitude")
  assert(math.abs(values.fe_scale[1] - scale) < 0.001, "wrong map scale")
  s.request_to_generate_chunks({0, 0}, 2)
  s.force_generate_chunk_requests()
  for dx = 9, 11 do
    for dy = -1, 1 do
      local tile = s.get_tile(dx, dy)
      assert(tile.name ~= "out-of-map" and not tile.prototype.fluid,
             "wet starter oil footprint")
    end
  end
  for _, entity in pairs(s.find_entities_filtered{
      area = {{9, -1}, {12, 2}}, type = "resource"}) do
    assert(entity.name == "crude-oil", "starter oil conflicts with " .. entity.name)
  end
  local oils = s.find_entities_filtered{name="crude-oil", position={0, 0}, radius=50}
  assert(#oils == 1, "expected one near-origin oil well")
  local oil = oils[1]
  assert(math.abs(oil.position.x - 10.5) < 0.0001
         and math.abs(oil.position.y - 0.5) < 0.0001, "starter oil tile moved")
  return oil
end

script.on_init(function()
  local base = game.surfaces.nauvis.map_gen_settings
  local names = base.property_expression_names
  assert(names.fe_atlas_active == "fe_atlas_nauvis")
  names.fe_01_layout = "fe_pacific"
  names.elevation = "fe_elevation_earth"
  local active = 0
  for _, site in ipairs(sites) do
    set_site(names, site)
    for _, scale in ipairs(scales) do
      names.fe_02_scale = "fe_scale_" .. scale
      for _, seed in ipairs(seeds) do
        base.seed = seed
        local s = game.create_surface(
          "oil-" .. scale .. "-" .. seed .. "-" .. site.id, base)
        local oil = inspect_surface(s, site, scale)
        assert(oil.amount == 450000, "unexpected starter oil amount")
        active = active + 1
        game.delete_surface(s)
      end
    end
  end

  -- Seed 6 at scale 32 with six-times solid starter deposits: suppress
  -- competitors on the pad and leave room for a pump after the freeplay wreck.
  base.seed = 6
  names.fe_02_scale = "fe_scale_32"
  set_site(names, sites[1])
  local solids = {}
  for _, ore in ipairs({"iron-ore", "copper-ore", "coal", "stone"}) do
    local control = base.autoplace_controls[ore]
    solids[ore] = {frequency = control.frequency, size = control.size, richness = control.richness}
    control.frequency, control.size, control.richness = 1, 6, 1
  end
  local stress = game.create_surface("oil-stress", base)
  local stress_oil = inspect_surface(stress, sites[1], 32)
  assert(stress_oil.amount == 450000, "unexpected stress oil amount")
  require("crash-site").create_crash_site(stress, {-5, -6}, {}, {})
  assert(#stress.find_entities_filtered{
    name = "crash-site-spaceship", position = {-5, -6}, radius = 1} > 0,
    "missing freeplay crash site")
  local pos = stress_oil.position
  local box = {{pos.x - 1.5, pos.y - 1.5}, {pos.x + 1.5, pos.y + 1.5}}
  for _, entity in pairs(stress.find_entities_filtered{area = box, type = {"tree", "simple-entity"}}) do
    entity.destroy()
  end
  assert(stress.can_place_entity{name = "pumpjack", position = pos, force = "player"},
         "pumpjack blocked near crash site")
  local pump = stress.create_entity{name = "pumpjack", position = pos, force = "player"}
  assert(pump and pump.valid, "pumpjack could not be built")
  pump.destroy()
  game.delete_surface(stress)
  for _, ore in ipairs({"iron-ore", "copper-ore", "coal", "stone"}) do
    local control = base.autoplace_controls[ore]
    local saved = solids[ore]
    control.frequency, control.size, control.richness = saved.frequency, saved.size, saved.richness
  end
  active = active + 1

  -- Richness scales the starter well; disabled controls remove it.
  base.seed = 42
  names.fe_02_scale = "fe_scale_64"
  set_site(names, sites[1])
  local controls = {}
  local function control_case(name, overrides)
    local settings = base.autoplace_controls["crude-oil"]
    for key, value in pairs({frequency = 1, size = 1, richness = 1}) do
      settings[key] = value
    end
    for key, value in pairs(overrides) do settings[key] = value end
    local s = game.create_surface("oil-control-" .. name, base)
    s.request_to_generate_chunks({0, 0}, 2)
    s.force_generate_chunk_requests()
    local oils = s.find_entities_filtered{name="crude-oil", position={0, 0}, radius=50}
    controls[name] = {count = #oils, amount = oils[1] and oils[1].amount or 0}
    game.delete_surface(s)
  end
  control_case("default", {})
  control_case("richness2", {richness = 2})
  control_case("richness0", {richness = 0})
  control_case("frequency0", {frequency = 0})
  control_case("size0", {size = 0})
  local settings = base.autoplace_controls["crude-oil"]
  settings.frequency, settings.size, settings.richness = 1, 1, 1
  assert(controls.default.count == 1 and controls.default.amount == 450000)
  assert(controls.richness2.count == 1 and controls.richness2.amount == 900000)
  for _, name in ipairs({"richness0", "frequency0", "size0"}) do
    assert(controls[name].count == 0, "disabled crude-oil control still placed oil")
  end

  -- An inactive map falls back to untouched native oil generation.
  names.fe_01_layout = nil
  local inactive = game.create_surface("oil-inactive", base)
  local active_flag = inactive.calculate_tile_properties(
    {"fe_atlas_active"}, {{0, 0}}).fe_atlas_active[1]
  assert(active_flag == 0, "inactive oil surface activated Earth")
  inactive.request_to_generate_chunks({0, 0}, 2)
  inactive.force_generate_chunk_requests()
  assert(#inactive.find_entities_filtered{
    name="crude-oil", position={0, 0}, radius=50} == 0, "inactive map got starter oil")
  game.delete_surface(inactive)

  log("FE_OIL " .. helpers.table_to_json({
    active_cases = active,
    stress = "seed6-scale32-size6-crash-pump",
    oil = {x = 10.5, y = 0.5, amount = 450000},
    controls = controls,
  }))
end)
