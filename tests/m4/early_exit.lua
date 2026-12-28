-- Cost experiment only. No writes to tiles or entities. Both cases count
-- incoming chunks. Deferred asks for the whole bank, indexed only for
-- warped coordinates and evaluates nearby segments locally.
local input = require("thermal_input")
local rows, points = input.rows, {}
local active, total, hits, cooled = false, 0, 0, 0
for i=1,1024 do points[i] = {0,0} end

local nearby = {}
local function choose(position)
  local row = rows[position.y]
  if not row then return 0 end
  local n = 0
  for i=1,#row,3 do
    if position.x < row[i] then break end
    if position.x <= row[i+1] then
      n = n+1
      nearby[n] = input.segments[row[i+2]]
    end
  end
  return n
end

local function local_bank(s, n)
  local w = s.calculate_tile_properties({"fe_ridge_x","fe_ridge_y"},points)
  local xs,ys,sqrt = w.fe_ridge_x,w.fe_ridge_y,math.sqrt
  local max,min = math.max,math.min
  for k=1,1024 do
    local best = -0.28
    for j=1,n do
      local arc = nearby[j]
      local x,y = xs[k]-arc[1],ys[k]-arc[2]
      local t = min(1,max(0,(x*arc[3]+y*arc[4])*arc[5]))
      local dx,dy = x-arc[3]*t,y-arc[4]*t
      best = max(best,arc[6]-sqrt(dx*dx+dy*dy))
    end
    if best > -0.28 then cooled = cooled+1 end
  end
end

script.on_event(defines.events.on_chunk_generated, function(e)
  if not active or e.surface.name ~= "nauvis" then return end
  total = total+1
  local n = choose(e.position)
  if n==0 then return end
  hits = hits+1
  if input.mode=="native" then return end
  local pos = e.area.left_top
  for i=0,1023 do
    local p = points[i+1]
    p[1],p[2] = pos.x+i%32, pos.y+math.floor(i/32)
  end
  if input.mode=="indexed" then return local_bank(e.surface,n) end
  local bank = e.surface.calculate_tile_properties({"fe_snow_bank"},points).fe_snow_bank
  assert(#bank==1024)
  for _,v in ipairs(bank) do
    if v > -0.28*270 then cooled = cooled+1 end
  end
end)

script.on_event(defines.events.on_tick, function(e)
  local i = e.tick - 9
  if i<1 or i>#input.sites+1 then return end
  local s = game.surfaces.nauvis
  if i==1 then
    local p = s.calculate_tile_properties({"fe_lon0","fe_lat0","fe_scale"},{{0,0}})
    assert(s.map_gen_settings.seed==42 and math.abs(p.fe_lon0[1]+0.45)<0.00001
      and p.fe_lat0[1]==51.5 and p.fe_scale[1]==270)
    assert(script.active_mods["alien-biomes"]=="0.8.1")
    active = true
    log("THERMAL_START")
  else
    log("THERMAL_BATCH "..helpers.table_to_json({total=total,hits=hits,cooled=cooled}))
    total,hits,cooled=0,0,0
  end
  local site = input.sites[i]
  if not site then active=false return end
  s.request_to_generate_chunks({(site[1]+0.45)*270,(51.5-site[2])*270},4)
  s.force_generate_chunk_requests()
end)
