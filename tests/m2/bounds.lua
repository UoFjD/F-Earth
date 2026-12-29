-- Boundary QA probe for remote samples around four sides and four corners.
local function emit(key, value)
  log("FE_PROBE " .. key .. "=" .. tostring(value))
end

local function int_prop(props, key)
  local value = tonumber(props[key])
  if not value then return nil end
  return math.floor(value + 0.5)
end

local function sample()
  local surface = game.surfaces and game.surfaces["nauvis"]
  local active = script.active_mods or {}
  local props = surface and surface.map_gen_settings
      and surface.map_gen_settings.property_expression_names or {}
  local errors, context = 0, ""
  local function fail(message)
    errors = errors + 1
    if context == "" then context = message end
  end
  emit("engine_version", tostring(active["base"] or ""))
  local fearth_version = tostring(active["f-earth"] or "")
  emit("fearth_version", fearth_version)
  local space_age = (active["space-age"] ~= nil
      and active["quality"] ~= nil
      and active["elevated-rails"] ~= nil) and 1 or 0
  emit("space_age", space_age)

  local prop_keys = {
    "fe_lon0", "fe_lat0", "fe_scale", "fe_requested_scale",
    "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
    "fe_oom_enabled",
  }
  local native = props.fe_atlas_active and not props.fe_scale
  if native then
    if props.fe_atlas_active ~= "fe_atlas_nauvis" then fail("atlas_property") end
    prop_keys[#prop_keys+1] = "fe_atlas_active"
    local values = surface.calculate_tile_properties(prop_keys, {{0,0}})
    props = {}
    for _, key in ipairs(prop_keys) do props[key] = values[key][1] end
    if tonumber(props["fe_atlas_active"]) ~= 1 then fail("atlas_inactive") end
  else
    prop_keys[#prop_keys+1] = "fe_use_oom"
    prop_keys[#prop_keys+1] = "fe_spawn_assist"
  end
  for _, key in ipairs(prop_keys) do
    local value = props[key]
    if value == nil then
      fail("missing_prop:" .. key)
      value = "nan"
    end
    emit(key, value)
  end
  local xmin = int_prop(props, "fe_xmin")
  local xmax = int_prop(props, "fe_xmax")
  local ymin = int_prop(props, "fe_ymin")
  local ymax = int_prop(props, "fe_ymax")
  if not surface or not (xmin and xmax and ymin and ymax)
      or xmax <= xmin or ymax <= ymin then
    fail("invalid_bounds")
    emit("points", 0); emit("inside", 0); emit("outside", 0)
    emit("errors", errors); emit("error_context", context)
    emit("done", 1)
    return
  end
  emit("sample_xmin", xmin); emit("sample_xmax", xmax)
  emit("sample_ymin", ymin); emit("sample_ymax", ymax)
  local mx = math.floor((xmin + xmax - 1) / 2)
  local my = math.floor((ymin + ymax - 1) / 2)
  local endpoints = {
    {xmin, my}, {xmax - 1, my}, {mx, ymin}, {mx, ymax - 1},
    {xmin, ymin}, {xmax - 1, ymin}, {xmin, ymax - 1}, {xmax - 1, ymax - 1},
  }

  local samples, chunks, seen_chunks = {}, {}, {}
  for _, endpoint in ipairs(endpoints) do
    for dx = -2, 2 do
      for dy = -2, 2 do
        local x, y = endpoint[1] + dx, endpoint[2] + dy
        samples[#samples + 1] = {x, y}
        local cx, cy = math.floor(x / 32), math.floor(y / 32)
        local key = cx .. "," .. cy
        if not seen_chunks[key] then
          seen_chunks[key] = true
          chunks[#chunks + 1] = {cx, cy}
        end
      end
    end
  end
  for _, chunk in ipairs(chunks) do
    surface.request_to_generate_chunks({chunk[1] * 32, chunk[2] * 32}, 0)
  end
  surface.force_generate_chunk_requests()
  for _, chunk in ipairs(chunks) do
    if not surface.is_chunk_generated({chunk[1], chunk[2]}) then
      fail("chunk_not_generated:" .. chunk[1] .. "," .. chunk[2])
    end
  end

  local use_oom = native and 1 or tonumber(props["fe_use_oom"]) or 0
  local oom_enabled = tonumber(props["fe_oom_enabled"]) or -1
  if ((use_oom > 0.5) and 1 or 0) ~= ((oom_enabled > 0.5) and 1 or 0) then
    fail("oom_mode_mismatch")
  end
  local points, inside, outside = 0, 0, 0
  for _, point in ipairs(samples) do
    points = points + 1
    local x, y = point[1], point[2]
    local tile = surface.get_tile(x, y)
    local is_inside = (x >= xmin and x < xmax and y >= ymin and y < ymax)
    if is_inside then
      inside = inside + 1
      if tile.name == "out-of-map" then
        fail("inside_out_of_map@" .. x .. "," .. y)
      end
    else
      outside = outside + 1
      local want = use_oom > 0.5 and "out-of-map" or "deepwater"
      if tile.name ~= want then
        fail("outside_tile@" .. x .. "," .. y .. "=" .. tile.name)
      end
    end
  end
  emit("points", points); emit("inside", inside); emit("outside", outside)

  local seen_entities = {}
  for _, chunk in ipairs(chunks) do
    local x0, y0 = chunk[1] * 32, chunk[2] * 32
    local entities = surface.find_entities_filtered({
      area = {{x0, y0}, {x0 + 32, y0 + 32}},
    })
    for _, entity in ipairs(entities) do
      local pos = entity.position
      local outside_bounds = (pos.x < xmin or pos.x >= xmax
          or pos.y < ymin or pos.y >= ymax)
      if outside_bounds and entity.name ~= "fish" and entity.type ~= "fish" then
        local key = entity.unit_number or
            (entity.name .. ":" .. tostring(pos.x) .. ":" .. tostring(pos.y))
        if not seen_entities[key] then
          seen_entities[key] = true
          fail("outside_entity:" .. entity.name .. "@"
              .. string.format("%.1f,%.1f", pos.x, pos.y))
        end
      end
    end
  end
  emit("errors", errors)
  emit("error_context", context)
  emit("done", 1)
end

script.on_event(defines.events.on_tick, function(event)
  if event.tick == 10 then sample() end
end)
