-- Offline tests for atlas/start_menu.lua
local register = assert(loadfile("atlas/start_menu.lua"))()
assert(type(register) == "function", "module must return a function")

local passed = 0
local function ok(condition, message)
  if not condition then error(message or "assertion failed", 2) end
  passed = passed + 1
end

local function make_data()
  local data = {raw = {
    ["noise-expression"] = {},
    ["map-gen-presets"] = {default = {
      default = {order = "a", basic_settings = {
        property_expression_names = {elevation = "elevation_nauvis"}}},
      ["rich-resources"] = {order = "b", basic_settings = {
        property_expression_names = {elevation = "elevation_rich"}}},
    }},
  }}
  function data:extend(prototypes)
    for _, prototype in ipairs(prototypes) do
      local bucket = self.raw[prototype.type]
      ok(bucket[prototype.name] == nil,
         "duplicate prototype " .. tostring(prototype.name))
      bucket[prototype.name] = prototype
    end
  end
  return data
end

local function catalog()
  return {
    default_scale = 128,
    regions = {
      {id = "alpha", sites = {
        {id = "a1", lon = 10, lat = 20},
        {id = "a2", lon = 11, lat = 21},
      }},
      {id = "beta", sites = {
        {id = "b1", lon = 30, lat = 40},
      }},
      {id = "gamma", sites = {
        {id = "c1", lon = 50, lat = 60},
        {id = "c2", lon = 51, lat = 61},
        {id = "c3", lon = 52, lat = 62},
      }},
    },
    scales = {256, 32, 128, 45, 181, 64, 91},
    well = {
      tiles = {
        {12, -4}, {8, -10}, {0, -14}, {-6, -13},
        {-10, 9}, {-4, 13}, {5, 12}, {11, 6},
      },
      sites = {
        {5, 2, 0, 0, 0, 0, 0},
        {128, 0, 0, 0, 0, 0, 0},
        {0, 0, 0, 0, 0, 0, 0},
        {1, 1, 1, 1, 1, 1, 1},
        {3, 3, 3, 3, 3, 3, 3},
        {0, 0, 0, 0, 0, 0, 0},
      },
      land = {
        {240, 240, 240, 240, 240, 240, 240},
        {0, 0, 0, 0, 0, 0, 0},
      },
    },
  }
end

local function eval_expression(prototypes, values, expression)
  local defaults = {
    fe_seed_fraction = 0, fe_land_lon = 0, fe_land_lat = 0,
    fe_land_slot = 1, fe_well_seed = 0,
  }
  local eval_text
  local function evaluate(name)
    if values[name] ~= nil then return values[name] end
    if defaults[name] ~= nil then return defaults[name] end
    local prototype = prototypes[name]
    assert(prototype, "missing expression " .. tostring(name))
    return eval_text(prototype.expression)
  end
  function eval_text(text)
    local code = text:gsub("if%(", "__if(")
    local chunk = assert(loadstring("return " .. code))
    local environment = {}
    setmetatable(environment, {__index = function(_, name)
      if name == "__if" then
        return function(condition, yes, no)
          if condition == false or condition == 0 then return no end
          return yes
        end
      elseif name == "floor" then return math.floor
      elseif name == "abs" then return math.abs
      end
      return evaluate(name)
    end})
    setfenv(chunk, environment)
    return chunk()
  end
  return eval_text(expression)
end

local function max_if_depth(expression)
  local stack, depth, maximum, index = {}, 0, 0, 1
  while index <= #expression do
    if expression:sub(index, index + 2) == "if(" then
      stack[#stack + 1] = true
      depth = depth + 1
      if depth > maximum then maximum = depth end
      index = index + 3
    elseif expression:sub(index, index) == "(" then
      stack[#stack + 1] = false
      index = index + 1
    elseif expression:sub(index, index) == ")" then
      if table.remove(stack) then depth = depth - 1 end
      index = index + 1
    else
      index = index + 1
    end
  end
  return maximum
end

local data = make_data()
local presets = data.raw["map-gen-presets"].default
local default_before = presets["default"]
local rich_before = presets["rich-resources"]
local rich_snapshot = rich_before.basic_settings.property_expression_names.elevation
register(data, catalog())

local noise = data.raw["noise-expression"]
local options, fallbacks, derived = {}, {}, {}
for name, prototype in pairs(noise) do
  ok(prototype.type == "noise-expression", name .. " type")
  if prototype.intended_property ~= nil then
    options[name] = prototype
  elseif name == "fe_requested_scale" or name == "fe_start_index"
      or name == "fe_lon0" or name == "fe_lat0"
      or name == "fe_well_mask" or name == "fe_well_slot"
      or name == "fe_well_x" or name == "fe_well_y" then
    derived[name] = prototype
  else
    fallbacks[name] = prototype
  end
end
local expected_fallbacks = {
  fe_01_layout = "-1", fe_pacific = "0", fe_atlantic = "1",
  fe_02_scale = "128", fe_03_region = "1",
  fe_04_alpha = "1", fe_05_beta = "3", fe_06_gamma = "4",
}
for name, expression in pairs(expected_fallbacks) do
  ok(fallbacks[name] ~= nil, "missing fallback " .. name)
  ok(fallbacks[name].expression == expression,
     "fallback " .. name .. " expected " .. expression
     .. " got " .. tostring(fallbacks[name].expression))
  ok(fallbacks[name].intended_property == nil, name .. " not an option")
end
local fallback_count = 0
for _ in pairs(fallbacks) do fallback_count = fallback_count + 1 end
ok(fallback_count == 8, "unexpected fallback count")

local expected_options = {
  fe_scale_32 = {"fe_02_scale", "32"},
  fe_scale_45 = {"fe_02_scale", "45"},
  fe_scale_64 = {"fe_02_scale", "64"},
  fe_scale_91 = {"fe_02_scale", "91"},
  fe_scale_128 = {"fe_02_scale", "128"},
  fe_scale_181 = {"fe_02_scale", "181"},
  fe_scale_256 = {"fe_02_scale", "256"},
  fe_region_alpha = {"fe_03_region", "1"},
  fe_region_beta = {"fe_03_region", "2"},
  fe_region_gamma = {"fe_03_region", "3"},
  fe_global_random = {"fe_03_region", "0"},
  fe_global_land = {"fe_03_region", "-1"},
  fe_start_a1 = {"fe_04_alpha", "1"},
  fe_start_a2 = {"fe_04_alpha", "2"},
  fe_random_alpha = {"fe_04_alpha", "0"},
  fe_start_b1 = {"fe_05_beta", "3"},
  fe_random_beta = {"fe_05_beta", "0"},
  fe_start_c1 = {"fe_06_gamma", "4"},
  fe_start_c2 = {"fe_06_gamma", "5"},
  fe_start_c3 = {"fe_06_gamma", "6"},
  fe_random_gamma = {"fe_06_gamma", "0"},
}
local option_count = 0
for _ in pairs(options) do option_count = option_count + 1 end
ok(option_count == 21, "unexpected option count")
ok(options.fe_scale_450 == nil, "450 must not be inserted implicitly")
for name, expected in pairs(expected_options) do
  local prototype = options[name]
  ok(prototype ~= nil, "missing option " .. name)
  ok(prototype.intended_property == expected[1],
     name .. " intended property")
  ok(prototype.expression == expected[2],
     name .. " expression " .. tostring(prototype.expression))
  ok(type(prototype.order) == "string" and prototype.order ~= "",
     name .. " explicit order")
  ok(tonumber(prototype.expression) ~= nil, name .. " numeric string")
end
for name in pairs(options) do
  ok(expected_options[name] ~= nil, "unexpected option " .. name)
end

local order_groups = {
  {"fe_scale_32", "fe_scale_45", "fe_scale_64", "fe_scale_91",
   "fe_scale_128", "fe_scale_181", "fe_scale_256"},
  {"fe_region_alpha", "fe_region_beta", "fe_region_gamma",
   "fe_global_random", "fe_global_land"},
  {"fe_start_a1", "fe_start_a2", "fe_random_alpha"},
  {"fe_start_b1", "fe_random_beta"},
  {"fe_start_c1", "fe_start_c2", "fe_start_c3", "fe_random_gamma"},
}
for _, group in ipairs(order_groups) do
  for index = 2, #group do
    ok(options[group[index - 1]].order < options[group[index]].order,
       "GUI order " .. group[index - 1] .. " < " .. group[index])
  end
end

ok(noise["fe_requested_scale"].expression == "fe_02_scale",
   "requested scale expression")
for _, name in ipairs({"fe_start_index", "fe_lon0", "fe_lat0",
    "fe_well_mask", "fe_well_slot", "fe_well_x", "fe_well_y"}) do
  ok(derived[name] ~= nil, "missing derived " .. name)
  ok(derived[name].intended_property == nil, name .. " not an option")
  ok(derived[name].order == nil, name .. " has no GUI order")
end
local site_count = 6
local maximum_depth = math.floor(math.log(site_count) / math.log(2)) + 2
ok(max_if_depth(noise.fe_lon0.expression) <= maximum_depth,
   "balanced lon lookup")
ok(max_if_depth(noise.fe_lat0.expression) <= maximum_depth,
   "balanced lat lookup")

for name, prototype in pairs(noise) do
  if prototype.intended_property == nil then
    ok(prototype.expression:find("math%.random") == nil,
       name .. " no Lua RNG")
    ok(prototype.expression:find("%f[%w_]x%f[^%w_]") == nil,
       name .. " no x coordinate")
    ok(prototype.expression:find("%f[%w_]y%f[^%w_]") == nil,
       name .. " no y coordinate")
  end
end

local function value(name, values)
  return eval_expression(noise, values or {}, noise[name].expression)
end

ok(value("fe_requested_scale", {fe_02_scale = 64}) == 64,
   "requested scale follows option")
ok(value("fe_requested_scale") == 128, "default requested scale")
ok(value("fe_start_index") == 1, "default first site")
ok(value("fe_lon0") == 10 and value("fe_lat0") == 20, "default coordinates")

ok(value("fe_start_index", {fe_03_region = 0, fe_seed_fraction = 0}) == 1,
   "global random first")
ok(value("fe_start_index", {fe_03_region = 0, fe_seed_fraction = 0.5}) == 4,
   "global random middle")
ok(value("fe_start_index", {fe_03_region = 0, fe_seed_fraction = 0.999}) == 6,
   "global random last")
local global_values = {fe_03_region = 0, fe_seed_fraction = 0.5,
  fe_05_beta = 6, fe_06_gamma = 4}
ok(value("fe_lon0", global_values) == 50
   and value("fe_lat0", global_values) == 60, "global random coords")

local land_values = {fe_03_region = -1, fe_seed_fraction = 0.5,
  fe_land_lon = -12.5, fe_land_lat = 34.25}
ok(value("fe_start_index", land_values) == 0, "global land index")
ok(value("fe_lon0", land_values) == -12.5
   and value("fe_lat0", land_values) == 34.25, "global land coords")

ok(value("fe_start_index", {fe_03_region = 2, fe_05_beta = 3}) == 3,
   "regional site selection")
ok(value("fe_start_index", {fe_03_region = 2, fe_05_beta = 0}) == 3,
   "regional random single site")
ok(value("fe_start_index", {fe_03_region = 3, fe_06_gamma = 0,
  fe_seed_fraction = 0}) == 4, "regional random first")
ok(value("fe_start_index", {fe_03_region = 3, fe_06_gamma = 0,
  fe_seed_fraction = 0.34}) == 5, "regional random middle")
ok(value("fe_start_index", {fe_03_region = 3, fe_06_gamma = 0,
  fe_seed_fraction = 0.999}) == 6, "regional random last")
ok(value("fe_start_index", {fe_03_region = 1, fe_04_alpha = 0,
  fe_seed_fraction = 0.5}) == 2, "regional random two sites")
ok(value("fe_lon0", {fe_03_region = 3, fe_06_gamma = 5}) == 51
   and value("fe_lat0", {fe_03_region = 3, fe_06_gamma = 5}) == 61,
   "regional site coordinates")
ok(value("fe_start_index", {fe_03_region = 1, fe_04_alpha = 1,
  fe_05_beta = 6, fe_06_gamma = 6}) == 1, "inactive regions ignored")
ok(value("fe_lon0", {fe_03_region = 1, fe_04_alpha = 1,
  fe_05_beta = 6, fe_06_gamma = 6}) == 10, "inactive region coords ignored")

ok(option_count + fallback_count + 8 == 37, "contract prototype count")

local function well_at(values)
  return value("fe_well_x", values), value("fe_well_y", values)
end
local first = {fe_03_region = 1, fe_04_alpha = 1, fe_02_scale = 32,
               fe_well_seed = 0}
local x0, y0 = well_at(first)
ok(x0 == 12 and y0 == -4, "well seed selects first allowed pad")
local repeated_x, repeated_y = well_at(first)
ok(repeated_x == x0 and repeated_y == y0, "well seed is repeatable")
-- Mask 5 admits slots 0 and 2. Choosing the next set bit after a random
-- starting index would give the first six times out of eight.
local hits = 0
for i = 0, 7 do
  local x,y = well_at{fe_03_region=1, fe_04_alpha=1, fe_02_scale=32, fe_well_seed=(i + 0.5) / 8}
  if x == 12 and y == -4 then hits = hits + 1
  else ok(x == 0 and y == -14, "never choose a masked site") end
end
ok(hits == 4, "both eligible pads get half the seed range")
local single = {fe_03_region = 3, fe_06_gamma = 4, fe_02_scale = 32,
                fe_well_seed = 0.7}
x0, y0 = well_at(single)
ok(x0 == 12 and y0 == -4, "single allowed pad ignores seed")
local empty = {fe_03_region = 2, fe_05_beta = 3, fe_02_scale = 32,
               fe_well_seed = 0.3}
x0, y0 = well_at(empty)
ok(x0 == 10 and y0 == 0, "empty candidate mask falls back to (10,0)")
local overridden = {fe_03_region = 1, fe_04_alpha = 1, fe_02_scale = 32,
                    fe_well_seed = 0, fe_lon0 = -135, fe_lat0 = -25}
x0, y0 = well_at(overridden)
ok(x0 == 10 and y0 == 0, "overridden coordinates fall back to (10,0)")
local land_case = {fe_03_region = -1, fe_land_lon = -12, fe_land_lat = 34,
                   fe_land_slot = 1, fe_02_scale = 32, fe_well_seed = 0}
x0, y0 = well_at(land_case)
ok(x0 == -10 and y0 == 9, "global land uses its safe window pool")
local land_second = {fe_03_region = -1, fe_land_lon = -12, fe_land_lat = 34,
                     fe_land_slot = 1, fe_02_scale = 32, fe_well_seed = 0.7}
local x1, y1 = well_at(land_second)
ok(x1 == 5 and y1 == 12, "global land varies with seed")
local land_empty = {fe_03_region = -1, fe_land_lon = -12, fe_land_lat = 34,
                    fe_land_slot = 2, fe_02_scale = 32, fe_well_seed = 0}
x0, y0 = well_at(land_empty)
ok(x0 == 10 and y0 == 0, "empty land pool falls back to (10,0)")

-- Independent map-seed fraction: both halves matter and repeat exactly.
local random_data = make_data()
random_data.raw["noise-expression"] = {}
local random_register = assert(loadfile("atlas/start_random.lua"))()
random_register(random_data, {{0, 0, 1}})
local seed_noise = random_data.raw["noise-expression"]
ok(seed_noise.fe_well_seed ~= nil, "missing well seed expression")
ok(seed_noise.fe_well_seed.expression ~= seed_noise.fe_seed_fraction.expression,
   "well seed is not the land seed")
local function well_seed(seed)
  return eval_expression(seed_noise, {
    map_seed = seed, map_seed_small = seed % 65536,
  }, seed_noise.fe_well_seed.expression)
end
local seed_value = well_seed(42)
ok(seed_value == well_seed(42) and seed_value >= 0 and seed_value < 1,
   "well seed repeatable and normalized")
ok(seed_value ~= well_seed(43), "well seed uses low half")
ok(seed_value ~= well_seed(42 + 65536), "well seed uses high half")

ok(presets["default"] == default_before, "default preset untouched")
ok(presets["rich-resources"] == rich_before, "vanilla preset untouched")
ok(rich_before.basic_settings.property_expression_names.elevation
   == rich_snapshot, "vanilla values untouched")
for name, layout in pairs({["f-earth-pacific"] = "fe_pacific",
    ["f-earth-atlantic"] = "fe_atlantic"}) do
  local preset = presets[name]
  ok(preset ~= nil, "missing preset " .. name)
  ok(preset.order > presets["default"].order, name .. " after default")
  ok(preset.order < presets["rich-resources"].order,
     name .. " directly after default")
  local names = preset.basic_settings.property_expression_names
  ok(names.fe_01_layout == layout, name .. " layout")
  ok(names.fe_02_scale == "fe_scale_128", name .. " default scale")
  ok(names.elevation == "fe_elevation_earth", name .. " must show the actual earth generator")
  local property_count = 0
  for _ in pairs(names) do property_count = property_count + 1 end
  ok(property_count == 3, name .. " leaves other property keys intact")
  for key in pairs(preset) do
    ok(key == "order" or key == "basic_settings",
       name .. " extra preset field " .. key)
  end
  local function no_hidden(value, path)
    if type(value) ~= "table" then return end
    for key in pairs(value) do
      ok(not tostring(key):find("exempt", 1, true) and
         not tostring(key):find("hidden", 1, true),
         name .. " hidden flag at " .. tostring(path))
      no_hidden(value[key], tostring(path) .. "." .. tostring(key))
    end
  end
  no_hidden(preset, name)
end
ok(presets["f-earth-pacific"].order < presets["f-earth-atlantic"].order,
   "pacific before atlantic")

local source = assert(io.open("atlas/start_menu.lua", "rb"))
local text = source:read("*a")
source:close()
ok(text:find("settings.startup", 1, true) == nil, "no startup settings")
ok(text:find("script.", 1, true) == nil, "no runtime script")
ok(text:find("math.random", 1, true) == nil, "no Lua RNG")
ok(text:find("\194\183", 1, true) == nil, "no middle-dot symbol")

-- Larger unequal fixture with 11 regions and 107 sites stays balanced.
local regions, total = {}, 0
local counts = {10, 10, 10, 10, 10, 10, 10, 10, 10, 9, 8}
for r = 1, #counts do
  local sites = {}
  for s = 1, counts[r] do
    total = total + 1
    sites[s] = {id = string.format("site_%03d", total),
                lon = total, lat = total / 2}
  end
  regions[r] = {id = string.format("region_%02d", r), sites = sites}
end
local large_data = make_data()
register(large_data, {default_scale = 128, regions = regions,
  scales = {256, 32, 128, 45, 181, 64, 91}})
ok(total == 107, "large fixture sites")
local large_noise = large_data.raw["noise-expression"]
ok(max_if_depth(large_noise.fe_lon0.expression) <= 9,
   "large balanced lon lookup")
ok(max_if_depth(large_noise.fe_lat0.expression) <= 9,
   "large balanced lat lookup")
ok(eval_expression(large_noise,
  {fe_03_region = 0, fe_seed_fraction = 0.5, fe_02_scale = 128},
  large_noise.fe_lon0.expression) == 54, "global random large fixture")
ok(eval_expression(large_noise, {}, large_noise.fe_well_x.expression) == 10
   and eval_expression(large_noise, {}, large_noise.fe_well_y.expression) == 0,
   "catalogue without wells falls back to (10,0)")

-- Invalid catalogues fail closed.
local bad_data = make_data()
local bad = catalog()
bad.regions[1].sites[2].id = bad.regions[1].sites[1].id
ok(not pcall(register, bad_data, bad), "duplicate site id rejected")
bad = catalog()
bad.regions[1].id = "Bad-Id"
ok(not pcall(register, bad_data, bad), "invalid id rejected")
bad = catalog()
bad.default_scale = nil
ok(not pcall(register, bad_data, bad), "missing default scale rejected")
bad = catalog()
bad.default_scale = 450
ok(not pcall(register, bad_data, bad), "default scale outside choices rejected")
bad = catalog()
bad.default_scale = 128.5
ok(not pcall(register, bad_data, bad), "non-integer default scale rejected")

print(string.format("start menu tests passed: %d assertions", passed))
