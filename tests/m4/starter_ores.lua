-- QA only. Draw the same starter candidates at full size, compressed on
-- dry land, and compressed on ocean with the shipped spawn protection.
local ores = {"iron-ore", "copper-ore", "coal", "stone"}
local seeds = require("seeds")
local function sample(settings, mode)
  local names = settings.property_expression_names
  names.fe_test_ratio = mode == "reference" and "1" or "fe_start_ratio"
  names.elevation = mode == "ocean" and "fe_elevation_earth" or "2"
  local s = game.create_surface("ore-" .. mode .. names.fe_02_scale .. "-" .. settings.seed, settings)
  local v = s.calculate_tile_properties(
    {"fe_atlas_active", "fe_test_ratio", "fe_scale", "elevation"}, {{0,0}, {200,0}})
  assert(v.fe_atlas_active[1] == 1)
  assert((v.elevation[2] < 0) == (mode == "ocean"))
  local ratio = v.fe_test_ratio[1]
  s.request_to_generate_chunks({0,0}, math.ceil(184 * ratio / 32))
  s.force_generate_chunk_requests()
  local result = {ratio=ratio, scale=v.fe_scale[1], seed=settings.seed}
  if mode == "ocean" then
    -- Neighbour correction can still replace land after sampling elevation.
    for y=-32,32 do for x=-32,32 do
      if x*x+y*y <= 32*32 then
        assert(not s.get_tile(x,y).prototype.fluid,
          "water inside dry core at " .. x .. "," .. y .. " scale " .. result.scale)
      end
    end end
  end
  local well = s.calculate_tile_properties({"fe_well_x", "fe_well_y"}, {{0,0}})
  assert(well.fe_well_x[1] == 10 and well.fe_well_y[1] == 0,
         "overridden coordinates did not fall back to (10,0)")
  local oil = s.find_entities_filtered{name="crude-oil", position={0,0}, radius=50}
  assert(#oil == 1 and oil[1].amount == 450000
         and math.abs(oil[1].position.x - 10.5) < 0.0001
         and math.abs(oil[1].position.y - 0.5) < 0.0001,
         "starter oil missing or changed in " .. mode)
  for _, name in ipairs(ores) do
    local items = s.find_entities_filtered{name=name, position={0,0}, radius=184 * ratio}
    local amount = 0
    for _, item in pairs(items) do amount = amount + item.amount end
    result[name] = {tiles=#items, amount=amount}
  end
  game.delete_surface(s)
  return result
end

script.on_init(function()
  local settings = game.surfaces.nauvis.map_gen_settings
  local names = settings.property_expression_names
  names.fe_lon0, names.fe_lat0 = "-135", "-25"
  for _, scale in ipairs({32, 45, 64}) do
    names.fe_02_scale = "fe_scale_" .. scale
    for _, seed in ipairs(seeds) do
      settings.seed = seed
      local row = {}
      for _, mode in ipairs({"reference", "dry", "ocean"}) do
        row[mode] = sample(settings, mode)
      end
      assert(row.reference.ratio == 1 and row.dry.ratio == row.ocean.ratio)
      assert(math.abs(row.ocean.ratio - ({[32]=0.5,[45]=0.680511475,[64]=1})[scale]) < 1e-6)
      for _, name in ipairs(ores) do
        local ref, dry, sea = row.reference[name], row.dry[name], row.ocean[name]
        local message = name .. " at scale " .. scale .. " seed " .. seed
        assert(ref.amount > 0 and sea.tiles > 0, "missing " .. message)
        assert(math.abs(dry.amount / ref.amount - 1) < 0.03, "amount drift for " .. message)
        assert(math.abs(dry.tiles / ref.tiles - row.dry.ratio ^ 2) < 0.08, "area drift for " .. message)
        assert(sea.amount == dry.amount and sea.tiles == dry.tiles, "submerged " .. message)
      end
      log("FE_ORES " .. helpers.table_to_json(row))
    end
  end
end)
