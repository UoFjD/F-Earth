-- Native patch placement and map controls are shared by both sources.
-- Peak values are in the native patch field, before the richness modifier.
local ores = {
  {"iron", "iron-ore", 18500}, {"copper", "copper-ore", 18500}, {"coal", "coal", 16500},
  {"oil", "crude-oil", 27000}, {"uranium", "uranium-ore", 13000}, {"stone", "stone"},
}
-- One well inside the dry core, with a clear 3x3 pump footprint. Its field
-- value gives 450000 oil at richness 1 after the native +220000 offset.
local oil_tile = "(floor(x) == 0) * (floor(y) == -10)"
local oil_field = "(450000 - 220000) * 0.020833333333333"

return function(props, define, starter)
  require("prototypes.generated.ores")
  define("fe_ore_reach", "clamp((distance - 184) / 116, 0, 1)")
  -- The base patch radius already levels off. Replace the subsequent
  -- unbounded richness multiplier with a smooth approach to 1.5.
  define("fe_distance_adjustment", "(1 + 0.5 * extra / (1300 + extra)) / (1 + extra / 2600)",
         {extra = "max(distance - 1600, 0)"})
  define("fe_mining_yield", "if(distance <= 184, 1, (2 / 3) * fe_distance_adjustment)")
  -- There are no quarry records. Stone has to cover landfill costs using
  -- the ordinary field alone. Keep the previous starting amount.
  define("fe_quarry_yield", "if(distance <= 184, 2, 2.5 * fe_distance_adjustment)")
  define("fe_ore_warp",
         "0.32 * clamp(basis_noise(x / 19, y / 19, map_seed, 8457, 1, 1), -1, 1)"
         .. " + 0.16 * clamp(basis_noise(x / 5, y / 5, map_seed, 8458, 1, 1), -1, 1)")

  for _, row in ipairs(ores) do
    local id, ore, strength = row[1], row[2], row[3]
    local key = "default-" .. ore .. "-patches"
    local source = data.raw["noise-expression"][key]
    -- Respect an explicit per-planet replacement or removal by another mod.
    if source and not props[key] then
      local original = table.deepcopy(source)
      original.name = "fe_original_" .. id
      data:extend({original})
      local name = "fe_ore_" .. id .. "_patches"
      local locals = {
        sz = "var('control:" .. ore .. ":size')",
        freq = "var('control:" .. ore .. ":frequency')",
        base = original.name,
      }
      local field = "base"
      local resource = data.raw.resource[ore]
      local entity = "entity:" .. ore
      local custom_richness = props[entity .. ":richness"]
      local custom_probability = props[entity .. ":probability"]
      local starter_oil = id == "oil" and not custom_richness
        and not custom_probability
      if starter and id ~= "oil" and id ~= "uranium" then
        locals.base = starter(id, source.expression, locals) or original.name
      end
      if strength then
        -- Major sites form mineable patches. Other sites only enrich
        -- existing native deposits, even on the smallest map.
        locals.reach = "fe_ore_" .. id .. "_distance"
        locals.radius = "fe_ore_" .. id .. "_radius * clamp(sqrt(sz), 0.3, 2)"
        locals.core = strength .. " * fe_ore_reach * freq * clamp(1 + fe_ore_warp - reach / radius, 0, 1)"
        locals.district = "clamp(1 - reach / clamp(3.5 * fe_scale, 160, 1800), 0, 1)"
        locals.enriched = "base + 0.35 * fe_ore_reach * district * max(0, base)"
        field = "if(core > 0, max(enriched, core), enriched)"
      end
      if starter_oil then
        field = "if(" .. oil_tile .. ", " .. oil_field .. ", " .. field .. ")"
      end
      -- Passing zero frequency to the native spot generator can produce
      -- non-finite positions on imported maps. Guard the original field too.
      define(name, "if((freq > 0) * (sz > 0), if(fe_atlas_active, "
        .. field .. ", " .. original.name .. "), 0)", locals)
      props[key] = name
      if not custom_richness and not custom_probability then
        local richness = resource and resource.autoplace and resource.autoplace.richness_expression
        if type(richness) == "string" and richness ~= "" then
          local modifier = id == "stone" and "fe_quarry_yield" or "fe_mining_yield"
          local output = "fe_" .. id .. "_richness"
          define(output, "(" .. richness .. ") * if(fe_atlas_active, " .. modifier .. ", 1)")
          props[entity .. ":richness"] = output
        end
      end
      if starter_oil then
        local probability = resource and resource.autoplace
          and resource.autoplace.probability_expression
        if type(probability) == "string" and probability ~= "" then
          define("fe_oil_probability", "if(fe_atlas_active, if(" .. oil_tile
            .. ", (freq > 0) * (sz > 0) * (rich > 0), " .. probability .. "), "
            .. probability .. ")",
            {freq = "var('control:crude-oil:frequency')",
             sz = "var('control:crude-oil:size')",
             rich = "var('control:crude-oil:richness')"})
          props[entity .. ":probability"] = "fe_oil_probability"
        end
      end
    end
  end
end
