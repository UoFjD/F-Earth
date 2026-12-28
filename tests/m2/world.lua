-- QA only. Preserve one remote chunk each at a coast, inland and on the east edge.
local windows = {{{-5540, -34848}, 3}, {{-5549, -8046}, 5}, {{82202, 0}, 3}}

local function emit(key, value)
  log("FE_PROBE " .. key .. "=" .. tostring(value))
end

local function generate(surface, center, radius)
  surface.request_to_generate_chunks(center, radius)
  surface.force_generate_chunk_requests()
end

script.on_init(function()
  local s = game.surfaces.nauvis
  local p = s.map_gen_settings.property_expression_names
  emit("engine", script.active_mods.base)
  emit("package", script.active_mods["f-earth"])
  emit("expansion", script.active_mods["space-age"] or "off")
  local atlas = settings.startup["f-earth-rivers"] ~= nil
  if atlas then
    local active = s.calculate_tile_properties({"fe_atlas_active"},{{0,0}})
    assert(active.fe_atlas_active[1] == (p.elevation and 0 or 1))
  end
  if p.elevation then
    assert(p.fe_earth_exempt == "1")
    assert(p.starting_resources_lake_mask == "fe_original_lake_mask")
    emit("elevation", p.elevation)
  else
    assert(tonumber(p.fe_earth_exempt or 0) == 0)
    assert(p.fe_base_elevation == "fe_elevation_earth")
    assert(p.fe_base_lake_mask == "fe_starting_lake_mask")
    local points = {{5000, -2000}}
    for _, window in ipairs(windows) do
      points[#points + 1] = window[1]
      generate(s, window[1], 0)
    end
    local v = s.calculate_tile_properties({"elevation", "fe_elevation_earth"}, points)
    for i = 1, #points do assert(v.elevation[i] == v.fe_elevation_earth[i]) end
    assert(v.elevation[#points] == -50)
    emit("elevation", p.fe_base_elevation)
    if script.active_mods["space-age"] then
      for _, name in ipairs({"vulcanus", "fulgora", "gleba", "aquilo"}) do
        local other = game.planets[name].create_surface()
        local props = other.map_gen_settings.property_expression_names or {}
        assert(not props.fe_base_elevation and not props.fe_scale)
        if atlas then
          assert(not props.fe_atlas_on and not props.fe_ores_on and not props.fe_climate_on)
          assert(not props.fe_ridges_on and not props.fe_rivers_on)
        end
        generate(other, {0, 0}, 1)
        emit(name, other.get_tile(0, 0).name)
      end
    end
  end
  emit("done", 1)
end)

-- Load the same unmodified save twice. Check both sides of the old/new joins,
-- including coordinates, every tile name and sorted resource positions/amounts.
script.on_event(defines.events.on_tick, function(event)
  if event.tick ~= 10 then return end
  emit("loaded_version", script.active_mods["f-earth"])
  local s = game.surfaces.nauvis
  local props = s.map_gen_settings.property_expression_names
  for key, value in pairs(props) do
    if key:sub(1, 3) == "fe_" then emit(key, value) end
  end
  for _, key in ipairs({"spawn-preset", "scale", "cut-mode", "boundary-tile"}) do
    emit("startup_" .. key, settings.startup["f-earth-" .. key].value)
  end
  if settings.startup["f-earth-rivers"] ~= nil then
    for _, key in ipairs({"rivers", "canals", "river-fords", "climate", "mountains", "resources"}) do
      emit("startup_" .. key, settings.startup["f-earth-" .. key].value)
    end
  end
  local lines, resources = {}, {}
  local before, after, joins = 0, 0, 0
  for _, window in ipairs(windows) do
    local center, r = window[1], window[2]
    local a, b = math.floor(center[1] / 32), math.floor(center[2] / 32)
    local old = {}
    for y = b - r, b + r do
      old[y] = {}
      for x = a - r, a + r do
        old[y][x] = s.is_chunk_generated({x, y})
        if old[y][x] then before = before + 1 end
      end
    end
    assert(old[b][a], "missing saved chunk")
    generate(s, center, r)
    for y = b - r, b + r do
      for x = a - r, a + r do
        assert(s.is_chunk_generated({x, y}))
        after = after + 1
        if x > a - r and old[y][x-1] ~= old[y][x] then joins = joins + 1 end
        if y > b - r and old[y-1][x] ~= old[y][x] then joins = joins + 1 end
        lines[#lines + 1] = x .. "," .. y .. "," .. (old[y][x] and "1" or "0")
        for j = y * 32, y * 32 + 31 do
          local row = {}
          for i = x * 32, x * 32 + 31 do
            local name = s.get_tile(i, j).name
            assert((i >= 82202) == (name == "out-of-map"), "east boundary drift")
            row[#row + 1] = name
          end
          lines[#lines + 1] = table.concat(row, ",")
        end
      end
    end
    local x0, y0 = (a - r) * 32, (b - r) * 32
    local x1, y1 = (a + r + 1) * 32, (b + r + 1) * 32
    local area = {{x0, y0}, {x1, y1}}
    for _, e in pairs(s.find_entities_filtered{area = area, type = "resource"}) do
      local p = e.position
      if x0 <= p.x and p.x < x1 and y0 <= p.y and p.y < y1 then
        resources[#resources + 1] = table.concat({e.name, p.x, p.y, e.amount}, ",")
      end
    end
  end
  table.sort(resources)
  helpers.write_file("terrain.txt", table.concat(lines, "\n"), false)
  helpers.write_file("resources.txt", table.concat(resources, "\n"), false)
  emit("resources", #resources)
  emit("old_chunks", before)
  emit("new_chunks", after - before)
  emit("adjacent_old_new_edges", joins)
  emit("done", 1)
end)
