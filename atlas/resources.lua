-- Native patch placement and map controls are shared by both sources.
-- Peak values are in the native patch field, before the richness modifier.
local ores = {
  {"iron", "iron-ore", 18500}, {"copper", "copper-ore", 18500}, {"coal", "coal", 16500},
  {"oil", "crude-oil", 27000}, {"uranium", "uranium-ore", 13000}, {"stone", "stone"},
}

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

  local noise = data.raw["noise-expression"] or {}
  local resources = data.raw.resource or {}
  local oil = resources["crude-oil"]
  local ap = oil and oil.autoplace
  -- Native wells normally lose placement conflicts to solid ore. Reserve
  -- the pump footprint east of the freeplay wreck only if we own the oil rules.
  local starter_oil = type(ap) == "table"
      and type(ap.probability_expression) == "string" and ap.probability_expression ~= ""
      and type(ap.richness_expression) == "string" and ap.richness_expression ~= ""
      and noise["default-crude-oil-patches"]
      and not (props["default-crude-oil-patches"]
                 or props["entity:crude-oil:probability"]
                 or props["entity:crude-oil:richness"])
  if starter_oil then
    define("fe_oil_start", "fe_atlas_active * (var('control:crude-oil:frequency') > 0)"
        .. " * (var('control:crude-oil:size') > 0) * (var('control:crude-oil:richness') > 0)")
    define("fe_well_tile", "fe_oil_start * (floor(x) == fe_well_x) * (floor(y) == fe_well_y)")
    define("fe_pump_pad", "fe_oil_start * (abs(floor(x) - fe_well_x) <= 1)"
        .. " * (abs(floor(y) - fe_well_y) <= 1)")

    -- A tree can be offset within its tile and overlap the well from outside
    -- the 3x3 footprint. Leave one extra tile clear for trees and rocks.
    define("fe_well_clearing", "fe_oil_start * (abs(floor(x) - fe_well_x) <= 2)"
        .. " * (abs(floor(y) - fe_well_y) <= 2)")
    for _, kind in ipairs({"tree", "simple-entity"}) do
      for _, prototype in pairs(data.raw[kind] or {}) do
        local place = prototype.autoplace
        local probability = place and place.probability_expression
        if type(probability) == "string" and probability ~= "" then
          place.probability_expression = "if(fe_well_clearing, 0, " .. probability .. ")"
        end
      end
    end
  end

  for _, row in ipairs(ores) do
    local id, ore, strength = row[1], row[2], row[3]
    local key = "default-" .. ore .. "-patches"
    local source = noise[key]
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
      local start_solid = id ~= "oil" and id ~= "uranium"
      if starter and start_solid then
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
      if starter_oil and start_solid then
        field = "if(fe_pump_pad, 0, " .. field .. ")"
      end
      -- Passing zero frequency to the native spot generator can produce
      -- non-finite positions on imported maps. Guard the original field too.
      define(name, "if((freq > 0) * (sz > 0), if(fe_atlas_active, "
        .. field .. ", " .. original.name .. "), 0)", locals)
      props[key] = name
      local resource = resources[ore]
      local entity = "entity:" .. ore
      if not props[entity .. ":richness"] and not props[entity .. ":probability"] then
        local richness = resource and resource.autoplace and resource.autoplace.richness_expression
        if type(richness) == "string" and richness ~= "" then
          local modifier = id == "stone" and "fe_quarry_yield" or "fe_mining_yield"
          local output = "fe_" .. id .. "_richness"
          local amount = "(" .. richness .. ") * if(fe_atlas_active, " .. modifier .. ", 1)"
          if starter_oil and id == "oil" then
            -- Bypass the random well draw on this one tile. At 100% richness
            -- an unmodified pumpjack starts at 450,000 / 30,000 = 15 units/s.
            define("fe_oil_probability", "if(fe_well_tile, 1, " .. ap.probability_expression .. ")")
            props[entity .. ":probability"] = "fe_oil_probability"
            amount = "if(fe_well_tile, 450000 * var('control:crude-oil:richness'), " .. amount .. ")"
          end
          define(output, amount)
          props[entity .. ":richness"] = output
        end
      end
    end
  end
end
