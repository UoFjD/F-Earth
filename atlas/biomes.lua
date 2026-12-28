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

  -- Preserve AB's hot/cold controls. Cool the existing mountain crests,
  -- with a gradual falloff along their flanks in geographic units.
  define("fe_ab_heat", "fe_climate_temperature + 0.08 * (fe_original_temperature - 50)"
      .. " - 12 * clamp((fe_ridge_bank + 0.28 * fe_scale) / (0.36 * fe_scale), 0, 1)")
  -- AB uses <0 for snow, 20..50 for green and 60..100 for warm minerals.
  -- Dry sand is pale, semi-arid soil redder, wet vegetation near neutral.
  return {
    shallow = "-inf",
    temperature = "clamp(min(4 * (fe_ab_heat - 3), 18 + fe_ab_heat"
      .. " + 30 * clamp(1.5 - 3 * fe_climate_moisture, 0, 1)), -20, 85)",
    moisture = "clamp(1.2 * fe_climate_moisture + moisture_adjusted_bias + 0.27 * moisture_noise, 0, 1)",
    aux = "clamp(0.45 * (aux_basic - 0.5) + min(0.08 + 4 * fe_climate_moisture,"
      .. " max(0.38, 0.9 - fe_climate_moisture)), 0.05, 0.74)",
  }
end
