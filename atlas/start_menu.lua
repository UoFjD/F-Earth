-- Pure data-stage start-menu expressions for the Atlas world generator.
local function fail(message)
  error("start_menu: " .. message, 2)
end

local function finite(value, label)
  if type(value) ~= "number" or value ~= value
      or value == math.huge or value == -math.huge then
    fail(label .. " must be a finite number")
  end
  return value
end

local function number(value)
  return string.format("%.15g", finite(value, "number"))
end

local function check_id(value, label)
  if type(value) ~= "string" or not value:match("^[a-z][a-z0-9_]*$") then
    fail("invalid " .. label .. " id: " .. tostring(value))
  end
end

local function register(data, catalog)
  if type(data) ~= "table" or type(data.extend) ~= "function" then
    fail("data:extend is required")
  end
  if type(catalog) ~= "table" or type(catalog.regions) ~= "table"
      or type(catalog.scales) ~= "table" or catalog.default_scale == nil then
    fail("catalog requires regions, scales and default_scale")
  end

  local prototypes = {}
  local seen = {}
  local function add(prototype)
    if seen[prototype.name] then
      fail("duplicate noise expression: " .. prototype.name)
    end
    seen[prototype.name] = true
    prototypes[#prototypes + 1] = prototype
  end
  local function fallback(property, value)
    add({type = "noise-expression", name = property,
         expression = number(value)})
  end
  local function option(name, property, value, order)
    check_id(name, "option")
    add({type = "noise-expression", name = name,
         expression = number(value), intended_property = property,
         order = string.format("%03d", order)})
  end

  local regions = {}
  local region_ids, site_ids = {}, {}
  local total_sites = 0
  if #catalog.regions < 1 then fail("catalog requires at least one region") end
  for index, region in ipairs(catalog.regions) do
    if type(region) ~= "table" or type(region.sites) ~= "table"
        or #region.sites < 1 then
      fail("region needs an id and at least one site")
    end
    check_id(region.id, "region")
    if region_ids[region.id] then fail("duplicate region id") end
    region_ids[region.id] = true
    local config = {id = region.id, sites = {}, base = total_sites + 1}
    for _, site in ipairs(region.sites) do
      if type(site) ~= "table" then fail("invalid site") end
      check_id(site.id, "site")
      if site_ids[site.id] then fail("duplicate site id") end
      site_ids[site.id] = true
      finite(site.lon, "site lon")
      finite(site.lat, "site lat")
      if site.lon < -180 or site.lon > 180
          or site.lat < -90 or site.lat > 90 then
        fail("site coordinates out of range")
      end
      total_sites = total_sites + 1
      config.sites[#config.sites + 1] = {
        id = site.id, lon = site.lon, lat = site.lat, index = total_sites,
      }
    end
    config.index = index
    regions[#regions + 1] = config
  end

  local scales, seen_scale = {}, {}
  for _, value in ipairs(catalog.scales) do
    finite(value, "scale")
    if value <= 0 or math.floor(value) ~= value then
      fail("scale must be a positive integer")
    end
    if not seen_scale[value] then
      seen_scale[value] = true
      scales[#scales + 1] = value
    end
  end
  table.sort(scales)
  local default_scale = finite(catalog.default_scale, "default scale")
  if default_scale <= 0 or math.floor(default_scale) ~= default_scale then
    fail("default scale must be a positive integer")
  end
  if not seen_scale[default_scale] then
    fail("default scale must be one of catalog.scales")
  end

  -- Only a preset supplies a layout. Do not create a second layout selector.
  fallback("fe_01_layout", -1)
  fallback("fe_pacific", 0)
  fallback("fe_atlantic", 1)

  local scale_property = "fe_02_scale"
  fallback(scale_property, default_scale)
  for order, value in ipairs(scales) do
    option("fe_scale_" .. number(value), scale_property, value, order)
  end

  local region_property = "fe_03_region"
  fallback(region_property, 1)
  local region_order = 1
  for index, region in ipairs(regions) do
    option("fe_region_" .. region.id, region_property, index, region_order)
    region_order = region_order + 1
  end
  option("fe_global_random", region_property, 0, region_order)
  region_order = region_order + 1
  option("fe_global_land", region_property, -1, region_order)

  for index, region in ipairs(regions) do
    local property = string.format("fe_%02d_%s", index + 3, region.id)
    region.property = property
    fallback(property, region.sites[1].index)
    local order = 1
    for _, site in ipairs(region.sites) do
      option("fe_start_" .. site.id, property, site.index, order)
      order = order + 1
    end
    option("fe_random_" .. region.id, property, 0, order)
  end

  local function balanced(values, variable)
    local function build(low, high)
      if low == high then return values[low] end
      local middle = math.floor((low + high) / 2)
      return "if(" .. variable .. " <= " .. number(middle) .. ", "
        .. build(low, middle) .. ", " .. build(middle + 1, high) .. ")"
    end
    return build(1, #values)
  end

  local lons, lats = {}, {}
  for _, region in ipairs(regions) do
    for _, site in ipairs(region.sites) do
      lons[site.index] = number(site.lon)
      lats[site.index] = number(site.lat)
    end
  end

  local function regional_index(region)
    local property = region.property
    local count = #region.sites
    local random = number(region.base) .. " + floor(fe_seed_fraction * "
      .. number(count) .. ")"
    return "if(" .. property .. " < 0.5, " .. random .. ", " .. property .. ")"
  end

  local function region_tree(low, high)
    if low == high then return regional_index(regions[low]) end
    local middle = math.floor((low + high) / 2)
    return "if(fe_03_region <= " .. number(middle) .. ", "
      .. region_tree(low, middle) .. ", " .. region_tree(middle + 1, high) .. ")"
  end

  local global_random = "1 + floor(fe_seed_fraction * "
    .. number(total_sites) .. ")"
  local start_expression =
    "if(fe_03_region < -0.5, 0, if(abs(fe_03_region) < 0.5, "
    .. global_random .. ", " .. region_tree(1, #regions) .. "))"
  local lon_expression = "if(fe_start_index < 0.5, fe_land_lon, "
    .. balanced(lons, "fe_start_index") .. ")"
  local lat_expression = "if(fe_start_index < 0.5, fe_land_lat, "
    .. balanced(lats, "fe_start_index") .. ")"

  add({type = "noise-expression", name = "fe_requested_scale",
       expression = "fe_02_scale"})
  add({type = "noise-expression", name = "fe_start_index",
       expression = start_expression})
  add({type = "noise-expression", name = "fe_lon0",
       expression = lon_expression})
  add({type = "noise-expression", name = "fe_lat0",
       expression = lat_expression})

  -- Only the map seed and menu choices enter this lookup. Consecutive
  -- sites and scales often allow the same pads, so collapse equal ranges.
  local well = catalog.well
  local tiles = well and well.tiles or {}
  local fallback_tile = well and well.fallback or {10, 0}
  local function mask_tree(rows, index_name)
    local runs = {}
    local stride = scales[#scales] + 1
    for index, row in ipairs(rows) do
      for j, scale in ipairs(scales) do
        local key = index * stride + scale
        local last = runs[#runs]
        if last and last.mask == row[j] then
          last.limit = key
        else
          runs[#runs + 1] = {limit = key, mask = row[j]}
        end
      end
    end
    if #runs == 0 then return "0" end
    local key = index_name .. " * " .. number(stride) .. " + fe_02_scale"
    local function lookup(first, last)
      if first == last then return number(runs[first].mask) end
      local mid = math.floor((first + last) / 2)
      return "if(" .. key .. " <= " .. number(runs[mid].limit) .. ", "
        .. lookup(first, mid) .. ", " .. lookup(mid + 1, last) .. ")"
    end
    return lookup(1, #runs)
  end
  local mask = "0"
  if well then
    -- An explicit coordinate override invalidates the surveyed site.
    mask = "if(abs(fe_lon0 - (" .. lon_expression .. ")) < 0.001, "
        .. "if(abs(fe_lat0 - (" .. lat_expression .. ")) < 0.001, "
        .. "if(fe_start_index < 0.5, " .. mask_tree(well.land, "fe_land_slot")
        .. ", " .. mask_tree(well.sites, "fe_start_index") .. "), 0), 0)"
  end
  add({type = "noise-expression", name = "fe_well_mask", expression = mask})

  -- Draw a rank among the enabled bits. Starting at a random compass point
  -- and scanning ahead would favour the first pad after each stretch of sea.
  local totals, count = {}, "0"
  for i = 1, #tiles do
    count = count .. " + floor(fe_well_mask / " .. number(2 ^ (i - 1)) .. ") % 2"
    totals[i] = count
  end
  local rank = "(fe_well_seed * (" .. count .. "))"
  local slot = number(#tiles)
  for i = #tiles, 1, -1 do
    slot = "if(" .. rank .. " < " .. totals[i] .. ", " .. number(i - 1) .. ", " .. slot .. ")"
  end
  add({type = "noise-expression", name = "fe_well_slot", expression = slot})
  for axis, name in ipairs({"fe_well_x", "fe_well_y"}) do
    local expr = number(fallback_tile[axis])
    for i = #tiles, 1, -1 do
      expr = "if(fe_well_slot < " .. number(i - 0.5) .. ", " .. number(tiles[i][axis]) .. ", " .. expr .. ")"
    end
    add({type = "noise-expression", name = name, expression = expr})
  end

  local preset_root = data.raw and data.raw["map-gen-presets"]
  if type(preset_root) ~= "table" or type(preset_root.default) ~= "table" then
    fail("map-gen-presets.default is required")
  end
  local presets = preset_root.default
  local base = presets["default"]
  local base_order = type(base) == "table" and type(base.order) == "string"
    and base.order ~= "" and base.order or "a"
  local default_scale_option = "fe_scale_" .. number(default_scale)
  local function preset(name, layout, suffix)
    if presets[name] ~= nil then fail("preset already exists: " .. name) end
    presets[name] = {
      order = base_order .. "-" .. suffix,
      basic_settings = {
        property_expression_names = {
          fe_01_layout = layout,
          fe_02_scale = default_scale_option,
          elevation = "fe_elevation_earth",
        },
      },
    }
  end
  preset("f-earth-pacific", "fe_pacific", "1")
  preset("f-earth-atlantic", "fe_atlantic", "2")

  data:extend(prototypes)
end

return register
