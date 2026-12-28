-- Runtime control: no terrain events and no rewriting of saved world props.
local fallback_state = {}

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
  if not props then
    return
  end
  local exempt = tonumber(props["fe_earth_exempt"]) or 0
  if exempt > 0.5 then
    return
  end
  local saved_scale = tonumber(props["fe_scale"])
  local requested_scale = tonumber(props["fe_requested_scale"])
  if not saved_scale or not requested_scale then
    return
  end
  if math.abs(saved_scale - requested_scale) <= 1e-9 then
    return
  end

  local state = storage
  if state == nil then
    state = fallback_state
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
