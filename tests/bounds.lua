-- Offline tests for f-earth/prototypes/bounds.lua.
-- Run from the repository root with: luajit tests/bounds.lua

package.path = "./f-earth/?.lua;./f-earth/?/init.lua;" .. package.path

local bounds = require("prototypes.bounds")
local config = require("prototypes.config")

local passed = 0
local function ok(condition, message)
  if not condition then
    error(message or "assertion failed", 2)
  end
  passed = passed + 1
end

local function near(actual, expected, epsilon, label)
  epsilon = epsilon or 1e-7
  if math.abs(actual - expected) > epsilon then
    error(string.format("%s: expected %.12f, got %.12f", label or "value",
      expected, actual), 2)
  end
  passed = passed + 1
end

local result_keys = {
  "fe_lon0",
  "fe_lat0",
  "fe_scale",
  "fe_xmin",
  "fe_xmax",
  "fe_ymin",
  "fe_ymax",
  "fe_use_oom",
  "fe_spawn_assist",
  "fe_canals_on",
  "fe_fords_on",
}

local function check_result_shape(result)
  local seen = {}
  local count = 0
  for key, value in pairs(result) do
    count = count + 1
    ok(type(key) == "string", "result keys must be strings")
    ok(type(value) == "number", "result value for " .. key .. " must be numeric")
    seen[key] = true
  end
  ok(count == 11, "expected exactly 11 result keys, got " .. count)
  for _, key in ipairs(result_keys) do
    ok(seen[key] == true, "missing result key " .. key)
  end
end

local function startup_with(overrides)
  local startup = {}
  for name, value in pairs(config.defaults) do
    startup[name] = { value = value }
  end
  for name, value in pairs(overrides or {}) do
    startup[name] = { value = value }
  end
  return startup
end

local function expect_xy(result, xmin, xmax, ymin, ymax, label)
  ok(result.fe_xmin == xmin,
    string.format("%s xmin: expected %d, got %d", label, xmin, result.fe_xmin))
  ok(result.fe_xmax == xmax,
    string.format("%s xmax: expected %d, got %d", label, xmax, result.fe_xmax))
  ok(result.fe_ymin == ymin,
    string.format("%s ymin: expected %d, got %d", label, ymin, result.fe_ymin))
  ok(result.fe_ymax == ymax,
    string.format("%s ymax: expected %d, got %d", label, ymax, result.fe_ymax))
end

-- Defaults: pacific + Tasmania + default latitude limits and scale 450.
do
  local result = bounds.compute(nil)
  check_result_shape(result)
  near(result.fe_lon0, 147.33, 1e-12, "default lon0")
  near(result.fe_lat0, -42.88, 1e-12, "default lat0")
  near(result.fe_scale, 450.0, 1e-12, "default scale")
  expect_xy(result, -79799, 82202, -57546, 7704, "default Tasmania")
  ok(result.fe_xmax - result.fe_xmin == 162001, "default width")
  ok(result.fe_ymax - result.fe_ymin == 65250, "default height")
  ok(result.fe_use_oom == 1, "default out-of-map flag")
  ok(result.fe_spawn_assist == 1, "default spawn assist flag")
  ok(result.fe_canals_on == 0, "canals frozen off")
  ok(result.fe_fords_on == 0, "fords frozen off")

  local empty = bounds.compute({})
  check_result_shape(empty)
  expect_xy(empty, -79799, 82202, -57546, 7704, "empty startup defaults")
end

-- Coincident spawn longitude and cut longitude must still leave a nonzero
-- west/east span (0.5 degrees without assist).
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "custom",
    ["f-earth-custom-cut-lon"] = -30.0,
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 0.0,
    ["f-earth-spawn-lon"] = -30.0,
    ["f-earth-scale"] = 450.0,
    ["f-earth-lat-north"] = 10.0,
    ["f-earth-lat-south"] = -10.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(result)
  expect_xy(result, -225, 161775, -4500, 4500, "cut coincidence")
  ok(result.fe_spawn_assist == 0, "assist off flag")
end

-- Negative modulo: lon0 - cut = -140 must wrap to 220 degrees west.
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 0.0,
    ["f-earth-spawn-lon"] = -170.0,
    ["f-earth-scale"] = 450.0,
    ["f-earth-lat-north"] = 10.0,
    ["f-earth-lat-south"] = -10.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(result)
  expect_xy(result, -99000, 63000, -4500, 4500, "negative modulo")
  near(result.fe_scale, 450.0, 1e-12, "negative modulo scale")
end

-- Wrap at the negative multiple of 360: lon0 - cut = -360 maps to 0, then
-- clamps to the minimum half-degree margin.
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "atlantic",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 0.0,
    ["f-earth-spawn-lon"] = -180.0,
    ["f-earth-scale"] = 450.0,
    ["f-earth-lat-north"] = 10.0,
    ["f-earth-lat-south"] = -10.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(result)
  expect_xy(result, -225, 161775, -4500, 4500, "negative multiple modulo")
end

-- auto-symmetric forces exactly 180 degrees on both sides of the spawn.
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "auto-symmetric",
    ["f-earth-spawn-preset"] = "pearl-river",
    ["f-earth-scale"] = 1000.0,
  }))
  check_result_shape(result)
  near(result.fe_lon0, 113.26, 1e-12, "symmetric lon0")
  near(result.fe_lat0, 23.13, 1e-12, "symmetric lat0")
  near(result.fe_scale, 1000.0, 1e-12, "symmetric scale")
  expect_xy(result, -180000, 180000, -61870, 83130, "auto-symmetric")
  ok(result.fe_xmin == -result.fe_xmax, "symmetric full span")
end

-- London pacific at requested 5500 clamps scale to 990000 / 330.45 and caps xmax.
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "london",
    ["f-earth-scale"] = 5500.0,
  }))
  check_result_shape(result)
  near(result.fe_lon0, -0.45, 1e-12, "London lon0")
  near(result.fe_lat0, 51.50, 1e-12, "London lat0")
  near(result.fe_scale, 2995.9146618247846, 1e-6, "London clamped scale")
  expect_xy(result, -88530, 990000, -100364, 334045, "London 5500 clamp")
end

-- Tasmania at 5419 remains below the clamp and produces the specification example.
do
  local result = bounds.compute(startup_with({
    ["f-earth-spawn-preset"] = "tasmania",
    ["f-earth-scale"] = 5419.0,
  }))
  check_result_shape(result)
  near(result.fe_scale, 5419.0, 1e-12, "Tasmania 5419 scale")
  expect_xy(result, -960952, 989889, -692982, 92774, "Tasmania 5419")
  ok(result.fe_xmax - result.fe_xmin == 1950841, "Tasmania 5419 width")
end

-- Polar spawns at requested 30 with assist rise to 192 / 5 = 38.4 tiles/deg.
do
  local north = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 85.0,
    ["f-earth-spawn-lon"] = 0.0,
    ["f-earth-scale"] = 30.0,
    ["f-earth-lat-north"] = 85.0,
    ["f-earth-lat-south"] = -60.0,
    ["f-earth-spawn-assist"] = true,
  }))
  check_result_shape(north)
  near(north.fe_scale, 38.4, 1e-9, "north polar assisted scale")
  ok(north.fe_spawn_assist == 1, "north polar assist flag")
  expect_xy(north, -1152, 12672, -192, 5568, "north polar assisted")

  local south = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = -85.0,
    ["f-earth-spawn-lon"] = 0.0,
    ["f-earth-scale"] = 30.0,
    ["f-earth-lat-north"] = 85.0,
    ["f-earth-lat-south"] = -60.0,
    ["f-earth-spawn-assist"] = true,
  }))
  check_result_shape(south)
  near(south.fe_scale, 38.4, 1e-9, "south polar assisted scale")
  expect_xy(south, -1152, 12672, -6528, 192, "south polar assisted")
end

-- Assist off keeps requested 30 at the pole and still expands latitude limits
-- by the fixed one-degree margin.
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 85.0,
    ["f-earth-spawn-lon"] = 0.0,
    ["f-earth-scale"] = 30.0,
    ["f-earth-lat-north"] = 80.0,
    ["f-earth-lat-south"] = -60.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(result)
  near(result.fe_scale, 30.0, 1e-12, "polar assist-off scale")
  ok(result.fe_spawn_assist == 0, "assist off flag on polar")
  expect_xy(result, -900, 9900, -30, 4350, "polar assist-off")
end

-- Southern latitude limit expands to contain a -85 degree spawn with margin.
do
  local result = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = -85.0,
    ["f-earth-spawn-lon"] = 0.0,
    ["f-earth-scale"] = 30.0,
    ["f-earth-lat-north"] = 85.0,
    ["f-earth-lat-south"] = -80.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(result)
  near(result.fe_scale, 30.0, 1e-12, "south limit scale")
  expect_xy(result, -900, 9900, -5100, 30, "south latitude adjustment")
end

-- Low-scale assist widens margins around a coincident cut from 0.5 degrees
-- (15 tiles) to the 192-tile clearance (6.4 degrees at scale 30).
do
  local overrides = {
    ["f-earth-cut-mode"] = "custom",
    ["f-earth-custom-cut-lon"] = 0.0,
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 0.0,
    ["f-earth-spawn-lon"] = 0.0,
    ["f-earth-scale"] = 30.0,
    ["f-earth-lat-north"] = 10.0,
    ["f-earth-lat-south"] = -10.0,
    ["f-earth-spawn-assist"] = false,
  }
  local off = bounds.compute(startup_with(overrides))
  check_result_shape(off)
  ok(off.fe_spawn_assist == 0, "low-scale assist off flag")
  expect_xy(off, -15, 10785, -300, 300, "low-scale assist off")

  overrides["f-earth-spawn-assist"] = true
  local on = bounds.compute(startup_with(overrides))
  check_result_shape(on)
  ok(on.fe_spawn_assist == 1, "low-scale assist on flag")
  expect_xy(on, -192, 10608, -300, 300, "low-scale assist on")
end

-- Deepwater changes only the boundary mode field.
do
  local result = bounds.compute(startup_with({
    ["f-earth-boundary-tile"] = "deepwater",
  }))
  check_result_shape(result)
  expect_xy(result, -79799, 82202, -57546, 7704, "deepwater defaults")
  ok(result.fe_use_oom == 0, "deepwater flag")
end

-- Half-open rounding snaps near-integer products before outward flooring and
-- ceiling. 30.1 * 450 and 329.9 * 450 are mathematically integral but can drift
-- in binary floating point.
do
  local snapped = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 0.0,
    ["f-earth-spawn-lon"] = 0.1,
    ["f-earth-scale"] = 450.0,
    ["f-earth-lat-north"] = 10.0,
    ["f-earth-lat-south"] = -10.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(snapped)
  expect_xy(snapped, -13545, 148455, -4500, 4500, "near-integer snap")

  local fractional = bounds.compute(startup_with({
    ["f-earth-cut-mode"] = "pacific",
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 0.0,
    ["f-earth-spawn-lon"] = 0.1,
    ["f-earth-scale"] = 450.001,
    ["f-earth-lat-north"] = 10.0,
    ["f-earth-lat-south"] = -10.0,
    ["f-earth-spawn-assist"] = false,
  }))
  check_result_shape(fractional)
  expect_xy(fractional, -13546, 148456, -4501, 4501, "outward fractional rounding")
end

-- Every one of the fourteen named presets resolves to the exact table 4.1
-- coordinates, and the configuration exposes exactly the ten non-M4 settings.
do
  local preset_count = 0
  for name, coordinates in pairs(config.presets) do
    preset_count = preset_count + 1
    local result = bounds.compute(startup_with({
      ["f-earth-cut-mode"] = "auto-symmetric",
      ["f-earth-spawn-preset"] = name,
    }))
    check_result_shape(result)
    near(result.fe_lon0, coordinates.lon, 1e-12, name .. " lon")
    near(result.fe_lat0, coordinates.lat, 1e-12, name .. " lat")
  end
  ok(preset_count == 14, "expected 14 named presets, got " .. preset_count)
  ok(#config.preset_order == 15, "custom plus 14 named presets")
  ok(#config.settings == 10, "expected 10 startup settings")

  local setting_names = {}
  for _, setting in ipairs(config.settings) do
    setting_names[setting.name] = true
    ok(setting.setting_type == "startup", setting.name .. " must be startup")
  end
  ok(setting_names["f-earth-canals"] == nil, "canals setting omitted")
  ok(setting_names["f-earth-river-fords"] == nil, "river fords setting omitted")
end

print(string.format("bounds tests passed: %d assertions", passed))
