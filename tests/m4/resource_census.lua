-- The probe runs in an isolated test mod. One row per half-open rectangle.
local input = require("census_input")
local function read(s, box, water)
  local a, b, c, d = table.unpack(box)
  local area = {{a,b}, {c,d}}
  local row = {tiles=(c-a)*(d-b), ["iron-ore"]=0, ["copper-ore"]=0,
               coal=0, stone=0, ["uranium-ore"]=0, ["crude-oil"]=0, wells=0,
               oil_start=0, oil_floor=0, oil_capped=0}
  for x=math.floor(a/32),math.floor((c-1)/32) do
    for y=math.floor(b/32),math.floor((d-1)/32) do
      assert(s.is_chunk_generated({x,y}), "missing chunk")
    end
  end
  assert(s.count_tiles_filtered{area=area, name="out-of-map"}==0)
  row.land = row.tiles - s.count_tiles_filtered{area=area, name=water}
  for _,e in pairs(s.find_entities_filtered{area=area, type="resource"}) do
    -- Oil wells have a three-tile footprint. Count them once by centre.
    local x,y = e.position.x,e.position.y
    if x>=a and x<c and y>=b and y<d then
      local name = e.name
      row[name] = row[name]+e.amount
      if name=="crude-oil" then
        -- Store the numerators as integers. Divide start by 30000 and
        -- floor by 150000 for fluids/s with one unmodified pump per well.
        row.wells = row.wells+1
        row.oil_start = row.oil_start + math.min(e.amount, 30000000)
        row.oil_floor = row.oil_floor + math.min(math.max(e.amount, 300000), 150000000)
        if e.amount>30000000 then row.oil_capped = row.oil_capped+1 end
      end
    end
  end
  return row
end

script.on_init(function()
  local s = game.surfaces.nauvis
  assert(s.map_gen_settings.seed==input.seed)
  if script.active_mods["f-earth"] then
    local keys = {"fe_xmin","fe_ymin","fe_xmax","fe_ymax","fe_scale",
                  "fe_01_layout","fe_lon0","fe_lat0","fe_atlas_active"}
    local values = s.calculate_tile_properties(keys, {{0,0}})
    for i,k in ipairs(keys) do
      assert(math.abs(values[k][1]-input.expected[i])<0.0001, "unexpected "..k)
    end
  end
  local water = {}
  for name,t in pairs(prototypes.tile) do
    if t.fluid then water[#water+1] = name end
  end
  assert(#water>0)
  for _,box in ipairs(input.boxes) do
    local a,b,c,d = table.unpack(box)
    local x,y = math.floor(a/32),math.floor(b/32)
    local r = math.ceil(math.max(math.floor((c-1)/32)-x,math.floor((d-1)/32)-y)/2)
    s.request_to_generate_chunks({32*(x+r)+16,32*(y+r)+16}, r)
  end
  s.force_generate_chunk_requests()
  local output = {}
  for i,box in ipairs(input.boxes) do output[i]=read(s,box,water) end
  helpers.write_file("census.json",helpers.table_to_json({
    base=script.active_mods.base,version=script.active_mods["f-earth"],rows=output}),false)
end)
