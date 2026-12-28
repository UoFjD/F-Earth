-- Tell each player where a random start landed, using the generator's result.
-- No random draws, surface writes or persistent state in the runtime stage.
local regions = require("prototypes.generated.starts").regions
local sites = {}
for _, region in ipairs(regions) do
  for _, site in ipairs(region.sites) do sites[#sites+1] = site.id end
end

script.on_event(defines.events.on_player_created, function(event)
  local surface = game.surfaces.nauvis
  if not surface then return end
  local values = surface.calculate_tile_properties(
    {"fe_atlas_active", "fe_requested_scale", "fe_scale", "fe_03_region",
     "fe_start_index", "fe_lon0", "fe_lat0"}, {{0,0}})
  if values.fe_atlas_active[1] == 0 then return end
  local player = game.players[event.player_index]
  local index, area = values.fe_start_index[1], values.fe_03_region[1]
  if index == 0 then
    player.print({"f-earth.random-land", string.format("%.3f", values.fe_lon0[1]),
      string.format("%.3f", values.fe_lat0[1])})
  else
    local region = regions[area]
    local choices = surface.map_gen_settings.property_expression_names
    local key = region and string.format("fe_%02d_%s", area+3, region.id)
    if area == 0 or (region and choices[key] == "fe_random_" .. region.id) then
      player.print({"f-earth.random-location", {"noise-expression.fe_start_" .. sites[index]}})
    end
  end
  local requested, effective = values.fe_requested_scale[1], values.fe_scale[1]
  if math.abs(requested - effective) > 0.001 then
    player.print({"f-earth.scale-adjusted", string.format("%.6g", requested),
      string.format("%.6g", effective)})
  end
end)
