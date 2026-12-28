-- Fixed seed, 450 tiles/degree, origin near Hobart. Same coordinates for controls.
local sites = {{151.2,-33.86},{139.76,35.68},{106.83,-6.1},{-82.37,23.12},
               {135,-25},{-150,-20},{130.4,33.6},{18.9,69.7}}
local before
local function count(s)
  local n = 0
  for _ in s.get_chunks() do n = n + 1 end
  return n
end
script.on_event(defines.events.on_tick, function(e)
  local i = e.tick - 9
  if i < 1 or i > #sites+1 then return end
  local s = game.surfaces.nauvis
  if i == 1 then
    before = count(s)
    log("GEO_START")
  else
    log("GEO_BATCH " .. (i-1))
  end
  if i <= #sites then
    local p = sites[i]
    s.request_to_generate_chunks({(p[1]-147.33)*450,(-42.88-p[2])*450}, 4)
    s.force_generate_chunk_requests()
  else
    log("GEO_COUNT " .. (count(s)-before))
  end
end)
