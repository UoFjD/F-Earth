local mode = require("mode")
local calls = 0
local function wave(y)
  return math.abs(y % 128 - 64) * 0.5 - 16
end

local function coastline(y)
  return 8192 + wave(y) + math.abs(y % 32 - 16) - 8
end

if mode == "hybrid" then
  script.on_event(defines.events.on_chunk_generated, function(event)
    local s = event.surface
    local p = event.area.left_top
    if s.name ~= "nauvis" or p.x < 8160 or p.x >= 8224 then return end
    local changes = {}
    calls = calls + 1
    for y = p.y, p.y + 31 do
      for x = p.x, p.x + 31 do
        local land = x + 0.5 < coastline(y + 0.5)
        local water = s.get_tile(x, y).collides_with("water_tile")
        if land == water then
          changes[#changes+1] = {name=land and "grass-1" or "water", position={x,y}}
        end
      end
    end
    if #changes > 0 then s.set_tiles(changes, true) end
  end)
end

-- Tick driver belongs only to the benchmark harness.
local before
script.on_event(defines.events.on_tick, function(event)
  local tick = event.tick
  if tick < 10 or tick > 15 then return end
  local s = game.surfaces.nauvis
  local function count()
    local n = 0
    for p in s.get_chunks() do
      if math.abs(p.x - 256) <= 8 then n = n + 1 end
    end
    return n
  end
  if tick == 10 then
    before = count()
    log("FE_BEGIN")
  end
  if tick > 10 and tick <= 14 then log("FE_BATCH " .. (tick - 10)) end
  if tick < 14 then
    local i = tick - 9
    s.request_to_generate_chunks({8192, i * 512}, 4)
    s.force_generate_chunk_requests()
    return
  end
  if tick == 14 then
    log("FE_END chunks=" .. (count() - before))
    return
  end
  if mode == "base" then return end
  log("FE_CALLS " .. calls)
  local errors, total = 0, 0
  for i = 1, 4 do
    for y = i * 512 - 96, i * 512 + 95 do
      for x = 8160, 8223 do
        local land = x + 0.5 < coastline(y + 0.5)
        if land == s.get_tile(x, y).collides_with("water_tile") then errors = errors + 1 end
        total = total + 1
      end
    end
  end
  log("FE_CHECK errors=" .. errors .. " total=" .. total)
end)
