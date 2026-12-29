-- Stone has no site list. Increase its yield for landfill without changing
-- the probability of a patch or which resource wins a placement collision.
local ores = {
  {"iron", "iron-ore", 680}, {"copper", "copper-ore", 680}, {"coal", "coal", 620},
  {"oil", "crude-oil", 820}, {"uranium", "uranium-ore", 360}, {"stone", "stone"},
}

return function(props, define, starter)
  require("prototypes.generated.ores")
  define("fe_ore_reach", "clamp((distance - 600) / 1200, 0, 1)")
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
      if starter and id ~= "oil" and id ~= "uranium" then
        locals.base = starter(id, source.expression, locals) or original.name
      end
      if strength then
        -- A small noisy core can create a patch. The surrounding district
        -- only enriches existing patches, without filling all the land.
        locals.reach = "fe_ore_" .. id .. "_distance"
        locals.radius = "clamp(fe_scale * 0.074, 10, 32) * clamp(sqrt(sz), 0.3, 2)"
        locals.core = strength .. " * fe_ore_reach * clamp(1 + fe_ore_warp - reach / radius, 0, 1)"
        locals.district = "clamp(1 - reach / clamp(3.5 * fe_scale, 160, 1800), 0, 1)"
        locals.enriched = "base + 0.35 * fe_ore_reach * district * max(0, base)"
        field = "if(core > 0, max(enriched, core), enriched)"
      end
      -- Passing zero frequency to the native spot generator can produce
      -- non-finite positions on imported maps. Guard the original field too.
      define(name, "if((freq > 0) * (sz > 0), if(fe_atlas_active, "
        .. field .. ", " .. original.name .. "), 0)", locals)
      props[key] = name
      if id == "stone" and not props["entity:stone:richness"]
          and not props["entity:stone:probability"] then
        local stone = data.raw.resource.stone
        local richness = stone and stone.autoplace and stone.autoplace.richness_expression
        if type(richness) == "string" and richness ~= "" then
          define("fe_stone_richness", "(" .. richness .. ") * if(fe_atlas_active, 2, 1)")
          props["entity:stone:richness"] = "fe_stone_richness"
        end
      end
    end
  end
end
