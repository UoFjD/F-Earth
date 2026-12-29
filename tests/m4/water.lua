-- Test-only remote tile capture. No part of this script enters a released mod.
local windows = require("windows")
local directions = {{0,-1,defines.direction.north},{1,0,defines.direction.east},
                    {0,1,defines.direction.south},{-1,0,defines.direction.west}}
-- Find the closest *wet* tile to a geographic observation in the actual
-- distorted coordinate frame. The search includes the full coast warp.
local function locate(s,w,rows,point)
  local x = math.floor(((point[1]+30)%360-30-147.33)*w.scale)
  local y = math.floor((-42.88-point[2])*w.scale)
  local radius = math.ceil(.037*w.scale)+2
  local wet = {}
  for b=math.max(y-radius,w.y),math.min(y+radius,w.y+w.h-1) do
    for a=math.max(x-radius,w.x),math.min(x+radius,w.x+w.w-1) do
      if rows[b-w.y+1]:byte(a-w.x+1)>48 then wet[#wet+1]={a,b} end
    end
  end
  local best = {x=-1,y=-1,error=1e6}
  if #wet == 0 then return best end
  local props = s.calculate_tile_properties({"fe_bend_fe_lon","fe_bend_fe_lat"},wet)
  for i,t in ipairs(wet) do
    local dx,dy = props.fe_bend_fe_lon[i]-point[1],props.fe_bend_fe_lat[i]-point[2]
    local d = math.sqrt(dx*dx+dy*dy)*w.scale
    if d<best.error then best={x=t[1]-w.x,y=t[2]-w.y,error=d} end
  end
  return best
end

script.on_event(defines.events.on_tick, function(event)
  local w = windows[event.tick - 9]
  if not w then return end
  local s = game.surfaces.nauvis
  local props = s.map_gen_settings.property_expression_names
  local values = s.calculate_tile_properties(
    {"fe_scale", "fe_lon0", "fe_lat0", "fe_atlas_active"}, {{0, 0}})
  local scale, lon0, lat0 = values.fe_scale[1], values.fe_lon0[1], values.fe_lat0[1]
  assert(values.fe_atlas_active[1] == 1)
  assert(math.abs(scale-w.scale)<1e-5 and s.map_gen_settings.seed == w.seed)
  assert(props.fe_atlas_active=="fe_atlas_nauvis")
  assert(math.abs(lon0-147.33)<1e-5 and math.abs(lat0+42.88)<1e-5)
  for y = math.floor(w.y/32)*32, w.y+w.h-1, 32 do
    for x = math.floor(w.x/32)*32, w.x+w.w-1, 32 do
      s.request_to_generate_chunks({x,y},0)
    end
  end
  s.force_generate_chunk_requests()
  local rows, pumped = {}, false
  for y = w.y, w.y+w.h-1 do
    local row = {}
    for x = w.x, w.x+w.w-1 do
      local t = s.get_tile(x,y)
      assert(t.name ~= "out-of-map")
      local shallow = t.name == "water-shallow"
      local code
      if w.shelf then
        if t.name == "fe-coastal-water" then
          assert(t.prototype.fluid and t.prototype.fluid.name == "water")
        end
        if shallow then
          code = 3
        elseif t.name == "deepwater" then
          code = 2
        elseif t.name == "water" or t.name == "fe-coastal-water" then
          code = 1
        elseif t.prototype.fluid then
          error("unexpected fluid tile: " .. t.name)
        else
          code = 0
        end
      else
        code = t.prototype.fluid and 1 or 0
      end
      if shallow then
        assert(t.prototype.fluid and t.prototype.fluid.name == "water")
        local pos = {x+0.5,y+0.5}
        local foot = s.can_place_entity{name="character",position=pos,force="player"}
        local car = s.can_place_entity{name="car",position=pos,force="player"}
        if not w.shelf then
          code = 2 + (foot and 1 or 0) + (car and 2 or 0)
        end
        if not pumped then
          for _,d in ipairs(directions) do
            local a,b = x-d[1], y-d[2]
            if not s.get_tile(a,b).prototype.fluid and s.can_place_entity{
                name="offshore-pump",position={a+0.5,b+0.5},direction=d[3],force="player"} then
              pumped = true
              break
            end
          end
        end
      end
      row[#row+1] = string.char(48+code)
    end
    rows[#rows+1] = table.concat(row)
  end
  local near = {}
  for i,q in ipairs(w.targets or {}) do near[i] = locate(s,w,rows,q) end
  helpers.write_file(w.key..".txt",table.concat(rows),false)
  helpers.write_file(w.key..".json",helpers.table_to_json{
    near=w.targets and near or nil,pump_placeable=pumped,expansion=script.active_mods["space-age"] or "off",
    base=script.active_mods.base,version=script.active_mods["f-earth"],
    ["alien-biomes"]=script.active_mods["alien-biomes"],
    ["alien-biomes-graphics"]=script.active_mods["alien-biomes-graphics"]},false)
end)
