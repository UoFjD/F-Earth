-- Offline tests for atlas/start_bounds.lua
local register = assert(loadfile("atlas/start_bounds.lua"))()
assert(type(register) == "function", "module must return a function")

local passed = 0
local function ok(condition, message)
  if not condition then error(message or "assertion failed", 2) end
  passed = passed + 1
end

local function clamp(value, low, high)
  return math.max(low, math.min(high, value))
end

-- Independent double-precision reference of the retained safe bounds math.
local function reference(lon0, lat0, layout, requested)
  local cut = layout > 0.5 and 180 or -30
  local scale0 = math.max(clamp(requested, 30, 5500),
    192 / math.max(1e-6, 90 - math.abs(lat0)))
  local clearance = 192 / scale0
  local lat_margin = math.max(1, clearance)
  local lon_margin = math.max(0.5, clearance)
  local lat_north = math.min(90, math.max(85, lat0 + lat_margin))
  local lat_south = math.max(-90, math.min(-60, lat0 - lat_margin))
  local raw = lon0 - cut
  local west = clamp(raw - 360 * math.floor(raw / 360),
    lon_margin, 360 - lon_margin)
  local east = 360 - west
  local dlat_north = lat_north - lat0
  local dlat_south = lat0 - lat_south
  local max_span = math.max(west, east, dlat_north, dlat_south)
  local scale = math.min(scale0, 990000 / max_span)
  local function snap_value(value)
    local nearest = math.floor(value + 0.5)
    if math.abs(value - nearest) < 1e-7 then return nearest end
    return value
  end
  local function floor_bound(expr)
    return clamp(math.floor(snap_value(expr)), -990000, 990000)
  end
  local function ceil_bound(expr)
    return clamp(math.ceil(snap_value(expr)), -990000, 990000)
  end
  return {
    scale = scale,
    xmin = floor_bound(-west * scale),
    xmax = ceil_bound(east * scale),
    ymin = floor_bound(-dlat_north * scale),
    ymax = ceil_bound(dlat_south * scale),
  }
end

local function make_data()
  local data = {raw = {
    ["noise-expression"] = {
      existing = {type = "noise-expression", name = "existing",
                  expression = "keep"},
    },
  }}
  local extended = 0
  function data:extend(prototypes)
    extended = extended + 1
    for _, prototype in ipairs(prototypes) do
      ok(prototype.type == "noise-expression", "noise type")
      ok(data.raw["noise-expression"][prototype.name] == nil,
         "duplicate " .. tostring(prototype.name))
      data.raw["noise-expression"][prototype.name] = prototype
    end
  end
  return data, function() return extended end
end

local function evaluate(prototypes, inputs, name)
  local cache = {}
  local function eval_text(text)
    local code = text:gsub("if%(", "__if(")
    local chunk = assert(loadstring("return " .. code))
    local environment = {}
    setmetatable(environment, {__index = function(_, token)
      if token == "__if" then
        return function(condition, yes, no)
          if condition == false or condition == 0 then return no end
          return yes
        end
      elseif token == "floor" then return math.floor
      elseif token == "abs" then return math.abs
      elseif token == "max" then return math.max
      elseif token == "min" then return math.min
      elseif token == "clamp" then return clamp
      end
      if inputs[token] ~= nil then return inputs[token] end
      if cache[token] ~= nil then return cache[token] end
      local prototype = prototypes[token]
      assert(prototype, "missing expression " .. tostring(token))
      local value = eval_text(prototype.expression)
      cache[token] = value
      return value
    end})
    setfenv(chunk, environment)
    return chunk()
  end
  return eval_text(prototypes[name].expression)
end

local data, extensions = make_data()
local existing_before = data.raw["noise-expression"].existing.expression
register(data)
ok(extensions() == 1, "one data:extend call")
local noise = data.raw["noise-expression"]
ok(noise.existing.expression == existing_before, "existing untouched")

for _, name in ipairs({"fe_scale", "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax"}) do
  ok(noise[name] ~= nil, "missing output " .. name)
  ok(noise[name].type == "noise-expression", name .. " type")
  ok(noise[name].intended_property == nil, name .. " not an option")
end
for name, prototype in pairs(noise) do
  ok(prototype.expression:find("math%.random") == nil,
     name .. " no Lua RNG")
  ok(prototype.expression:find("%%") == nil, name .. " no percent operator")
  ok(prototype.expression:find("%f[%w_]x%f[^%w_]") == nil,
     name .. " no x coordinate")
  ok(prototype.expression:find("%f[%w_]y%f[^%w_]") == nil,
     name .. " no y coordinate")
end

local function outputs(lon0, lat0, layout, scale)
  local inputs = {
    fe_lon0 = lon0, fe_lat0 = lat0,
    fe_start_index = math.abs(lon0 * 100 - math.floor(lon0 * 100 + 0.5)) < 1e-9 and 1 or 0,
    fe_01_layout = layout, fe_requested_scale = scale,
  }
  return {
    scale = evaluate(noise, inputs, "fe_scale"),
    xmin = evaluate(noise, inputs, "fe_xmin"),
    xmax = evaluate(noise, inputs, "fe_xmax"),
    ymin = evaluate(noise, inputs, "fe_ymin"),
    ymax = evaluate(noise, inputs, "fe_ymax"),
  }
end

local function check(lon0, lat0, layout, requested, expected, label)
  label = label or string.format("%s,%s/l%s@s%s", lon0, lat0, layout, requested)
  local actual = outputs(lon0, lat0, layout, requested)
  expected = expected or reference(lon0, lat0, layout, requested)
  ok(math.abs(actual.scale - expected.scale)
     <= math.max(1e-9, math.abs(expected.scale) * 1e-12),
     label .. " scale " .. tostring(actual.scale) .. " vs "
     .. tostring(expected.scale))
  for _, key in ipairs({"xmin", "xmax", "ymin", "ymax"}) do
    ok(actual[key] == expected[key],
       label .. " " .. key .. " " .. tostring(actual[key]) .. " vs "
       .. tostring(expected[key]))
  end
  return actual
end

check(147.33, -42.88, 0, 450,
  {scale = 450, xmin = -79799, xmax = 82202, ymin = -57546, ymax = 7704},
  "default Tasmania")

check(-30 + 1e-9, 0, 0, 450,
  {scale = 450, xmin = -225, xmax = 161775, ymin = -38250, ymax = 27000},
  "Pacific seam east")
check(-30 - 1e-9, 0, 0, 450,
  {scale = 450, xmin = -161775, xmax = 225, ymin = -38250, ymax = 27000},
  "Pacific seam west")
check(180 + 1e-9, 0, 1, 450,
  {scale = 450, xmin = -225, xmax = 161775, ymin = -38250, ymax = 27000},
  "Atlantic seam east")
check(180 - 1e-9, 0, 1, 450,
  {scale = 450, xmin = -161775, xmax = 225, ymin = -38250, ymax = 27000},
  "Atlantic seam west")

check(0, 85, 0, 30,
  {scale = 38.4, xmin = -1152, xmax = 12672, ymin = -192, ymax = 5568},
  "small north polar")
check(0, -85, 0, 30,
  {scale = 38.4, xmin = -1152, xmax = 12672, ymin = -6528, ymax = 192},
  "small south polar")

check(-0.45, 51.50, 0, 5500,
  {scale = 990000 / 330.45, xmin = -88530, xmax = 990000,
   ymin = -100364, ymax = 334045},
  "London asymmetric clamp")
check(170, 0, 1, 5500)
check(10, 80, 0, 450)

check(0, 0, 0, 10)
check(0, 0, 0, 9000)
check(147.33, -42.88, 1, 450)

local source = assert(io.open("atlas/start_bounds.lua", "rb"))
local text = source:read("*a")
source:close()
ok(text:find("settings.startup", 1, true) == nil, "no startup settings")
ok(text:find("script.", 1, true) == nil, "no runtime script")
ok(text:find("math.random", 1, true) == nil, "no Lua RNG")
ok(text:find("\194\183", 1, true) == nil, "no middle-dot symbol")

print(string.format("start bounds tests passed: %d assertions", passed))
