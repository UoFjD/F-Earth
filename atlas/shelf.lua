-- Use the same bent coordinates, table reads and vertices as the
-- signed coast. No new noise calls, event handlers or coastline decision.
local fields = {}
for key, value in pairs(data.raw["noise-expression"].fe_earth_fine.local_expressions) do
  if key ~= "vector_winding" and not key:match("^side") then fields[key] = value end
end
-- Reuse the second longitude warp, cancelling its high-scale attenuation.
-- The target width on the water side ranges from five to ten tiles.
fields.limit = "((7.5+2.5*clamp((fe_bend_u2-fe_bend_u1)*max(1,fe_scale/900)/0.011,-1,1))*1023/fe_scale)^2"
data:extend({{
  type = "noise-expression", name = "fe_shelf",
  expression = "@NEAR@", local_expressions = fields
}})

-- Preserve the deepwater neighbour correction at the land edge. Simply
-- suppressing deepwater there changes the final land mask in the engine.
local deep, plain = data.raw.tile.deepwater, data.raw.tile.water
local shelf = table.deepcopy(deep)
shelf.name = "fe-coastal-water"
shelf.order = "a[water]-b[shelf]"
shelf.localised_name = {"tile-name.water"}
shelf.factoriopedia_alternative = "water"
for _, key in ipairs({"map_color","effect_color","effect_color_secondary","variants","particle_tints"}) do
  shelf[key] = plain[key]
end
shelf.allowed_neighbors = {"water", "deepwater"}
shelf.autoplace.probability_expression =
  "if(fe_atlas_active*(fe_earth_fine<0)*(fe_spawn_dist>185)*fe_shelf, ("
  .. deep.autoplace.probability_expression .. ")+1, -inf)"
data:extend({shelf})
data.raw.planet.nauvis.map_gen_settings.autoplace_settings.tile.settings[shelf.name] = {}
