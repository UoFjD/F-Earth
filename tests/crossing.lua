-- Temporary headless verification mod, installed only by run_crossing.py.
-- Routes are observations of seed 42, never inputs to the Earth compiler.
-- x, island y, mainland y, water tiles, mainland ore search centre.
local routes = {
  [150] = {-277, -302, -642, 339, -147, -664},
  [270] = {-499, -544, -1155, 610, -749, -1438},
  [450] = {-833, -908, -1925, 1016, -946, -2140},
}
local surface, force, character, scale, route
local sources, mines, burners = {}, {}, {}
local hand_mined = {stone = 0, coal = 0}
local collected = {stone = 0, coal = 0, ["iron-plate"] = 0, ["copper-plate"] = 0}
local fuel, red, green = 0, 0, 0
local lab, outpost, belt, receiver
local research_tick, bridge_tick, first_tick
local loaded, finished = 0, false

local function count(name)
  return character.get_item_count(name)
end

local function spend(name, amount)
  assert(character.remove_item{name = name, count = amount} == amount, "Shortage of " .. name)
end

local function spec(name, x, y, direction)
  return {
    name = name, position = {x, y}, direction = direction or defines.direction.north,
    force = force, build_check_type = defines.build_check_type.manual,
  }
end

-- Construction and hauling ignore walking time but remove actual items.
local function place(plan)
  if not surface.can_place_entity(plan) then
    local obstacles = surface.find_entities_filtered{
      type = {"tree", "simple-entity"}, position = plan.position, radius = 3,
    }
    for _, entity in pairs(obstacles) do character.mine_entity(entity) end
  end
  assert(surface.can_place_entity(plan), "Cannot place " .. plan.name .. " at " .. serpent.line(plan.position))
  spend(plan.name, 1)
  local entity = assert(surface.create_entity(plan))
  if entity.get_fuel_inventory() then burners[#burners + 1] = entity end
  return entity
end

-- Only use the game's craft queue, including intermediate recipes and time.
local function ready(name, target)
  local missing = target - count(name)
  if missing <= 0 then return true end
  local recipe = force.recipes[name]
  if character.crafting_queue_size == 0 and recipe.enabled then
    local batches = math.ceil(missing / recipe.products[1].amount)
    local n = math.min(batches, character.get_craftable_count(name), 25)
    if n > 0 then
      assert(character.begin_crafting{recipe = name, count = n, silent = true} == n)
    end
  end
  return false
end

local function gather()
  if count("wood") < 8 then
    local trees = surface.find_entities_filtered{position = {0, 0}, radius = 150, type = "tree"}
    for _, tree in pairs(trees) do
      character.mine_entity(tree)
      if count("wood") >= 40 then break end
    end
  end
  -- At most one successful hand extraction of coal or stone per second.
  local name = count("coal") < 20 and "coal" or "stone"
  if name == "stone" and count("stone") >= 40 then return end
  local ore = sources[name]
  while #ore > 0 do
    if ore[#ore].valid then
      local before = count(name)
      character.mine_entity(ore[#ore])
      local gain = count(name) - before
      if gain > 0 then
        hand_mined[name] = hand_mined[name] + gain
        return
      end
    end
    ore[#ore] = nil
  end
end

-- Rank the four resource cells under a north-facing 2 × 2 burner drill.
local function sites(ore)
  local choices, amounts = {}, {}
  for _, cell in pairs(ore) do
    if cell.valid then
      local x, y = math.floor(cell.position.x), math.floor(cell.position.y)
      amounts[x + 10000 * y] = cell.amount
      choices[#choices + 1] = {x = x, y = y}
    end
  end
  for _, site in ipairs(choices) do
    local k = site.x + 10000 * site.y
    site.amount = amounts[k] + (amounts[k - 1] or 0)
      + (amounts[k - 10000] or 0) + (amounts[k - 10001] or 0)
  end
  table.sort(choices, function(a, b)
    if a.amount ~= b.amount then return a.amount > b.amount end
    if a.y ~= b.y then return a.y < b.y end
    return a.x < b.x
  end)
  return choices
end

local plates = {["iron-ore"] = "iron-plate", ["copper-ore"] = "copper-plate"}
local function install_mine(name, ore)
  local product = plates[name]
  local destination = product and "stone-furnace" or "wooden-chest"
  if not ready("burner-mining-drill", 1) or not ready(destination, 1) then return nil end
  for _, site in ipairs(sites(ore)) do
    local drill = spec("burner-mining-drill", site.x, site.y)
    local offset = product and 0 or 0.5
    local box = spec(destination, site.x - offset, site.y - 2 + offset)
    if surface.can_place_entity(drill) and surface.can_place_entity(box) then
      place(drill)
      local entity = place(box)
      local inventory = product and entity.get_output_inventory() or entity.get_inventory(defines.inventory.chest)
      return {inventory = inventory, item = product or name}
    end
  end
  error("No mining position for " .. name)
end

local limits = {coal = 320, stone = 800, ["iron-plate"] = 360, ["copper-plate"] = 240}
local function supply()
  for _, mine in ipairs(mines) do
    local name = mine.item
    local room = limits[name] - count(name)
    if room > 0 then
      local n = mine.inventory.remove{name = name, count = room}
      if n > 0 then
        collected[name] = collected[name] + n
        assert(character.insert{name = name, count = n} == n)
      end
    end
  end
  for _, entity in ipairs(burners) do
    local inventory = entity.get_fuel_inventory()
    if inventory.get_item_count("coal") < 2 and count("coal") > 0 then
      local n = math.min(count("coal"), 5)
      spend("coal", n)
      assert(inventory.insert{name = "coal", count = n} == n)
      fuel = fuel + n
    end
  end
end

local function power()
  if lab then return true end
  if not ready("offshore-pump", 1) or not ready("pipe", 4) or not ready("boiler", 1)
    or not ready("steam-engine", 1) or not ready("small-electric-pole", 1) or not ready("lab", 1) then
    return false
  end
  place(spec("offshore-pump", 42.5, 21.5))
  for y = 22, 25 do place(spec("pipe", 42.5, y + 0.5)) end
  place(spec("boiler", 44.5, 26, defines.direction.south))
  place(spec("steam-engine", 44.5, 29.5))
  place(spec("small-electric-pole", 46.5, 29.5))
  lab = place(spec("lab", 48.5, 29.5))
  -- In 2.1.24 a character without a connected player does not record the
  -- hand-crafted lab. Credit the one just built so the vanilla trigger fires.
  local stats = force.get_item_production_statistics(surface)
  if stats.get_input_count("lab") == 0 then stats.on_flow("lab", 1) end
  return true
end

local function feed_lab(name)
  local qty = count(name)
  if qty == 0 then return 0 end
  local n = lab.get_inventory(defines.inventory.lab_input).insert{name = name, count = qty}
  if n > 0 then spend(name, n) end
  return n
end

local function research()
  if not lab then return end
  red = red + feed_lab("automation-science-pack")
  green = green + feed_lab("logistic-science-pack")
  if force.current_research or research_tick then return end
  if force.technologies["logistic-science-pack"].researched then
    assert(force.add_research("landfill"))
  elseif force.technologies["automation-science-pack"].researched then
    assert(force.add_research("logistic-science-pack"))
  end
end

local function cross()
  local x, south, north = route[1], route[2], route[3]
  local water, ix, iy = route[4], route[5], route[6]
  for y = north - 32, south + 32, 32 do surface.request_to_generate_chunks({x, y}, 1) end
  surface.request_to_generate_chunks({ix, iy}, 3)
  surface.force_generate_chunk_requests()
  local fill = {}
  for y = north, south do
    if surface.get_tile(x, y).collides_with("water_tile") then
      fill[#fill + 1] = {name = "landfill", position = {x, y}}
    end
  end
  assert(#fill == water, "Shoreline changed, remeasure the route")
  spend("landfill", #fill)
  surface.set_tiles(fill, true)
  for y = north, south do
    local segment = place(spec("transport-belt", x + 0.5, y + 0.5, defines.direction.south))
    if y == north then belt = segment end
  end
  place(spec("burner-inserter", x + 0.5, south + 1.5, defines.direction.north))
  receiver = place(spec("wooden-chest", x + 0.5, south + 2.5))
  local ore = surface.find_entities_filtered{name = "iron-ore", position = {ix, iy}, radius = 80}
  outpost = assert(install_mine("iron-ore", ore))
  bridge_tick = game.tick
end

local order = {
  "iron-ore", "coal", "iron-ore", "copper-ore", "coal", "stone", "iron-ore", "stone",
  "coal", "iron-ore", "stone", "copper-ore", "coal", "stone", "iron-ore", "stone",
}
for i = 1, 19 do
  if i <= 4 then order[#order + 1] = "coal" end
  order[#order + 1] = "stone"
end

local function build()
  if character.crafting_queue_size > 0 then return end
  if #mines >= 12 then
    if not power() then return end
    if red < 75 then ready("automation-science-pack", math.min(15, 75 - red)) return end
  end
  if #mines < #order then
    local name = order[#mines + 1]
    mines[#mines + 1] = install_mine(name, sources[name])
    return
  end
  if red < 125 then ready("automation-science-pack", math.min(15, 125 - red)) return end
  if green < 50 then ready("logistic-science-pack", math.min(10, 50 - green)) return end
  if ready("burner-mining-drill", 1) and ready("stone-furnace", 1) and ready("wooden-chest", 1)
    and ready("burner-inserter", 1) and ready("transport-belt", route[2] - route[3] + 1)
    and research_tick and ready("landfill", route[4]) then
    cross()
  end
end

-- Haul from the mainland furnace to the northern belt. The entire crossing,
-- including unloading into the island chest, runs on real entities.
local function ship()
  local stack = {name = "iron-plate", count = 1}
  if outpost.inventory.get_item_count("iron-plate") > 0 and belt.get_transport_line(1).insert_at_back(stack) then
    assert(outpost.inventory.remove(stack) == 1)
    loaded = loaded + 1
  end
  local n = receiver.get_inventory(defines.inventory.chest).get_item_count("iron-plate")
  if n > 0 and not first_tick then first_tick = game.tick end
  if n >= 20 then
    finished = true
    log("FE_CROSSING " .. helpers.table_to_json{
      scale = scale, landfill = route[4], belts = route[2] - route[3] + 1, loaded = loaded, received = n,
      research_tick = research_tick, bridge_tick = bridge_tick, first_tick = first_tick, finish_tick = game.tick,
      fuel_supplied = fuel, red = red, green = green, hand_mined = hand_mined, collected = collected,
    })
  end
end

local function setup()
  surface = game.surfaces.nauvis
  force = game.forces.player
  scale = tonumber(surface.map_gen_settings.property_expression_names.fe_scale)
  route = assert(routes[scale], "No recorded route at this scale")
  force.set_cease_fire("enemy", true)
  game.forces.enemy.set_cease_fire("player", true)
  surface.request_to_generate_chunks({0, 0}, 6)
  surface.force_generate_chunk_requests()
  character = assert(surface.create_entity{name = "character", force = force, position = {0, 0}})
  for name, qty in pairs(remote.call("freeplay", "get_created_items")) do
    assert(character.insert{name = name, count = qty} == qty)
  end
  for _, name in ipairs({"iron-ore", "copper-ore", "coal", "stone"}) do
    sources[name] = surface.find_entities_filtered{position = {0, 0}, radius = 150, name = name}
    assert(#sources[name] > 0, "Missing " .. name)
  end
end

script.on_event(defines.events.on_research_finished, function(event)
  if event.research.name == "landfill" then research_tick = game.tick end
end)

script.on_event(defines.events.on_tick, function(event)
  if finished or event.tick % 60 ~= 10 then return end
  if event.tick == 10 then setup() end
  gather()
  supply()
  research()
  if bridge_tick then ship() else build() end
  if event.tick % 60000 == 10 then
    log("FE_PROGRESS " .. helpers.table_to_json{
      tick = event.tick, mines = #mines, landfill = count("landfill"), red = red, green = green, loaded = loaded,
    })
  end
end)
