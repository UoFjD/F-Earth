-- Stone richness may change only on an active Earth map with native stone.
package.loaded["prototypes.generated.ores"] = true
local register = assert(loadfile("atlas/resources.lua"))()
local patch, amount = "default-stone-patches", "entity:stone:richness"
local function evaluate(props, raw, oil)
  data = {raw={resource={stone={autoplace=raw}}, ["noise-expression"]={[patch]={}}}}
  if oil then
    data.raw.resource["crude-oil"] = {autoplace = oil}
    data.raw["noise-expression"]["default-crude-oil-patches"] = {}
  end
  function data:extend() end
  table.deepcopy = function() return {} end
  local definitions, locals = {}, {}
  register(props, function(key, expression, scope)
    definitions[key], locals[key] = expression, scope
  end)
  return definitions, locals
end
local original = {richness_expression="size * richness + extra", probability_expression="P"}
local props = {}
local values, locals = evaluate(props, original)
assert(props[amount] and values[props[amount]], "missing stone richness override")
assert(original.probability_expression=="P" and original.richness_expression=="size * richness + extra")
assert(values[props[amount]]=="(size * richness + extra) * if(fe_atlas_active, fe_quarry_yield, 1)")
for _,custom in ipairs({{[patch]="other_patches"}, {[amount]="other_amount"},
                         {["entity:stone:probability"]="other_probability"}}) do
  local before = custom[amount]
  evaluate(custom, original)
  assert(custom[amount]==before, "overrode another mod's stone settings")
end
for _,other in ipairs({{}, {richness_expression={}}, {richness_expression=0}}) do
  local p = {}
  evaluate(p, other)
  assert(not p[amount])
end

-- Evaluate the actual installed expressions against the native post-multiplier.
local function yield_at(distance, key)
  local env = {distance=distance, max=math.max,
               choose=function(cond, a, b) if cond then return a else return b end end}
  local function run(expr)
    local f = assert(loadstring("return " .. expr:gsub("if%(", "choose(")))
    setfenv(f, env)
    return f()
  end
  env.extra = run(locals.fe_distance_adjustment.extra)
  env.fe_distance_adjustment = run(values.fe_distance_adjustment)
  return run(values[key or "fe_mining_yield"]) * math.max(1, (distance + 1000) / 2600)
end
assert(yield_at(0, "fe_quarry_yield")==2 and yield_at(1500, "fe_quarry_yield")==2.5)
assert(yield_at(0)==1 and yield_at(184)==1, "starter yield changed")
assert(yield_at(185)==2/3 and yield_at(1600)==2/3)
local previous = yield_at(1600)
for _,distance in ipairs({1601, 2000, 3000, 10000, 50000, 1000000}) do
  local current = yield_at(distance)
  assert(current > previous and current < 1, "unbounded or decreasing yield")
  previous = current
end

-- The real placement and pump tests run in starter_oil.lua. Check here that
-- an unavailable or overridden crude-oil field never cuts a hole in stone.
local oil_patch = "default-crude-oil-patches"
local oil_amount = "entity:crude-oil:richness"
local oil_chance = "entity:crude-oil:probability"
local function check_well(bound, raw, expected)
  local before = {patch=bound[oil_patch], amount=bound[oil_amount], chance=bound[oil_chance]}
  local fields = evaluate(bound, original, raw)
  if expected then
    assert(fields[bound[oil_chance]] and fields[bound[oil_amount]]
           and fields.fe_pump_pad and fields.fe_well_clearing)
    for _, name in ipairs({"fe_well_tile", "fe_pump_pad", "fe_well_clearing"}) do
      assert(fields[name]:find("fe_well_x", 1, true)
             and fields[name]:find("fe_well_y", 1, true),
             name .. " must share the map-constant fe_well_x/y")
    end
  else
    assert(not fields.fe_oil_start and not fields.fe_pump_pad
           and not fields.fe_well_clearing)
    assert(bound[oil_chance] == before.chance)
    if before.amount then assert(bound[oil_amount] == before.amount) end
    if before.patch then assert(bound[oil_patch] == before.patch) end
  end
  assert((fields[bound[patch]]:find("fe_pump_pad", 1, true) ~= nil) == expected)
end
check_well({}, original, true)
check_well({}, nil, false)
for _, key in ipairs({oil_patch, oil_amount, oil_chance}) do
  check_well({[key]="another-mod"}, original, false)
end
for _, bad in ipairs({"", {}, 0}) do
  check_well({}, {probability_expression=bad, richness_expression="R"}, false)
  check_well({}, {probability_expression="P", richness_expression=bad}, false)
end

-- Trees and rocks share the same 5x5 clearing predicate.
data = {raw = {
  resource = {["crude-oil"] = {autoplace = original}},
  ["noise-expression"] = {["default-crude-oil-patches"] = {}},
  tree = {tree = {autoplace = {probability_expression = "TREE"}}},
  ["simple-entity"] = {rock = {autoplace = {probability_expression = "ROCK"}}},
}}
function data:extend() end
local definitions = {}
register({}, function(key, expression) definitions[key] = expression end)
assert(definitions.fe_well_clearing:find("fe_well_x", 1, true)
       and definitions.fe_well_clearing:find("fe_well_y", 1, true))
assert(data.raw.tree.tree.autoplace.probability_expression
       == "if(fe_well_clearing, 0, TREE)")
assert(data.raw["simple-entity"].rock.autoplace.probability_expression
       == "if(fe_well_clearing, 0, ROCK)")
print("Resource overrides, clearing and distance checks passed")
