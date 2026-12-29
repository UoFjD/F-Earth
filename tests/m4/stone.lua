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
print("Stone richness and distance checks passed")
