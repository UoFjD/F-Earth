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
  -- A subtraction from a nearly full turn can lose a tile in float32.
  -- Preserve the catalogue's exact centidegrees through the subtractions.
  -- The seed-selected land window is continuous and must not be rounded.
  local definitions = {
    {"fe_bounds_lon", "if(fe_start_index > 0, floor(fe_lon0 * 100 + 0.5), fe_lon0 * 100)"},
    {"fe_bounds_lat", "if(fe_start_index > 0, floor(fe_lat0 * 100 + 0.5), fe_lat0 * 100)"},
    {"fe_bounds_cut", "if(fe_01_layout > 0.5, 18000, -3000)"},
    {"fe_bounds_scale0",
     "max(max(30, min(5500, fe_requested_scale)), "
       .. "19200 / max(9000 - abs(fe_bounds_lat), 0.0001))"},
    {"fe_bounds_clearance", "19200 / fe_bounds_scale0"},
    {"fe_bounds_west",
     "clamp((fe_bounds_lon - fe_bounds_cut) - 36000 * floor((fe_bounds_lon - "
       .. "fe_bounds_cut) / 36000), max(50, fe_bounds_clearance), "
       .. "36000 - max(50, fe_bounds_clearance))"},
    {"fe_bounds_lat_north",
     "min(9000, max(8500, fe_bounds_lat + max(100, fe_bounds_clearance))) - fe_bounds_lat"},
    {"fe_bounds_lat_south",
     "fe_bounds_lat - max(-9000, min(-6000, fe_bounds_lat - max(100, fe_bounds_clearance)))"},
    {"fe_bounds_span",
     "max(max(fe_bounds_west, 36000 - fe_bounds_west), "
       .. "max(fe_bounds_lat_north, fe_bounds_lat_south))"},
    {"fe_scale", "min(fe_bounds_scale0, 99000000 / fe_bounds_span)"},
    {"fe_xmin", floor_bound("-fe_bounds_west * fe_scale / 100")},
    {"fe_xmax", ceil_bound("(36000 - fe_bounds_west) * fe_scale / 100")},
    {"fe_ymin", floor_bound("-fe_bounds_lat_north * fe_scale / 100")},
    {"fe_ymax", ceil_bound("fe_bounds_lat_south * fe_scale / 100")},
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
