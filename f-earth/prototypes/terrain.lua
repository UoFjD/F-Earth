-- Native F-Earth terrain, boundary, spawn assist and entity mask prototypes.
-- Pure data-stage module: callers provide the data table, generated model and
-- bounds.compute(settings.startup) result.

local terrain = {}

local PARAM_KEYS = {
  "fe_lon0", "fe_lat0", "fe_scale",
  "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
  "fe_use_oom", "fe_spawn_assist", "fe_canals_on", "fe_fords_on",
}

local function fmt_num(value)
  return string.format("%.17g", value)
end

local function find_preset_property_tables(preset)
  local tables = {}
  if type(preset) ~= "table" then
    return tables
  end
  if type(preset.basic_settings) == "table"
      and type(preset.basic_settings.property_expression_names) == "table" then
    tables[#tables + 1] = preset.basic_settings.property_expression_names
  end
  if type(preset.advanced_settings) == "table"
      and type(preset.advanced_settings.property_expression_names) == "table" then
    tables[#tables + 1] = preset.advanced_settings.property_expression_names
  end
  if type(preset.map_gen_settings) == "table"
      and type(preset.map_gen_settings.property_expression_names) == "table" then
    tables[#tables + 1] = preset.map_gen_settings.property_expression_names
  end
  if type(preset.property_expression_names) == "table" then
    tables[#tables + 1] = preset.property_expression_names
  end
  return tables
end

local function mark_explicit_elevation_presets(data)
  local root = data.raw["map-gen-presets"]
  if type(root) ~= "table" then
    return
  end

  local function visit(group_name, preset_name, preset)
    if type(preset) ~= "table" then
      return
    end
    local is_default = (group_name == "default" and preset_name == "default")
      or preset.default == true
    if is_default then
      return
    end
    for _, prop_table in ipairs(find_preset_property_tables(preset)) do
      if prop_table.elevation ~= nil then
        prop_table.fe_earth_exempt = "1"
      end
    end
  end

  local function looks_like_preset(value)
    return type(value) == "table" and (
      type(value.basic_settings) == "table"
      or type(value.advanced_settings) == "table"
      or type(value.map_gen_settings) == "table"
      or type(value.property_expression_names) == "table")
  end

  for group_name, group in pairs(root) do
    if type(group) == "table" then
      if looks_like_preset(group) then
        visit("default", group_name, group)
      else
        for preset_name, preset in pairs(group) do
          visit(group_name, preset_name, preset)
        end
      end
    end
  end
end

function terrain.apply(data, earth, params)
  local noise = data.raw["noise-expression"]
  local planet = data.raw.planet.nauvis
  local map_gen = planet.map_gen_settings
  map_gen.property_expression_names = map_gen.property_expression_names or {}
  local props = map_gen.property_expression_names
  local new_prototypes = {}

  local function extend_noise(name, expression, local_expressions, extra)
    local proto = {
      type = "noise-expression",
      name = name,
      expression = expression,
    }
    if local_expressions ~= nil then
      proto.local_expressions = local_expressions
    end
    if extra ~= nil then
      for key, value in pairs(extra) do
        proto[key] = value
      end
    end
    new_prototypes[#new_prototypes + 1] = proto
    return proto
  end

  local old_elevation = noise.elevation.expression
  local old_mask = noise.starting_resources_lake_mask.expression

  -- The 11 saved world parameters are precise numeric strings in planet props.
  for _, key in ipairs(PARAM_KEYS) do
    local value = fmt_num(params[key])
    extend_noise(key, value)
    props[key] = value
  end

  extend_noise("fe_oom_enabled", "0")
  extend_noise("fe_earth_exempt", "0")
  props.fe_oom_enabled = "fe_use_oom"
  props.fe_earth_exempt = "0"

  -- Indirect elevation and entity-mask hooks preserve explicit map presets.
  extend_noise("fe_base_elevation", old_elevation)
  extend_noise("fe_original_lake_mask", old_mask)
  extend_noise("fe_base_lake_mask", old_mask)
  noise.elevation.expression = "fe_base_elevation"
  noise.starting_resources_lake_mask.expression = "fe_base_lake_mask"
  props.fe_base_elevation = "fe_elevation_earth"
  props.fe_base_lake_mask = "fe_starting_lake_mask"

  local width = earth.width
  local height = earth.height
  local width_s = fmt_num(width)
  local height_s = fmt_num(height)
  local vmax_s = fmt_num(height - 1)
  local ix = "floor(x)"
  local iy = "floor(y)"

  extend_noise("fe_lon_raw", "fe_lon0 + " .. ix .. " / fe_scale")
  extend_noise("fe_lon",
    "fe_lon_raw - 360 * floor((fe_lon_raw + 180) / 360)")
  extend_noise("fe_lat", "fe_lat0 - " .. iy .. " / fe_scale")

  local u0_raw = "(((fe_lon + 180) / 360) * " .. width_s .. " - 0.5)"
  extend_noise("fe_u0",
    u0_raw .. " - " .. width_s .. " * floor((" .. u0_raw .. ") / "
      .. width_s .. ")")
  extend_noise("fe_v0",
    "clamp((((90 - fe_lat) / 180) * " .. height_s
      .. " - 0.5), 0, " .. vmax_s .. ")")

  -- Fine-only, bounded basis_noise warp. Coarse coordinates stay exact.
  extend_noise("fe_warp_mid_u",
    "0.22 * clamp(basis_noise(fe_u0 / 2.5, fe_v0 / 2.5, 101, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_warp_mid_v",
    "0.22 * clamp(basis_noise(fe_u0 / 2.5, fe_v0 / 2.5, 102, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_detail_u",
    "0.65 * clamp(basis_noise(" .. ix .. " / 24, " .. iy
      .. " / 24, 201, 2, 0.5, 1), -1, 1) + 0.35 * clamp(basis_noise("
      .. ix .. " / 8, " .. iy .. " / 8, 211, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_detail_v",
    "0.65 * clamp(basis_noise(" .. ix .. " / 24, " .. iy
      .. " / 24, 202, 2, 0.5, 1), -1, 1) + 0.35 * clamp(basis_noise("
      .. ix .. " / 8, " .. iy .. " / 8, 212, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_detail_amp",
    "min(0.18, 3.5 / max(fe_scale / 45.5111, 1)) * "
      .. "clamp((fe_scale - 180) / 180, 0, 1)")
  extend_noise("fe_warp_du", "fe_warp_mid_u + fe_detail_amp * fe_detail_u")
  extend_noise("fe_warp_dv", "fe_warp_mid_v + fe_detail_amp * fe_detail_v")
  extend_noise("fe_warp_len",
    "max(sqrt(fe_warp_du * fe_warp_du + fe_warp_dv * fe_warp_dv), 0.000001)")
  extend_noise("fe_warp_scale", "min(1, 0.38 / fe_warp_len)")
  local u_raw = "(fe_u0 + fe_warp_du * fe_warp_scale)"
  extend_noise("fe_u",
    u_raw .. " - " .. width_s .. " * floor(" .. u_raw .. " / "
      .. width_s .. ")")
  extend_noise("fe_v",
    "clamp((fe_v0 + fe_warp_dv * fe_warp_scale), 0, " .. vmax_s .. ")")

  extend_noise("fe_earth_fine", earth.fine.expression,
    earth.fine.local_expressions)
  extend_noise("fe_earth_coarse", earth.coarse.expression,
    earth.coarse.local_expressions)

  -- Half-open integer tile box: xmin/ymin in, xmax/ymax out.
  extend_noise("fe_d_box",
    "min(min(" .. ix .. " - fe_xmin, fe_xmax - 1 - " .. ix
      .. "), min(" .. iy .. " - fe_ymin, fe_ymax - 1 - " .. iy .. "))")

  -- Shared local spawn floor (irregular 160-184 island + dry 32 core).
  extend_noise("fe_spawn_dist",
    "sqrt(" .. ix .. " * " .. ix .. " + " .. iy .. " * " .. iy .. ")")
  extend_noise("fe_coast_noise",
    "clamp(basis_noise(" .. ix .. " / 40, " .. iy
      .. " / 40, 301, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_spawn_radius", "172 + 12 * fe_coast_noise")
  extend_noise("fe_spawn_floor",
    "if(fe_spawn_dist <= 184, max(0.05 * (fe_spawn_radius - fe_spawn_dist), "
      .. "if(fe_spawn_dist <= 32, 2.5, -100)), -100)")

  -- Small inland pond at (44, 12), radius 9.
  extend_noise("fe_pond_dist",
    "sqrt((" .. ix .. " - 44) * (" .. ix .. " - 44) + ("
      .. iy .. " - 12) * (" .. iy .. " - 12))")
  extend_noise("fe_pond_depth", "1.2 * (fe_pond_dist - 9) - 0.5")

  -- Field scores are sign targets, not calibrated distance: saturate them.
  extend_noise("fe_natural_elevation",
    "clamp(fe_earth_fine * 2.5, -2.5, 2.5)")
  extend_noise("fe_spawn_assisted_elevation",
    "if(fe_pond_dist < 9, min(max(fe_natural_elevation, fe_spawn_floor), "
      .. "fe_pond_depth), max(fe_natural_elevation, fe_spawn_floor))")
  extend_noise("fe_elevation_composed",
    "if(fe_spawn_assist > 0.5, fe_spawn_assisted_elevation, "
      .. "fe_natural_elevation)")
  extend_noise("fe_elevation_earth",
    "if(fe_d_box < 0, -50, if((fe_use_oom < 0.5) * (fe_d_box < 2), "
      .. "-1.2, max(-30, fe_elevation_composed)))",
    nil, { intended_property = "elevation" })

  extend_noise("fe_coarse_land",
    "clamp(fe_earth_coarse * 2.5, 0, 1)")
  extend_noise("fe_spawn_floor_mask", "clamp(fe_spawn_floor, 0, 1)")
  extend_noise("fe_earth_mask",
    "if(fe_spawn_assist > 0.5, if(fe_pond_dist < 9, 0, "
      .. "clamp(max(fe_coarse_land, fe_spawn_floor_mask), 0, 1)), "
      .. "fe_coarse_land)")
  extend_noise("fe_starting_lake_mask",
    "if(fe_earth_exempt > 0.5, fe_original_lake_mask, "
      .. "if(fe_d_box < 0, 0, fe_earth_mask))")

  data:extend(new_prototypes)

  local out_of_map = data.raw.tile and data.raw.tile["out-of-map"]
  if out_of_map then
    out_of_map.autoplace = {
      probability_expression =
        "if((fe_oom_enabled > 0.5) * (fe_d_box < 0), inf, -inf)",
    }
  end

  map_gen.autoplace_settings = map_gen.autoplace_settings or {}
  map_gen.autoplace_settings.tile = map_gen.autoplace_settings.tile or {}
  map_gen.autoplace_settings.tile.settings =
    map_gen.autoplace_settings.tile.settings or {}
  map_gen.autoplace_settings.tile.settings["out-of-map"] = {}

  mark_explicit_elevation_presets(data)
end

return terrain
