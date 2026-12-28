-- Share the expensive six-octave grain, keeping a distinct unit-energy pair
-- per tile. Leave unknown calls, climate selectors and non-Earth maps alone.
local function grain(call)
  local seed = tonumber(call:match("seed1%s*=%s*(%d+)%s*,"))
  if not seed or seed < 1001 or seed > 1224 or not call:find("octaves%s*=%s*6%s*,")
      or call:find("{[^}]*{") then return call end
  local function channel(index)
    return (call:gsub("(seed1%s*=%s*)%d+", "%1 " .. (1001 + index), 1))
  end
  local a, row = (seed - 1001) % 16, math.floor((seed - 1001) / 16)
  local b = (a + 1 + row % 7) % 16
  return "if(fe_atlas_active, 0.8 * " .. channel(a) .. (row % 2 == 0 and " + " or " - ")
    .. "0.6 * " .. channel(b) .. ", " .. call .. ")"
end

-- Keep Alien Biomes' installed tile and tree rules. Adapt their inputs on Earth.
return function(define)
  local function height(kind, names, key, expression)
    define(key, "if(fe_atlas_active, " .. expression .. ", elevation)")
    for _, name in ipairs(names) do
      local prototype = data.raw[kind][name]
      local ap = prototype and prototype.autoplace
      if ap then
        ap.local_expressions = ap.local_expressions or {}
        ap.local_expressions.elevation = key
      end
    end
  end

  -- The sand restriction and climate still select palms. Use the middle of
  -- their 0..2 band so Entity never needs to evaluate the detailed coastline.
  height("tree", {"tree-palm-a", "tree-palm-b"}, "fe_palm_height", "1")
  -- AB starts deep water at -5. Atlas uses the base threshold of -2.
  height("tile", {"deepwater"}, "fe_deep_height", "elevation - 3")

  -- Keep Atlas in charge of waterways, including its explicit ford pass.
  local mud = data.raw.tile["water-mud"].autoplace
  if mud and mud.probability_expression then
    mud.probability_expression = "if(fe_atlas_active, -inf, " .. mud.probability_expression .. ")"
  end

  -- Apply ridge cooling only to the surface. Trees still respect frozen
  -- ground via their tile restrictions without rebuilding 620 ridge segments.
  define("fe_ab_heat", "fe_climate_temperature + 0.08 * (fe_original_temperature - 50)")
  define("fe_ab_ground_heat", "fe_ab_heat"
      .. " - 12 * clamp((fe_ridge_bank + 0.28 * fe_scale) / (0.36 * fe_scale), 0, 1)")
  local function palette(heat)
    return "clamp(min(4 * (" .. heat .. " - 3), 18 + " .. heat
      .. " + 30 * clamp(1.5 - 3 * fe_climate_moisture, 0, 1)), -20, 85)"
  end
  local volcanic = false
  for name, tile in pairs(data.raw.tile) do
    local ap = tile.autoplace
    if tile.subgroup == "alien-biome-tiles" and ap and type(ap.probability_expression) == "string" then
      if type(name) == "string" and name:match("^volcanic%-") then volcanic = true end
      ap.local_expressions = ap.local_expressions or {}
      ap.local_expressions.temperature = ap.local_expressions.temperature or "fe_ab_surface"
      ap.probability_expression = ap.probability_expression:gsub("%f[%w_]multioctave_noise%s*%b{}", grain)
    end
  end
  -- Map only the surface to AB's 100..150 volcanic band. Respect players
  -- who disabled all volcanic tiles in AB. Air temperature stays unchanged.
  local surface = palette("fe_ab_ground_heat")
  if volcanic then
    surface = "if(fe_volcano > 0, 105 + 45 * fe_volcano, " .. surface .. ")"
  end
  define("fe_ab_surface", "if(fe_atlas_active, " .. surface .. ", temperature)")
  -- AB uses <0 for snow, 20..50 for green and 60..100 for warm minerals.
  -- Dry sand is pale, semi-arid soil redder, wet vegetation near neutral.
  return {
    shallow = "-inf",
    temperature = palette("fe_ab_heat"),
    moisture = "clamp(1.2 * fe_climate_moisture + moisture_adjusted_bias + 0.27 * moisture_noise, 0, 1)",
    aux = "clamp(0.45 * (aux_basic - 0.5) + min(0.08 + 4 * fe_climate_moisture,"
      .. " max(0.38, 0.9 - fe_climate_moisture)), 0.05, 0.74)",
  }
end
