-- Runtime control: no terrain events and no rewriting of saved world props.
local function format_scale(value)
  return string.format("%.6g", value)
end

local function on_player_created(event)
  local player = game.players[event.player_index]
  if not player then
    return
  end
  local surface = game.surfaces and game.surfaces["nauvis"]
  if not (surface and surface.map_gen_settings) then
    surface = player.surface
  end
  local map_gen = surface and surface.map_gen_settings
  local props = map_gen and map_gen.property_expression_names
  local saved_scale = props and tonumber(props["fe_scale"])
  if not saved_scale then
    return
  end
  local startup = settings and settings.startup
    and settings.startup["f-earth-scale"]
  local requested_scale = startup and startup.value
  if type(requested_scale) ~= "number" then
    return
  end
  if math.abs(saved_scale - requested_scale) <= 1e-9 then
    return
  end

  local state = global
  if state == nil then
    state = {}
    global = state
  end
  state.fe_scale_notice = state.fe_scale_notice or {}
  if state.fe_scale_notice[event.player_index] then
    return
  end
  state.fe_scale_notice[event.player_index] = true
  player.print({
    "f-earth.scale-adjusted",
    format_scale(requested_scale),
    format_scale(saved_scale),
  })
end

script.on_event(defines.events.on_player_created, on_player_created)
