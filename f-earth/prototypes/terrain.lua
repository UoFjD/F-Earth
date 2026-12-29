-- Shared terrain. The profile owns the map-constant coordinate expressions.

local terrain = {}

local function fmt_num(value)
  return string.format("%.17g", value)
end

local function mark_explicit_elevation_presets(data)
  local root = data.raw["map-gen-presets"]
  if type(root) ~= "table" then
    return
  end
  for group_name, group in pairs(root) do
    if type(group) == "table" then
      for preset_name, preset in pairs(group) do
        local is_default = (group_name == "default" and preset_name == "default")
          or (type(preset) == "table" and preset.default == true)
        if not is_default and type(preset) == "table" then
          local basic = preset.basic_settings
          local props = type(basic) == "table"
            and basic.property_expression_names
          if type(props) == "table" and props.elevation ~= nil and props.elevation ~= "fe_elevation_earth" then
            props.fe_earth_exempt = "1"
            if props.starting_resources_lake_mask == nil then
              props.starting_resources_lake_mask = "fe_original_lake_mask"
            end
          end
        end
      end
    end
  end
end

function terrain.apply(data, earth, preset_only)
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

  -- Property overrides do not chain. Resolve the active flag in the
  -- expression so the boundary follows the same Nauvis-only condition.
  extend_noise("fe_oom_enabled", preset_only and "fe_atlas_active" or "0")
  if not preset_only then
    -- The early research profiles have no map-generator selectors.
    extend_noise("fe_earth_exempt", "0")
    props.fe_oom_enabled = "1"
    extend_noise("fe_base_elevation", old_elevation)
    extend_noise("fe_original_lake_mask", old_mask)
    extend_noise("fe_base_lake_mask", old_mask)
    noise.elevation.expression = "fe_base_elevation"
    noise.starting_resources_lake_mask.expression = "fe_base_lake_mask"
    props.fe_base_elevation = "fe_elevation_earth"
    props.fe_base_lake_mask = "fe_starting_lake_mask"
  end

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
  local mid_u = "((((fe_lon_raw + 180) / 360) * " .. width_s
    .. " - 0.5) / 2.5)"
  extend_noise("fe_warp_mid_u",
    "0.22 * clamp(basis_noise(" .. mid_u
      .. ", fe_v0 / 2.5, 101, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_warp_mid_v",
    "0.22 * clamp(basis_noise(" .. mid_u
      .. ", fe_v0 / 2.5, 102, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_detail_u",
    "0.65 * clamp(basis_noise(" .. ix .. " / 24, " .. iy
      .. " / 24, 201, 2, 0.5, 1), -1, 1) + 0.35 * clamp(basis_noise("
      .. ix .. " / 8, " .. iy .. " / 8, 211, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_detail_v",
    "0.65 * clamp(basis_noise(" .. ix .. " / 24, " .. iy
      .. " / 24, 202, 2, 0.5, 1), -1, 1) + 0.35 * clamp(basis_noise("
      .. ix .. " / 8, " .. iy .. " / 8, 212, 2, 0.5, 1), -1, 1)")
  extend_noise("fe_detail_amp",
    "min(0.18, 3.5 / max(fe_scale * 360 / " .. width_s .. ", 1)) * "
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

  -- Atlas supplies a local floor from the starting deposits. Earlier
  -- research profiles retain their original island for reproducibility.
  extend_noise("fe_spawn_dist",
    "sqrt(" .. ix .. " * " .. ix .. " + " .. iy .. " * " .. iy .. ")")
  extend_noise("fe_coast_noise",
    "clamp(basis_noise(" .. ix .. " / 40, " .. iy
      .. " / 40, 301, 2, 0.5, 1), -1, 1)")
  if not preset_only then
    extend_noise("fe_spawn_radius", "172 + 12 * fe_coast_noise")
    extend_noise("fe_spawn_floor",
      "if(fe_spawn_dist <= 184, max(0.05 * (fe_spawn_radius - fe_spawn_dist), "
        .. "if(fe_spawn_dist <= 32, 2.5, -100)), -100)")
  end

  -- Small inland pond at (44, 12), radius 9.
  extend_noise("fe_pond_dist",
    "sqrt((" .. ix .. " - 44) * (" .. ix .. " - 44) + ("
      .. iy .. " - 12) * (" .. iy .. " - 12))")
  extend_noise("fe_pond_depth", "1.2 * (fe_pond_dist - 9) - 0.5")

  -- Field scores are sign targets, not calibrated distance: saturate them.
  extend_noise("fe_natural_elevation",
    "clamp(fe_earth_fine * 4, -4, 2.5)")
  extend_noise("fe_spawn_assisted_elevation",
    "if(fe_pond_dist < 9, min(max(fe_natural_elevation, fe_spawn_floor), "
      .. "fe_pond_depth), max(fe_natural_elevation, fe_spawn_floor))")
  extend_noise("fe_elevation_composed", "fe_spawn_assisted_elevation")
  extend_noise("fe_elevation_earth",
    "if(fe_d_box < 0, -50, max(-30, fe_elevation_composed))",
    nil, preset_only and {} or { intended_property = "elevation" })

  extend_noise("fe_coarse_land",
    "clamp(fe_earth_coarse * 2.5, 0, 1)")
  if not preset_only then
    extend_noise("fe_spawn_floor_mask", "clamp(fe_spawn_floor, 0, 1)")
    extend_noise("fe_earth_mask",
      "if(fe_pond_dist < 9, 0, clamp(max(fe_coarse_land, fe_spawn_floor_mask), 0, 1))")
    extend_noise("fe_starting_lake_mask",
      "if(fe_d_box < 0, 0, fe_earth_mask)")
  end

  data:extend(new_prototypes)

  local out_of_map = data.raw.tile and data.raw.tile["out-of-map"]
  if out_of_map then
    local active = preset_only and "(fe_oom_enabled > 0.5)"
      or "(fe_oom_enabled > 0.5) * (fe_earth_exempt < 0.5)"
    out_of_map.autoplace = {
      probability_expression =
        "if(" .. active .. " * (fe_d_box < 0), inf, -inf)",
    }
  end

  map_gen.autoplace_settings = map_gen.autoplace_settings or {}
  map_gen.autoplace_settings.tile = map_gen.autoplace_settings.tile or {}
  map_gen.autoplace_settings.tile.settings =
    map_gen.autoplace_settings.tile.settings or {}
  map_gen.autoplace_settings.tile.settings["out-of-map"] = {}

  if not preset_only then mark_explicit_elevation_presets(data) end
end

return terrain
