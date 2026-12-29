-- All inputs are constant over a map. The well draw is independent of the start draw.
-- Use both seed halves, keeping every integer product below 2^24. Round the
-- high word after subtracting the exact low word, even near the uint32 limit.
return function(data, land)
  local expressions = {}
  local function define(name, value)
    expressions[#expressions+1] = {type="noise-expression", name=name, expression=value}
  end
  define("fe_seed_high", "floor((map_seed - map_seed_small) / 65536 + 0.5)")
  local function mix(name, a, b)
    local word = name .. "_word"
    define(word, "(" .. a .. " * map_seed_small + " .. b .. " * fe_seed_high) % 65536")
    define(name, "((" .. word .. " % 256) * 256 + floor(" .. word .. " / 256)) / 65536")
  end
  mix("fe_seed_fraction", 149, 99)
  mix("fe_seed_east", 71, 179)
  mix("fe_seed_north", 199, 43)
  mix("fe_well_seed", 173, 67)
  define("fe_land_slot", "1 + floor(fe_seed_fraction * " .. #land .. ")")

  local function column(index, first, last)
    if first == last then return tostring(land[first][index]) end
    local mid = math.floor((first + last) / 2)
    return "if(fe_land_slot <= " .. mid .. ", " .. column(index, first, mid)
      .. ", " .. column(index, mid+1, last) .. ")"
  end
  define("fe_land_radius", column(3, 1, #land))
  define("fe_land_lon", column(1, 1, #land) .. " + (2 * fe_seed_east - 1) * fe_land_radius")
  define("fe_land_lat", column(2, 1, #land) .. " + (2 * fe_seed_north - 1) * fe_land_radius")
  data:extend(expressions)
end
