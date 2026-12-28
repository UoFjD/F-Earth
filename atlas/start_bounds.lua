-- Pure data-stage safe geographic bounds for the two fixed Atlas cuts.
local function snap(expression)
  local nearest = "floor(" .. expression .. " + 0.5)"
  local tolerance = "max(0.00001, 0.0000001 * abs(" .. expression .. "))"
  return "if(abs(" .. expression .. " - " .. nearest .. ") < " .. tolerance
    .. ", " .. nearest .. ", " .. expression .. ")"
end

local function floor_bound(expression)
  return "clamp(floor(" .. snap(expression) .. "), -990000, 990000)"
end

local function ceil_bound(expression)
  return "clamp(-floor(-(" .. snap(expression) .. ")), -990000, 990000)"
end

local function register(data)
  local definitions = {
    {"fe_bounds_cut", "if(fe_01_layout > 0.5, 180, -30)"},
    {"fe_bounds_scale0",
     "max(max(30, min(5500, fe_requested_scale)), "
       .. "192 / max(90 - abs(fe_lat0), 0.000001))"},
    {"fe_bounds_clearance", "192 / fe_bounds_scale0"},
    {"fe_bounds_west",
     "clamp((fe_lon0 - fe_bounds_cut) - 360 * floor((fe_lon0 - "
       .. "fe_bounds_cut) / 360), max(0.5, fe_bounds_clearance), "
       .. "360 - max(0.5, fe_bounds_clearance))"},
    {"fe_bounds_lat_north",
     "min(90, max(85, fe_lat0 + max(1, fe_bounds_clearance))) - fe_lat0"},
    {"fe_bounds_lat_south",
     "fe_lat0 - max(-90, min(-60, fe_lat0 - max(1, fe_bounds_clearance)))"},
    {"fe_bounds_span",
     "max(max(fe_bounds_west, 360 - fe_bounds_west), "
       .. "max(fe_bounds_lat_north, fe_bounds_lat_south))"},
    {"fe_scale", "min(fe_bounds_scale0, 990000 / fe_bounds_span)"},
    {"fe_xmin", floor_bound("-fe_bounds_west * fe_scale")},
    {"fe_xmax", ceil_bound("(360 - fe_bounds_west) * fe_scale")},
    {"fe_ymin", floor_bound("-fe_bounds_lat_north * fe_scale")},
    {"fe_ymax", ceil_bound("fe_bounds_lat_south * fe_scale")},
  }
  local prototypes = {}
  for _, definition in ipairs(definitions) do
    prototypes[#prototypes + 1] = {
      type = "noise-expression", name = definition[1],
      expression = definition[2],
    }
  end
  data:extend(prototypes)
end

return register
