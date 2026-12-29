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
-- Starter oil and compact start footprint: evaluate the generated noise
-- expressions on representative tiles and controls instead of matching text.
local oil_patch = "default-crude-oil-patches"
local oil_richness = "entity:crude-oil:richness"
local oil_probability = "entity:crude-oil:probability"

local function eval_noise(expression, env)
  local text = expression:gsub("if%(", "choose(")
  text = text:gsub("([%w_%.]+%b())(%s*[<>=~]+%s*[%w_%.+%-]+)",
                   "choose(%1%2,1,0)")
  text = text:gsub("([%w_%.]+)(%s*[<>=~]+%s*[%w_%.+%-]+)",
                   "choose(%1%2,1,0)")
  local fn = assert(loadstring("return " .. text))
  setfenv(fn, env)
  return fn()
end

local function noise_env()
  local env = {
    floor = math.floor, abs = math.abs, max = math.max, min = math.min,
    choose = function(cond, a, b)
      if cond and cond ~= 0 and cond ~= false then return a end
      return b
    end,
    vars = {
      ["control:crude-oil:frequency"] = 1,
      ["control:crude-oil:size"] = 1,
      ["control:crude-oil:richness"] = 1,
    },
    fe_atlas_active = 1, fe_mining_yield = 1, fe_quarry_yield = 2,
    P = 0.25, R = 2, base = 1, fe_original_stone = 1, freq = 1, sz = 1,
  }
  env.var = function(key) return env.vars[key] end
  return env
end

local oil_dummy = {probability_expression = "P", richness_expression = "R"}
local function eval_oil(props, raw, options)
  options = options or {}
  local source = options.source
  if source == nil then
    source = {[oil_patch] = {expression = "PATCH"}, ["default-stone-patches"] = {}}
  end
  local resources = {}
  if not options.no_oil then
    resources["crude-oil"] = {autoplace = raw or oil_dummy}
  end
  data = {raw = {resource = resources, ["noise-expression"] = source}}
  function data:extend() end
  table.deepcopy = function() return {} end
  local definitions = {}
  register(props, function(key, expression, scope)
    definitions[key] = {expression = expression, locals = scope}
  end)
  return definitions
end

local function oil_expression(definitions, property)
  assert(definitions[property], "missing " .. property)
  return definitions[property].expression
end

local props = {}
local defs = eval_oil(props)
assert(props[oil_probability] == "fe_oil_probability", "missing oil probability override")
assert(props[oil_richness] == "fe_oil_richness", "missing oil richness override")

-- Active, enabled footprint: one well tile and a 3x3 pad around it.
local env = noise_env()
local start = eval_noise(oil_expression(defs, "fe_oil_start"), env)
env.fe_oil_start = start
assert(start == 1, "oil not enabled at default controls")
local function tile_env(x, y)
  local state = noise_env()
  state.fe_oil_start, state.x, state.y = start, x, y
  return state
end
assert(eval_noise(oil_expression(defs, "fe_well_tile"), tile_env(10.5, 0.5)) == 1,
       "starter well tile moved")
assert(eval_noise(oil_expression(defs, "fe_well_tile"), tile_env(10.5, 1.5)) == 0,
       "starter well outside (10,0)")
for _, point in ipairs({{10.5, 0.5}, {9.5, 1.5}, {11.5, -0.5}}) do
  assert(eval_noise(oil_expression(defs, "fe_pump_pad"), tile_env(point[1], point[2])) == 1,
         "missing pump pad tile")
end
assert(eval_noise(oil_expression(defs, "fe_pump_pad"), tile_env(12.5, 0.5)) == 0,
       "pump pad too large")

-- Probability bypasses only the well tile; richness scales the 450000 well.
local function check_oil_values(well, richness, expected_amount)
  local state = noise_env()
  state.fe_well_tile = well
  state.vars["control:crude-oil:richness"] = richness
  local expected_probability = well == 1 and 1 or 0.25
  assert(eval_noise(oil_expression(defs, "fe_oil_probability"), state) == expected_probability,
         "oil probability modified away from starter tile")
  assert(eval_noise(oil_expression(defs, props[oil_richness]), state) == expected_amount,
         "unexpected oil richness result")
end
check_oil_values(1, 1, 450000)
check_oil_values(1, 2, 900000)
check_oil_values(0, 2, 2)

-- Disabled controls suppress the starter well and its pad.
for _, control in ipairs({"frequency", "size", "richness"}) do
  local disabled = noise_env()
  disabled.vars["control:crude-oil:" .. control] = 0
  assert(eval_noise(oil_expression(defs, "fe_oil_start"), disabled) == 0,
         "starter oil ignored disabled " .. control)
end

-- Competing starter solids are zeroed only on the enabled pump pad.
local stone = oil_expression(defs, props["default-stone-patches"])
local solid_env = noise_env()
solid_env.fe_pump_pad = 1
assert(eval_noise(stone, solid_env) == 0, "solid ore remains on pump pad")
solid_env.fe_pump_pad = 0
assert(eval_noise(stone, solid_env) == 1, "solid ore removed outside pump pad")
local inactive = noise_env()
inactive.fe_atlas_active = 0
inactive.fe_pump_pad = 1
assert(eval_noise(stone, inactive) == 1, "inactive solid ore field changed")

-- Custom or malformed oil inputs stay untouched and do not disable stone.
for _, case in ipairs({
    {props = {[oil_patch] = "custom_patch"}},
    {props = {[oil_probability] = "custom_probability"}},
    {props = {[oil_richness] = "custom_richness"}},
    {raw = {probability_expression = "", richness_expression = "R"}},
    {raw = {probability_expression = {}, richness_expression = "R"}},
    {raw = {probability_expression = "P", richness_expression = ""}},
    {raw = {probability_expression = "P", richness_expression = {}}},
    {no_oil = true},
    {source = {["default-stone-patches"] = {}}},
  }) do
  local custom = {}
  for key, value in pairs(case.props or {}) do custom[key] = value end
  local definitions = eval_oil(custom, case.raw, case)
  for key, value in pairs(case.props or {}) do
    assert(custom[key] == value, "overrode another mod's oil setting " .. key)
  end
  assert(not definitions.fe_oil_start and not definitions.fe_well_tile
         and not definitions.fe_pump_pad and not definitions.fe_oil_probability,
         "oil starter override leaked for custom or malformed oil")
  if not case.source then
    assert(definitions.fe_ore_stone_patches, "stone field disappeared")
  end
end
print("Stone, distance and starter oil checks passed")
