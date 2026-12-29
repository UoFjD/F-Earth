-- The two spot fields share the native candidate draw. Only their sampling
-- coordinates and coverage differ. The land field must never read elevation,
-- entity placement, or the final ore field.
local function samples(text, x, y)
  return (text:gsub("%f[%w_]x%s*=%s*x%f[^%w_]", "x = " .. x)
              :gsub("%f[%w_]y%s*=%s*y%f[^%w_]", "y = " .. y))
end

local function functions()
  local native = data.raw["noise-function"].resource_autoplace_all_patches
  local ore = table.deepcopy(native)
  ore.name = "fe_starter_patches"
  local e = ore.local_expressions
  -- Both draws need the same coarse, acyclic mask. Leave the game's
  -- global lake mask alone for other maps and custom resource generators.
  local starter = e.starting_patches:gsub("starting_resources_lake_mask", "fe_starting_lake_mask")
  local spot = starter:match("spot_noise%s*%b{}")
  -- The engine evaluates favorability at candidate coordinates, before
  -- the map-space transform. Keep the crash site clear at small scales.
  e.origin_excluder = "distance > max(40, 25 / fe_start_ratio)"
  e.fe_blobs = samples(e.blobs0, "x / fe_start_ratio", "y / fe_start_ratio")
  local start = samples(starter, "x / fe_start_ratio", "y / fe_start_ratio")
  e.starting_patches = "(" .. start:gsub("blobs0", "fe_blobs") .. ") / fe_start_ratio ^ 2"

  -- Sampling at fe_pull times the position puts the support centre at
  -- 1 / fe_pull of the way to the ore. Compact maps need less land beside it.
  local land = table.deepcopy(ore)
  land.name = "fe_starter_land"
  -- The native quota can shrink the last spot. Apply it to the ore only.
  -- Shortening its land connection as well could leave the ore under water.
  land.local_expressions.fe_pull = "1 + 0.5 * fe_start_ratio ^ 2"
  land.expression = samples(spot, "fe_pull * fe_start_x / fe_start_ratio",
                                  "fe_pull * fe_start_y / fe_start_ratio")
    :gsub("hard_region_target_quantity%s*=%s*1", "hard_region_target_quantity = 0")
    :gsub("spot_radius_expression%s*=[^,]+,", "spot_radius_expression = fe_radius,")
    :gsub("maximum_spot_basement_radius%s*=[^}]+", "maximum_spot_basement_radius = 192")
    :gsub("basement_value%s*=%s*basement_value", "basement_value = 0")
  -- The first bound reaches the dry core. The second covers the remaining
  -- distance to the deposit, its radius and the edge displacement.
  land.local_expressions.fe_radius =
    "max(distance - 30 / fe_start_ratio, (fe_pull - 1) * distance + "
      .. "fe_pull / 1.5 * (1.7 * starting_rq_factor * starting_area_spot_quantity ^ (1/3) + 10))"
  -- Split ordinary stone into smaller sampling regions on compact maps.
  -- Reducing the patch quantity by the same area factor preserves density.
  ore.parameters[#ore.parameters + 1] = "fe_grid"
  e.regular_patches = e.regular_patches
    :gsub("(region_size%s*=%s*1024)%s*,", "%1 * fe_grid,")
    :gsub("(suggested_minimum_candidate_point_spacing%s*=%s*[%d.]+)%s*,", "%1 * fe_grid,")
  local amount = ore.local_functions.regular_spot_quantity_base_at
  amount.expression = "(" .. amount.expression .. ") * fe_grid ^ 2"
  data:extend({ore, land})
end

return function(define)
  functions()
  -- Smoothly return to native distances at 64 tiles/degree. Preserve
  -- quantity by dividing density by the compressed area above.
  define("fe_start_ratio", "0.5 + 0.5 * t ^ 2 * (3 - 2 * t)",
         {t = "clamp((fe_scale - 32) / 32, 0, 1)"})
  define("fe_starting_lake_mask",
         "if(pond < (11 + 18 * fe_start_ratio) ^ 2, 0,"
            .. " if(fe_start_ratio < 1, 1, 0.7 + 0.3 * fe_coarse_land))",
         {pond = "(x * fe_start_ratio - 44) ^ 2 + (y * fe_start_ratio - 12) ^ 2"})

  -- Scale the shoreline displacement along with the starter patches.
  define("fe_start_x", "floor(x) + fe_start_ratio * (3 * fe_coast_noise + 200 * (fe_bend_u2 - fe_bend_u1))")
  define("fe_start_y", "floor(y) - fe_start_ratio * (3 * fe_coast_noise - 200 * (fe_bend_v2 - fe_bend_v1))")
  local fields = {}
  local function patch(id, source, controls)
    local key = "resource_autoplace_all_patches"
    if type(source) ~= "string" or not source:match("^" .. key .. "%s*%b{}$")
       or not source:match("has_starting_area_placement%s*=%s*1%s*,") then return end
    local name = "fe_start_land_" .. id
    local call = source:gsub(key, "fe_starter_land", 1)
    define(name, "if((freq > 0) * (sz > 0), " .. call .. ", 0)",
           {freq = controls.freq, sz = controls.sz})
    fields[#fields+1] = name
    local grid = id == "stone" and "clamp(fe_scale / 64, 0.5, 1)" or "1"
    return (source:gsub(key .. "%s*{", "fe_starter_patches{fe_grid = " .. grid .. ", ", 1))
  end
  local function finish()
    -- Shoreline correction can replace the outer tiles after elevation is
    -- sampled. Compact starts need two tiles of clearance around the dry core.
    define("fe_spawn_floor",
      "if((fe_spawn_dist <= 184) * ((fe_spawn_dist <= safe_radius) + (core < (27 + 10 * fe_start_ratio) ^ 2)"
        .. " + (deposits > 0)), 2.5, -100)",
      {safe_radius = "if(fe_start_ratio < 1, 34, 32)",
       core = "fe_start_x ^ 2 + fe_start_y ^ 2",
       deposits = #fields > 1 and ("max(" .. table.concat(fields, ", ") .. ")") or fields[1] or "0"})
  end
  return patch, finish
end
