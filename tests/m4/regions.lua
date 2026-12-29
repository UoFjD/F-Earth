-- Test mod only. Observe final native tiles and entities after map generation.
local input = require("regions_input")
local function observe(s, r, fields)
  local x, y, d = r.x, r.y, r.resource and 45 or 64
  local area = {{x-d, y-d}, {x+d, y+d}}
  s.request_to_generate_chunks({x,y}, 2)
  s.force_generate_chunk_requests()
  local a = {count=0, amount=0, grass=0, sand=0, desert=0, water=0, living=0,
             frozen=0, deepwater=0, green=0,
             cliffs=s.count_entities_filtered{area=area,type="cliff"},
             trees=s.count_entities_filtered{area=area,type="tree"}}
  for _,tree in pairs(s.find_entities_filtered{area=area,type="tree"}) do
    if tree.name:find("^tree%-") then a.living = a.living+1 end
  end
  a.pass_blocks = 0
  for _,e in pairs(s.find_entities_filtered{area=area,type="cliff"}) do
    local px,py=e.position.x,e.position.y
    local gap=math.min(math.abs(px-432*math.floor(px/432+0.5)),math.abs(py-432*math.floor(py/432+0.5)))
    if gap<5 then a.pass_blocks = a.pass_blocks+1 end
  end
  local resources = {}
  for _,e in pairs(s.find_entities_filtered{type="resource",area=area}) do
    local p = e.position
    if p.x >= x-d and p.x < x+d and p.y >= y-d and p.y < y+d then
      resources[#resources+1] = table.concat({e.name,p.x,p.y,e.amount},",")
      if e.name == r.resource then
        a.count = a.count+1
        a.amount = a.amount+e.amount
      end
    end
  end
  a.all_resources = #resources
  table.sort(resources)
  helpers.write_file("ore/"..r.key..".txt",table.concat(resources,"\n"),false)
  local rows = {}
  for j=y-d,y+d-1 do
    local row = {}
    for i=x-d,x+d-1 do
      local t = s.get_tile(i,j)
      if i==x and j==y then a.centre_tile = t.name end
      row[#row+1] = t.name
      if t.name == "out-of-map" then error("bad window: "..r.key) end
      if t.name:find("^grass") or t.name:find("^vegetation%-") then a.grass = a.grass+1 end
      if t.name:find("^sand") or t.name:find("^mineral%-.+%-sand") then a.sand = a.sand+1 end
      if t.name:find("^vegetation%-green%-") then a.green = a.green+1 end
      if t.name:find("^frozen%-") then a.frozen = a.frozen+1 end
      if t.name == "deepwater" then a.deepwater = a.deepwater+1 end
      if t.name:find("^red%-desert") then a.desert = a.desert+1 end
      if t.prototype.fluid then a.water = a.water+1 end
    end
    rows[#rows+1] = table.concat(row,",")
  end
  helpers.write_file("tiles/"..r.key..".txt",table.concat(rows,"\n"),false)
  for k,v in pairs(fields) do
    local n=v[1]
    a[k]=math.abs(n)<math.huge and n or tostring(n)
  end
  return a
end

script.on_init(function()
  local s = game.surfaces.nauvis
  local p = s.map_gen_settings.property_expression_names
  local w = s.calculate_tile_properties(
    {"fe_scale", "fe_lon0", "fe_lat0", "fe_atlas_active"}, {{0, 0}})
  local scale, lon0, lat0 = w.fe_scale[1], w.fe_lon0[1], w.fe_lat0[1]
  assert(w.fe_atlas_active[1] == 1)
  assert(math.abs(scale-input.scale)<1e-5 and s.map_gen_settings.seed==input.seed)
  assert(math.abs(lon0-147.33)<1e-5 and math.abs(lat0+42.88)<1e-5)
  assert(p.fe_atlas_active=="fe_atlas_nauvis")
  local fields = {"temperature","moisture","aux","cliff_elevation","cliffiness","elevation"}
  fields[#fields+1]="fe_ridge_bank"
  fields[#fields+1]="fe_ore_reach"
  fields[#fields+1]="fe_climate_temperature"
  fields[#fields+1]="fe_climate_moisture"
  local out = {}
  for _,r in ipairs(input.regions) do
    -- A single sparse query over several continents makes the engine
    -- search the entire bounding box for spot-noise candidates.
    out[r.key] = observe(s, r, s.calculate_tile_properties(fields, {{r.x,r.y}}))
  end
  helpers.write_file("regions.json",helpers.table_to_json{
    version=script.active_mods["f-earth"],base=script.active_mods.base,
    ["alien-biomes"]=script.active_mods["alien-biomes"],
    ["alien-biomes-graphics"]=script.active_mods["alien-biomes-graphics"],
    expansion=script.active_mods["space-age"] or "off",regions=out},false)
end)
