-- Stone richness may change only on an active Earth map with native stone.
package.loaded["prototypes.generated.ores"] = true
local register = assert(loadfile("atlas/resources.lua"))()
local patch, amount = "default-stone-patches", "entity:stone:richness"
local function evaluate(props, raw)
  data = {raw={resource={stone={autoplace=raw}}, ["noise-expression"]={[patch]={}}}}
  function data:extend() end
  table.deepcopy = function() return {} end
  local definitions = {}
  register(props, function(key, expression) definitions[key]=expression end)
  return definitions
end
local original = {richness_expression="size * richness + extra", probability_expression="P"}
local props = {}
local values = evaluate(props, original)
assert(props[amount] and values[props[amount]], "missing stone richness override")
assert(original.probability_expression=="P" and original.richness_expression=="size * richness + extra")
assert(values[props[amount]]=="(size * richness + extra) * if(fe_atlas_active, 2, 1)")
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
print("Stone richness checks passed")
