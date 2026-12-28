local function emit(key, value)
  log("FE_PROBE " .. key .. "=" .. tostring(value))
end

local function integer_value(props, key)
  local value = tonumber(props[key])
  if not value then
    return 0
  end
  return math.floor(value + 0.5)
end

script.on_event(defines.events.on_tick, function(event)
  if event.tick ~= 10 then
    return
  end
  local surface = game.surfaces and game.surfaces["nauvis"]
  if not surface then
    emit("fatal", "missing_nauvis")
    return
  end
  local props = surface.map_gen_settings.property_expression_names or {}
  local keys = {
    "fe_lon0", "fe_lat0", "fe_scale", "fe_xmin", "fe_xmax",
    "fe_ymin", "fe_ymax", "fe_use_oom", "fe_spawn_assist",
    "fe_canals_on", "fe_fords_on", "fe_requested_scale", "fe_oom_enabled",
  }
  local missing = 0
  for _, key in ipairs(keys) do
    local value = props[key]
    if value == nil then
      missing = missing + 1
      value = "<nil>"
    end
    emit(key, value)
  end
  emit("missing_props", missing)

  local xmin = integer_value(props, "fe_xmin")
  local xmax = integer_value(props, "fe_xmax")
  local ymin = integer_value(props, "fe_ymin")
  local ymax = integer_value(props, "fe_ymax")
  local use_oom = (tonumber(props["fe_use_oom"]) or 0)

  local edge_points = {
    {key = "left_in", x = xmin, y = 0, outside = false},
    {key = "left_out", x = xmin - 1, y = 0, outside = true},
    {key = "right_in", x = xmax - 1, y = 0, outside = false},
    {key = "right_out", x = xmax, y = 0, outside = true},
    {key = "top_in", x = 0, y = ymin, outside = false},
    {key = "top_out", x = 0, y = ymin - 1, outside = true},
    {key = "bottom_in", x = 0, y = ymax - 1, outside = false},
    {key = "bottom_out", x = 0, y = ymax, outside = true},
  }

  surface.request_to_generate_chunks({x = 0, y = 0}, 5)
  for _, point in ipairs(edge_points) do
    surface.request_to_generate_chunks({x = point.x, y = point.y}, 0)
  end
  surface.force_generate_chunk_requests()

  local edge_errors = 0
  for _, point in ipairs(edge_points) do
    local tile = surface.get_tile(point.x, point.y)
    local name = tile.name
    local oom = (name == "out-of-map") and 1 or 0
    local water = tile.collides_with("water_tile") and 1 or 0
    emit("edge_" .. point.key .. "_tile", name)
    emit("edge_" .. point.key .. "_oom", oom)
    emit("edge_" .. point.key .. "_water", water)
    if point.outside then
      if use_oom > 0.5 then
        if oom ~= 1 then
          edge_errors = edge_errors + 1
        end
      elseif oom ~= 0 or water ~= 1 then
        edge_errors = edge_errors + 1
      end
    elseif oom ~= 0 then
      edge_errors = edge_errors + 1
    end
  end
  emit("edge_errors", edge_errors)

  local core_bad = 0
  for dx = -32, 32 do
    for dy = -32, 32 do
      if dx * dx + dy * dy <= 32 * 32 then
        if surface.get_tile(dx, dy).collides_with("water_tile") then
          core_bad = core_bad + 1
        end
      end
    end
  end
  emit("core_bad", core_bad)

  local water_near = 0
  for dx = -60, 60 do
    for dy = -60, 60 do
      if dx * dx + dy * dy <= 60 * 60 then
        if surface.get_tile(dx, dy).collides_with("water_tile") then
          water_near = water_near + 1
        end
      end
    end
  end
  emit("water_near", water_near)

  local ore_names = {"iron-ore", "copper-ore", "coal", "stone"}
  local ores = {}
  for _, name in ipairs(ore_names) do
    ores[name] = 0
  end
  local entities = surface.find_entities_filtered({
    area = {{-150, -150}, {150, 150}},
    type = "resource",
  })
  for _, entity in ipairs(entities or {}) do
    local name = entity.name
    if ores[name] ~= nil then
      ores[name] = ores[name] + (entity.amount or 0)
    end
  end
  emit("iron_ore_amount", string.format("%.0f", ores["iron-ore"]))
  emit("copper_ore_amount", string.format("%.0f", ores["copper-ore"]))
  emit("coal_amount", string.format("%.0f", ores["coal"]))
  emit("stone_amount", string.format("%.0f", ores["stone"]))
  emit("done", 1)
end)
