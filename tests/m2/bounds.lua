-- Standalone QA probe for vector package boundary behavior at remote samples.
local function emit(key, value)
  log("FE_BOUNDS " .. key .. "=" .. tostring(value))
end

local function integer_prop(props, key)
  local value = tonumber(props[key])
  if not value then
    return nil
  end
  return math.floor(value + 0.5)
end

local function sample()
  local surface = game.surfaces and game.surfaces["nauvis"]
  if not surface then
    emit("fatal", "missing_nauvis")
    emit("errors", 1)
    emit("done", 1)
    return
  end
  local props = surface.map_gen_settings.property_expression_names or {}
  local prop_keys = {
    "fe_lon0", "fe_lat0", "fe_scale", "fe_xmin", "fe_xmax",
    "fe_ymin", "fe_ymax", "fe_use_oom", "fe_oom_enabled",
    "fe_requested_scale",
  }
  local missing_props = 0
  for _, key in ipairs(prop_keys) do
    local value = props[key]
    if value == nil then
      missing_props = missing_props + 1
      value = "<nil>"
    end
    emit(key, value)
  end
  emit("missing_props", missing_props)

  local xmin = integer_prop(props, "fe_xmin")
  local xmax = integer_prop(props, "fe_xmax")
  local ymin = integer_prop(props, "fe_ymin")
  local ymax = integer_prop(props, "fe_ymax")
  local bounds_errors = 0
  if not (xmin and xmax and ymin and ymax)
      or xmax <= xmin or ymax <= ymin then
    bounds_errors = 1
    emit("bounds_errors", bounds_errors)
    emit("points", 0)
    emit("errors", 1)
    emit("done", 1)
    return
  end
  emit("bounds_errors", 0)
  emit("sample_xmin", xmin)
  emit("sample_xmax", xmax)
  emit("sample_ymin", ymin)
  emit("sample_ymax", ymax)

  local mid_x = math.floor((xmin + xmax - 1) / 2)
  local mid_y = math.floor((ymin + ymax - 1) / 2)
  local endpoints = {
    {name = "left", x = xmin, y = mid_y},
    {name = "right", x = xmax - 1, y = mid_y},
    {name = "top", x = mid_x, y = ymin},
    {name = "bottom", x = mid_x, y = ymax - 1},
    {name = "top_left", x = xmin, y = ymin},
    {name = "top_right", x = xmax - 1, y = ymin},
    {name = "bottom_left", x = xmin, y = ymax - 1},
    {name = "bottom_right", x = xmax - 1, y = ymax - 1},
  }
  emit("endpoint_count", #endpoints)

  local samples = {}
  for _, endpoint in ipairs(endpoints) do
    for dx = -2, 2 do
      for dy = -2, 2 do
        local x, y = endpoint.x + dx, endpoint.y + dy
        samples[#samples + 1] = {x = x, y = y}
        surface.request_to_generate_chunks({x, y}, 0)
      end
    end
  end
  surface.force_generate_chunk_requests()
  local chunk_errors = 0
  for _, point in ipairs(samples) do
    local cx = math.floor(point.x / 32)
    local cy = math.floor(point.y / 32)
    if not surface.is_chunk_generated({cx, cy}) then
      chunk_errors = chunk_errors + 1
    end
  end
  emit("chunk_errors", chunk_errors)

  local use_oom = tonumber(props["fe_use_oom"]) or 0
  local oom_enabled = tonumber(props["fe_oom_enabled"]) or -1
  local expected_mode = (use_oom > 0.5) and 1 or 0
  local enabled_mode = (oom_enabled > 0.5) and 1 or 0
  local property_errors = 0
  if expected_mode ~= enabled_mode then
    property_errors = property_errors + 1
  end
  if math.abs(use_oom - expected_mode) > 0.5
      or math.abs(oom_enabled - enabled_mode) > 0.5 then
    property_errors = property_errors + 1
  end
  emit("property_errors", property_errors)

  local points, inside_points, outside_points = 0, 0, 0
  local inside_errors, outside_errors = 0, 0
  local first_error = ""
  local function note(message)
    if first_error == "" then
      first_error = message
    end
  end
  for _, point in ipairs(samples) do
    points = points + 1
    local tile = surface.get_tile(point.x, point.y)
    local name = tile.name
    local inside = (point.x >= xmin and point.x < xmax
        and point.y >= ymin and point.y < ymax)
    if inside then
      inside_points = inside_points + 1
      if name == "out-of-map" then
        inside_errors = inside_errors + 1
        note("inside_oom@" .. point.x .. "," .. point.y)
      end
    else
      outside_points = outside_points + 1
      if use_oom > 0.5 then
        if name ~= "out-of-map" then
          outside_errors = outside_errors + 1
          note("outside_not_out_of_map@" .. point.x .. "," .. point.y
              .. "=" .. name)
        end
      elseif name ~= "deepwater" then
        outside_errors = outside_errors + 1
        note("outside_not_deepwater@" .. point.x .. "," .. point.y
            .. "=" .. name)
      end
    end
  end
  emit("points", points)
  emit("inside_points", inside_points)
  emit("outside_points", outside_points)
  emit("inside_errors", inside_errors)
  emit("outside_errors", outside_errors)

  -- Reject sampled outside land entities in generated sample chunk areas.
  local entity_errors = 0
  local seen = {}
  local examples = {}
  for _, endpoint in ipairs(endpoints) do
    local min_cx, min_cy = math.huge, math.huge
    local max_cx, max_cy = -math.huge, -math.huge
    for dx = -2, 2 do
      for dy = -2, 2 do
        local cx = math.floor((endpoint.x + dx) / 32)
        local cy = math.floor((endpoint.y + dy) / 32)
        if cx < min_cx then min_cx = cx end
        if cx > max_cx then max_cx = cx end
        if cy < min_cy then min_cy = cy end
        if cy > max_cy then max_cy = cy end
      end
    end
    local area = {
      {min_cx * 32, min_cy * 32},
      {(max_cx + 1) * 32, (max_cy + 1) * 32},
    }
    local entities = surface.find_entities_filtered({area = area})
    for _, entity in ipairs(entities) do
      local position = entity.position
      local x, y = position.x, position.y
      local outside = (x < xmin or x >= xmax or y < ymin or y >= ymax)
      if outside and entity.name ~= "fish" and entity.type ~= "fish" then
        local key = entity.unit_number
        if key == nil then
          key = entity.name .. ":" .. tostring(x) .. ":" .. tostring(y)
        end
        if not seen[key] then
          seen[key] = true
          entity_errors = entity_errors + 1
          if #examples < 4 then
            examples[#examples + 1] = entity.name .. "@"
                .. string.format("%.1f,%.1f", x, y)
          end
        end
      end
    end
  end
  emit("entity_errors", entity_errors)
  emit("unexpected_outside_entities", entity_errors)
  emit("entity_examples", table.concat(examples, ";"))

  local errors = bounds_errors + chunk_errors + inside_errors + outside_errors
      + property_errors + entity_errors + missing_props
  emit("errors", errors)
  if first_error ~= "" then
    emit("first_error", first_error)
  end
  emit("done", 1)
end

script.on_event(defines.events.on_tick, function(event)
  if event.tick == 10 then
    sample()
  end
end)
