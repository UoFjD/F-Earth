-- Stone richness may change only on an active Earth map with native stone.
package.loaded["prototypes.generated.ores"] = true
local register = assert(loadfile("atlas/resources.lua"))()
local patch, amount = "default-stone-patches", "entity:stone:richness"
local function evaluate(props, raw)
  data = {raw={resource={stone={autoplace=raw}}, ["noise-expression"]={[patch]={}}}}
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
-- Starter oil is a single deterministic active-map tile. Its probability
-- bypasses only the native crude-oil penalty, while native controls and
-- custom entity property overrides stay authoritative.
local oil_patch = "default-crude-oil-patches"
local oil_richness = "entity:crude-oil:richness"
local oil_probability = "entity:crude-oil:probability"
local oil_original = {
  probability_expression = "((var('control:crude-oil:size') > 0) * (clamp(var('default-crude-oil-patches'), 0, 1) * random_penalty{x = x, y = y, source = 1, amplitude = 1 /0.020833333333333}))",
  richness_expression = "((var('control:crude-oil:size') > 0) * (1*var('control:crude-oil:richness') * (var('default-crude-oil-patches') / 0.020833333333333 + 220000) * max((1000 + distance) / 2600, 1)))",
}
local function evaluate_oil(props, raw)
  raw = raw or oil_original
  data = {raw = {
    resource = {["crude-oil"] = {autoplace = raw}},
    ["noise-expression"] = {[oil_patch] = {expression = "PATCH"}},
  }}
  function data:extend() end
  table.deepcopy = function() return {} end
  local definitions, locals = {}, {}
  register(props, function(key, expression, scope)
    definitions[key], locals[key] = expression, scope
  end)
  return definitions, locals
end
local props = {}
local values, locals = evaluate_oil(props)
assert(props[oil_patch] == "fe_ore_oil_patches", "missing oil field override")
assert(props[oil_richness] == "fe_oil_richness", "missing oil richness override")
assert(props[oil_probability] == "fe_oil_probability", "missing oil probability bypass")
local field = values[props[oil_patch]]
assert(field:find("floor(x) == 0", 1, true) and field:find("floor(y) == -10", 1, true),
  "starter oil tile changed")
assert(field:find("450000", 1, true) and field:find("220000", 1, true),
  "starter oil richness constant")
assert(field:find("if(fe_atlas_active,", 1, true)
       and field:find("fe_original_oil", 1, true), "starter oil inactive fallback")
assert(field:find("(freq > 0) * (sz > 0)", 1, true), "starter oil controls")
local probability = values[props[oil_probability]]
assert(probability:find("if(fe_atlas_active,", 1, true), "probability inactive fallback")
assert(probability:find("(freq > 0) * (sz > 0) * (rich > 0)", 1, true),
  "probability respects disabled controls")
assert(probability:find("random_penalty", 1, true), "native oil penalty lost")
assert(probability:find(oil_original.probability_expression, 1, true),
  "native oil probability lost")
assert(locals[props[oil_probability]].freq == "var('control:crude-oil:frequency')"
       and locals[props[oil_probability]].sz == "var('control:crude-oil:size')"
       and locals[props[oil_probability]].rich == "var('control:crude-oil:richness')",
  "oil control locals changed")
assert(values[props[oil_richness]]:find("fe_mining_yield", 1, true),
  "oil yield modifier missing")
for _, custom in ipairs({
    {key = oil_patch, expected = "other_oil_patches"},
    {key = oil_richness, expected = "other_oil_richness"},
    {key = oil_probability, expected = "other_oil_probability"},
  }) do
  local key, expected = custom.key, custom.expected
  local props = {[key] = expected}
  local definitions = evaluate_oil(props)
  assert(props[key] == expected, "overrode another mod's oil setting " .. key)
  assert(not definitions.fe_oil_probability and not definitions.fe_oil_richness)
  if key == oil_patch then
    assert(not props[oil_richness] and not props[oil_probability]
           and not definitions.fe_ore_oil_patches)
  else
    assert(props[oil_richness] == (key == oil_richness and expected or nil)
           and props[oil_probability] == (key == oil_probability and expected or nil))
    assert(not definitions.fe_ore_oil_patches:find("floor(y) == -10", 1, true),
      "starter tile added despite custom oil property")
  end
end
print("Stone, distance and starter oil richness checks passed")
