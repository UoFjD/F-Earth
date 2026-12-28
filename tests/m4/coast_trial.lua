-- QA only, fixed to the temporary London 270 benchmark. Never installed.
-- The harness prepends a local index for repaired cases only.
local capture = require("mode").capture
local counts
local function reset()
  counts = {chunks=0, visits=0, candidates=0, land=0, sea=0, write=0, wet_check=0}
end

-- Each entry starts with sign and bounds, then five numbers per ray crossing.
local function action(u, v)
  local bin = index[math.floor(v*4)*4096 + math.floor(u*4)]
  if not bin then return 0 end
  for _, patch in ipairs(bin) do
    if u >= patch[2] and u <= patch[4] and v >= patch[3] and v <= patch[5] then
      local inside = false
      for k = 6, #patch, 5 do
        if v >= patch[k] and v < patch[k+1]
            and u < patch[k+2] + (v-patch[k+3])*patch[k+4] then
          inside = not inside
        end
      end
      if inside then return patch[1] end
    end
  end
  return 0
end

local function collect(x, y)
  local lon, lat = x/270 - 0.45, 51.5 - y/270
  local margin = 0.037 -- four warp amplitudes plus float rounding
  local left, right = lon-margin, lon+31/270+margin
  local bottom, top = lat-31/270-margin, lat+margin
  local pts, done = {}, {}
  for row = math.floor(bottom*4), math.floor(top*4) do
    for col = math.floor(left*4), math.floor(right*4) do
      local bin = index[row*4096+col]
      if bin then
        for _, box in ipairs(bin) do
          if box[2] <= right and box[3] <= top and box[4] >= left
              and box[5] >= bottom and not done[box] then
            done[box] = true
            local minx = math.max(0, math.floor((box[2]-margin-lon)*270))
            local maxx = math.min(31, math.ceil((box[4]+margin-lon)*270))
            local miny = math.max(0, math.floor((lat-box[5]-margin)*270))
            local maxy = math.min(31, math.ceil((lat-box[3]+margin)*270))
            for j = miny, maxy do
              for i = minx, maxx do
                local key = j*32+i
                if not done[key] then
                  done[key] = true
                  pts[#pts+1] = {i+x,j+y}
                end
              end
            end
            if #pts == 1024 then return pts end
          end
        end
      end
    end
  end
  return pts
end

local function coast(e)
  if not counts or e.surface.name ~= "nauvis" then return end
  counts.chunks = counts.chunks + 1
  local pos, s = e.area.left_top, e.surface
  local x, y = pos.x, pos.y
  local pts = collect(x, y)
  if #pts == 0 then return end
  counts.visits = counts.visits + 1
  counts.candidates = counts.candidates + #pts
  local w = s.calculate_tile_properties({"fe_bend_fe_lon","fe_bend_fe_lat"}, pts)
  local add, changes = {}, {}
  for i, p in ipairs(pts) do
    local side = action(w.fe_bend_fe_lon[i], w.fe_bend_fe_lat[i])
    if side ~= 0 then
      local tile = s.get_tile(p[1], p[2])
      if side < 0 and not tile.prototype.fluid then
        changes[#changes+1] = {position=p, name="deepwater"}
        counts.sea = counts.sea + 1
      elseif side > 0 and tile.prototype.fluid then
        add[#add+1] = p
      end
    end
  end
  if #add > 0 then
    counts.wet_check = counts.wet_check + #add
    local cut = s.calculate_tile_properties({"fe_water_cut"}, add).fe_water_cut
    local ground
    for i, p in ipairs(add) do
      if cut[i] > 0 then
        -- Cheap approximation. No re-creation of trees, resources or enemies.
        if not ground then
          for j = 0, 1023 do
            local m = s.get_tile(x+j%32, y+math.floor(j/32))
            if not m.prototype.fluid and m.name ~= "out-of-map" then
              ground = m.name
              break
            end
          end
          ground = ground or (script.active_mods["alien-biomes"] and "mineral-tan-sand-1" or "sand-1")
        end
        changes[#changes+1] = {position=p, name=ground}
        counts.land = counts.land + 1
      end
    end
  end
  if #changes > 0 then
    counts.write = counts.write + 1
    s.set_tiles(changes, true, true, true, false)
  end
end
if index then script.on_event(defines.events.on_chunk_generated, coast) end

local function report(s, sites)
  log("BAND "..helpers.table_to_json(counts))
  counts = nil
  if not capture then return end
  for n, site in ipairs(sites) do
    local x = 32*math.floor((site[1]+0.45)*270/32)-128
    local y = 32*math.floor((51.5-site[2])*270/32)-128
    local area = {{x,y},{x+288,y+288}}
    local rows = {}
    for j = y, y+287 do
      local line = {}
      for i = x, x+287 do
        local tile = s.get_tile(i,j)
        line[#line+1] = (tile.prototype.fluid and "1" or "0")..tile.name
      end
      rows[#rows+1] = table.concat(line, ",")
    end
    helpers.write_file("area"..n..".txt", table.concat(rows, "\n"), false)
    local list = {}
    local types = {"tree","resource","cliff","unit-spawner","simple-entity"}
    for _, v in pairs(s.find_entities_filtered{area=area, type=types}) do
      local p = v.position
      if p.x >= x and p.x < x+288 and p.y >= y and p.y < y+288 then
        list[#list+1] = table.concat({v.type, v.name, p.x, p.y, v.type=="resource" and v.amount or 0}, ",")
      end
    end
    table.sort(list)
    helpers.write_file("entity"..n..".txt", table.concat(list, "\n"), false)
  end
end
