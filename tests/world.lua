-- Offline LuaJIT tests for the F-Earth data/control world integration.
package.path = "./f-earth/?.lua;./f-earth/?/init.lua;" .. package.path

local config = require("prototypes.config")
local bounds = require("prototypes.bounds")

local passed = 0
local function ok(condition, message)
  if not condition then
    error(message or "assertion failed", 2)
  end
  passed = passed + 1
end

local function contains(text, needle, label)
  ok(type(text) == "string" and text:find(needle, 1, true) ~= nil,
    (label or "expression") .. " missing " .. tostring(needle) .. ": "
      .. tostring(text))
end

local function equals(actual, expected, label)
  if actual ~= expected then
    error(string.format("%s: expected %s, got %s", label or "value",
      tostring(expected), tostring(actual)), 2)
  end
  passed = passed + 1
end

local function make_settings(overrides)
  local startup = {}
  for name, value in pairs(config.defaults) do
    startup[name] = { value = value }
  end
  for name, value in pairs(overrides or {}) do
    startup[name] = { value = value }
  end
  return { startup = startup }
end

local stub_model = {
  width = 64,
  height = 32,
  count = 17,
  digest = "stub-digest",
  fine = {
    expression = "fe_u + fe_v",
    local_expressions = {
      u1_1 = "max(0, 1 - abs(fe_u - 1))",
      v1_1 = "max(0, 1 - abs(fe_v - 1))",
    },
  },
  coarse = {
    expression = "fe_u0 + fe_v0",
    local_expressions = {
      u2_0 = "max(0, 1 - min(fe_u0, 64 - fe_u0) / 2)",
      v2_0 = "max(0, 1 - abs(fe_v0) / 2)",
    },
  },
}

local function make_data()
  local data = {
    raw = {
      ["noise-expression"] = {
        elevation = {
          type = "noise-expression",
          name = "elevation",
          expression = "elevation_nauvis",
        },
        starting_resources_lake_mask = {
          type = "noise-expression",
          name = "starting_resources_lake_mask",
          expression = "starting_resources_lake_mask_nauvis",
        },
      },
      planet = {
        nauvis = {
          map_gen_settings = {
            property_expression_names = { unrelated = "keep" },
            autoplace_settings = { tile = { settings = {} } },
          },
        },
      },
      tile = { ["out-of-map"] = {} },
      ["map-gen-presets"] = {
        default = {
          ["default"] = {
            basic_settings = { property_expression_names = {} },
          },
          ["rich-resources"] = {
            basic_settings = { property_expression_names = {} },
          },
          island = {
            basic_settings = {
              property_expression_names = { elevation = "elevation_island" },
            },
          },
          ["ribbon-world"] = {
            basic_settings = {
              property_expression_names = {
                elevation = "elevation_lakes",
                starting_resources_lake_mask = "keep_mask",
              },
            },
          },
        },
      },
    },
  }
  function data:extend(prototypes)
    for _, prototype in ipairs(prototypes) do
      local bucket = self.raw[prototype.type]
      if bucket == nil then
        bucket = {}
        self.raw[prototype.type] = bucket
      end
      bucket[prototype.name] = prototype
    end
  end
  return data
end

local function load_data(model, overrides)
  package.loaded["prototypes.generated.earth"] = model or stub_model
  local saved_data, saved_settings = data, settings
  local result = make_data()
  data = result
  settings = make_settings(overrides)
  dofile("f-earth/data.lua")
  data, settings = saved_data, saved_settings
  return result
end

local function new_prototypes(data)
  return data.raw["noise-expression"]
end

-- Default startup registration and source/model integration.
do
  local data = load_data(stub_model)
  local noise = new_prototypes(data)
  local props = data.raw.planet.nauvis.map_gen_settings
    .property_expression_names
  local computed = bounds.compute(make_settings().startup)

  local param_keys = {
    "fe_lon0", "fe_lat0", "fe_scale",
    "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
    "fe_use_oom", "fe_spawn_assist", "fe_canals_on", "fe_fords_on",
  }
  for _, key in ipairs(param_keys) do
    local expected = string.format("%.17g", computed[key])
    equals(props[key], expected, key .. " prop precision")
    equals(noise[key].expression, expected, key .. " prototype default")
  end
  equals(props.fe_canals_on, "0", "canals frozen off")
  equals(props.fe_fords_on, "0", "fords frozen off")
  equals(props.fe_requested_scale, string.format("%.17g", 450),
    "requested scale frozen in props")
  equals(noise.fe_requested_scale.expression, string.format("%.17g", 450),
    "requested scale scalar prototype")
  equals(props.fe_earth_exempt, nil, "no planet exemption prop")
  equals(noise.fe_earth_exempt.expression, "0", "exemption default off")
  equals(props.fe_oom_enabled, string.format("%.17g", computed.fe_use_oom),
    "out-of-map enabled frozen numeric")
  ok(props.fe_oom_enabled ~= "fe_use_oom", "no property alias for out-of-map")
  equals(props.unrelated, "keep", "unrelated prop preserved")
  equals(props.elevation, nil, "props.elevation not overridden")
  equals(props.starting_resources_lake_mask, nil,
    "props.starting_resources_lake_mask not overridden")

  equals(noise.elevation.expression, "fe_base_elevation",
    "global elevation indirection")
  equals(noise.fe_base_elevation.expression, "elevation_nauvis",
    "base elevation retains vanilla expression")
  equals(props.fe_base_elevation, "fe_elevation_earth",
    "planet elevation hook")
  equals(noise.starting_resources_lake_mask.expression, "fe_base_lake_mask",
    "global mask indirection")
  equals(noise.fe_base_lake_mask.expression,
    "starting_resources_lake_mask_nauvis", "base mask retains vanilla")
  equals(noise.fe_original_lake_mask.expression,
    "starting_resources_lake_mask_nauvis", "original mask retained")
  equals(props.fe_base_lake_mask, "fe_starting_lake_mask",
    "planet mask hook")

  equals(noise.fe_earth_fine.expression, stub_model.fine.expression,
    "fine model expression")
  equals(noise.fe_earth_fine.local_expressions.u1_1,
    stub_model.fine.local_expressions.u1_1, "fine local expression")
  equals(noise.fe_earth_coarse.expression, stub_model.coarse.expression,
    "coarse model expression")
  equals(noise.fe_earth_coarse.local_expressions.v2_0,
    stub_model.coarse.local_expressions.v2_0, "coarse local expression")
  ok(noise.fe_u ~= nil and noise.fe_v ~= nil, "fine coordinate inputs")
  ok(noise.fe_u0 ~= nil and noise.fe_v0 ~= nil, "coarse coordinate inputs")

  contains(noise.fe_u0.expression, "64", "fe_u0 dynamic width")
  contains(noise.fe_u0.expression, "- 0.5", "fe_u0 pixel center offset")
  contains(noise.fe_u0.expression, "floor(", "fe_u0 floor wrap")
  ok(not noise.fe_u0.expression:find("basis_noise", 1, true),
    "coarse u must not contain warp noise")
  contains(noise.fe_v0.expression, "clamp", "fe_v0 clamp")
  contains(noise.fe_v0.expression, "31", "fe_v0 dynamic H-1")
  ok(not noise.fe_v0.expression:find("basis_noise", 1, true),
    "coarse v must not contain warp noise")

  local warp_sources = {
    noise.fe_warp_mid_u.expression,
    noise.fe_warp_mid_v.expression,
    noise.fe_detail_u.expression,
    noise.fe_detail_v.expression,
  }
  local saw_basis = false
  for _, expression in ipairs(warp_sources) do
    if expression:find("basis_noise", 1, true) then
      saw_basis = true
    end
  end
  ok(saw_basis, "fine warp uses basis_noise")
  contains(noise.fe_warp_mid_u.expression, "fe_lon_raw",
    "mid warp uses unwrapped longitude")
  ok(noise.fe_warp_mid_u.expression:find("fe_u0", 1, true) == nil,
    "mid warp must not use wrapped coarse index")
  contains(noise.fe_detail_amp.expression, "fe_scale", "detail fade scale")
  contains(noise.fe_detail_amp.expression, "360", "detail width/360")
  ok(noise.fe_detail_amp.expression:find("45.5111", 1, true) == nil,
    "detail amplitude must not hardcode old reference scale")
  contains(noise.fe_warp_len.expression, "sqrt", "warp length bound")
  contains(noise.fe_warp_scale.expression, "0.38", "warp amplitude cap")
  contains(noise.fe_u.expression, "64", "fine u period")
  contains(noise.fe_v.expression, "31", "fine v clamp")

  contains(noise.fe_d_box.expression, "fe_xmin", "d_box xmin")
  contains(noise.fe_d_box.expression, "fe_xmax - 1", "d_box xmax half-open")
  contains(noise.fe_d_box.expression, "floor(x)", "d_box integer x")
  contains(noise.fe_elevation_earth.expression, "fe_d_box < 0",
    "elevation box")
  contains(noise.fe_elevation_earth.expression, "-50", "outside elevation")
  contains(noise.fe_elevation_earth.expression, "fe_use_oom < 0.5",
    "deepwater mode transition")
  contains(noise.fe_elevation_earth.expression, "-1.2", "shallow edge")
  equals(noise.fe_elevation_earth.intended_property, "elevation",
    "intended elevation property")
  contains(noise.fe_natural_elevation.expression, "clamp(",
    "fine saturating ramp")
  contains(noise.fe_natural_elevation.expression, "fe_earth_fine",
    "fine score input")
  contains(noise.fe_natural_elevation.expression, "-4",
    "deep ocean reaches below -3")
  ok(noise.fe_natural_elevation.expression:find("-2.5", 1, true) == nil,
    "old -2.5 ocean clamp removed")

  contains(noise.fe_spawn_radius.expression, "172 + 12",
    "irregular radius")
  contains(noise.fe_spawn_floor.expression, "184", "island outer radius")
  contains(noise.fe_spawn_floor.expression, "32", "dry core radius")
  contains(noise.fe_spawn_floor.expression, "2.5", "dry core floor")
  contains(noise.fe_pond_dist.expression, "- 44", "pond center x")
  contains(noise.fe_pond_dist.expression, "- 12", "pond center y")
  contains(noise.fe_pond_depth.expression, "- 9", "pond radius")
  contains(noise.fe_elevation_composed.expression, "fe_spawn_assist > 0.5",
    "assist bypass")
  contains(noise.fe_spawn_assisted_elevation.expression, "fe_pond_dist < 9",
    "pond carve")
  equals(noise.fe_spawn_assisted_elevation.expression:find(
    "fe_spawn_floor", 1, true) ~= nil, true, "elevation uses shared floor")

  ok(noise.fe_starting_lake_mask.expression:find(
    "fe_earth_exempt", 1, true) == nil,
    "mask expression must not depend on exemption")
  ok(noise.fe_starting_lake_mask.expression:find(
    "fe_original_lake_mask", 1, true) == nil,
    "mask expression must not depend on original mask")
  contains(noise.fe_starting_lake_mask.expression, "fe_d_box < 0",
    "mask box")
  contains(noise.fe_starting_lake_mask.expression, "fe_earth_mask",
    "mask earth")
  contains(noise.fe_earth_mask.expression, "fe_pond_dist < 9",
    "mask excludes pond")
  contains(noise.fe_earth_mask.expression, "fe_coarse_land",
    "mask uses coarse model")
  contains(noise.fe_earth_mask.expression, "fe_spawn_floor_mask",
    "mask uses shared floor")
  contains(noise.fe_spawn_floor_mask.expression, "clamp(fe_spawn_floor",
    "shared floor mask")
  contains(noise.fe_coarse_land.expression, "fe_earth_coarse",
    "coarse land score")
  ok(noise.fe_starting_lake_mask.expression:find("fe_earth_fine", 1, true)
    == nil, "mask must not reference fine model")
  ok(noise.fe_starting_lake_mask.expression:find("fe_u", 1, true) == nil,
    "mask must not reference fine u")

  local out_of_map = data.raw.tile["out-of-map"]
  contains(out_of_map.autoplace.probability_expression, "fe_oom_enabled",
    "out-of-map gate")
  contains(out_of_map.autoplace.probability_expression,
    "fe_d_box < 0", "out-of-map box")
  contains(out_of_map.autoplace.probability_expression,
    "fe_earth_exempt < 0.5", "out-of-map exempt guard")
  contains(out_of_map.autoplace.probability_expression, "inf",
    "out-of-map probability")
  equals(noise.fe_oom_enabled.expression, "0", "named out-of-map key default off")
  equals(props.fe_oom_enabled, string.format("%.17g", computed.fe_use_oom),
    "planet freezes out-of-map key numerically")
  local tile_settings = data.raw.planet.nauvis.map_gen_settings
    .autoplace_settings.tile.settings
  ok(type(tile_settings["out-of-map"]) == "table",
    "out-of-map tile setting added")

  local default_props = data.raw["map-gen-presets"].default["default"]
    .basic_settings.property_expression_names
  equals(default_props.fe_earth_exempt, nil, "default preset untouched")
  equals(default_props.starting_resources_lake_mask, nil,
    "default preset mask untouched")
  local rich_props = data.raw["map-gen-presets"].default["rich-resources"]
    .basic_settings.property_expression_names
  equals(rich_props.fe_earth_exempt, nil, "implicit preset not exempt")
  equals(rich_props.starting_resources_lake_mask, nil,
    "implicit preset mask untouched")
  local island_props = data.raw["map-gen-presets"].default.island
    .basic_settings.property_expression_names
  equals(island_props.fe_earth_exempt, "1", "island preset exempt")
  equals(island_props.elevation, "elevation_island",
    "island explicit elevation preserved")
  equals(island_props.starting_resources_lake_mask, "fe_original_lake_mask",
    "island mask uses original")
  local ribbon_props = data.raw["map-gen-presets"].default["ribbon-world"]
    .basic_settings.property_expression_names
  equals(ribbon_props.fe_earth_exempt, "1", "ribbon preset exempt")
  equals(ribbon_props.starting_resources_lake_mask, "keep_mask",
    "ribbon explicit mask preserved")
end

-- Alternate boundary/assist configuration.
do
  local data = load_data(stub_model, {
    ["f-earth-boundary-tile"] = "deepwater",
    ["f-earth-spawn-assist"] = false,
  })
  local props = data.raw.planet.nauvis.map_gen_settings
    .property_expression_names
  equals(props.fe_use_oom, string.format("%.17g", 0),
    "deepwater boundary saved flag")
  equals(props.fe_spawn_assist, string.format("%.17g", 0),
    "assist off saved flag")
  equals(props.fe_oom_enabled, string.format("%.17g", 0),
    "deepwater freezes out-of-map key off")
  equals(data.raw.tile["out-of-map"].autoplace ~= nil, true,
    "out-of-map autoplace registered in deepwater mode")
end

-- Requested scale is distinct from assisted/clamped actual scale.
do
  local data = load_data(stub_model, {
    ["f-earth-scale"] = 30,
    ["f-earth-spawn-preset"] = "custom",
    ["f-earth-spawn-lat"] = 85,
    ["f-earth-spawn-lon"] = 0,
    ["f-earth-lat-north"] = 85,
    ["f-earth-lat-south"] = -60,
  })
  local noise = new_prototypes(data)
  local props = data.raw.planet.nauvis.map_gen_settings
    .property_expression_names
  equals(props.fe_requested_scale, string.format("%.17g", 30),
    "polar requested scale frozen")
  equals(noise.fe_requested_scale.expression, string.format("%.17g", 30),
    "polar requested scale scalar")
  equals(props.fe_scale, string.format("%.17g", 38.4),
    "polar actual scale boosted")
  equals(noise.fe_scale.expression, string.format("%.17g", 38.4),
    "polar actual scale prototype")
end

-- Missing startup scale falls back to config.defaults.
do
  package.loaded["prototypes.generated.earth"] = stub_model
  local saved_data, saved_settings = data, settings
  local fixture = make_data()
  data = fixture
  settings = { startup = {} }
  dofile("f-earth/data.lua")
  local props = fixture.raw.planet.nauvis.map_gen_settings
    .property_expression_names
  equals(props.fe_requested_scale,
    string.format("%.17g", config.defaults["f-earth-scale"]),
    "default requested scale fallback")
  data, settings = saved_data, saved_settings
end

-- Locale integration for the bilingual scale notice.
do
  local function read_file(path)
    local handle = assert(io.open(path, "rb"))
    local content = handle:read("*a")
    handle:close()
    return content
  end
  local en = read_file("f-earth/locale/en/f-earth.cfg")
  local zh = read_file("f-earth/locale/zh-CN/f-earth.cfg")
  for _, text in ipairs({ en, zh }) do
    contains(text, "[f-earth]", "locale section")
    contains(text, "scale-adjusted=", "locale scale notice")
    contains(text, "__1__", "locale requested arg")
    contains(text, "__2__", "locale actual arg")
    contains(text, "[mod-setting-name]", "existing settings locale retained")
  end
end

-- Control stage: storage only, saved request vs saved actual, exemption guard.
do
  package.loaded["prototypes.generated.earth"] = nil
  local registered = {}
  local handler
  defines = { events = { on_player_created = 91, on_tick = 1 } }
  script = {
    on_event = function(event, callback)
      registered[#registered + 1] = event
      handler = callback
    end,
  }
  storage = {}
  global = nil
  settings = { startup = { ["f-earth-scale"] = { value = 999 } } }
  dofile("f-earth/control.lua")
  equals(#registered, 1, "only one control event registered")
  equals(registered[1], defines.events.on_player_created,
    "only on_player_created registered")
  ok(type(handler) == "function", "control handler captured")

  local function invoke(player_index, properties)
    local messages = {}
    local player = {
      index = player_index,
      print = function(message)
        messages[#messages + 1] = message
      end,
    }
    game = {
      surfaces = {
        nauvis = {
          map_gen_settings = {
            property_expression_names = properties,
          },
        },
      },
      players = { [player_index] = player },
    }
    handler({ player_index = player_index })
    return messages
  end

  local unadjusted = {
    fe_scale = string.format("%.17g", 450.0),
    fe_requested_scale = string.format("%.17g", 450.0),
  }
  equals(#invoke(1, unadjusted), 0,
    "no notice when saved request matches actual despite changed startup")

  local adjusted = {
    fe_scale = string.format("%.17g", 38.4),
    fe_requested_scale = string.format("%.17g", 30.0),
    fe_earth_exempt = "0",
  }
  local before_scale, before_request = adjusted.fe_scale, adjusted.fe_requested_scale
  local first = invoke(1, adjusted)
  equals(#first, 1, "one scale notice for adjusted scale")
  equals(first[1][1], "f-earth.scale-adjusted", "notice localisation key")
  equals(first[1][2], "30", "notice saved requested scale")
  equals(first[1][3], "38.4", "notice saved actual scale")
  equals(adjusted.fe_scale, before_scale, "control must not rewrite saved scale")
  equals(adjusted.fe_requested_scale, before_request,
    "control must not rewrite saved request")
  equals(#invoke(1, adjusted), 0, "notice shown only once per player")
  equals(storage.fe_scale_notice[1], true, "notice recorded in storage")
  local second_player = invoke(2, adjusted)
  equals(#second_player, 1, "new player receives one notice")

  local exempt = {
    fe_scale = string.format("%.17g", 38.4),
    fe_requested_scale = string.format("%.17g", 30.0),
    fe_earth_exempt = "1",
  }
  equals(#invoke(3, exempt), 0, "exempt preset receives no scale notice")
  equals(#invoke(4, { fe_scale = "38.4" }), 0,
    "old save without requested prop is silent")
  equals(#invoke(5, { fe_lon0 = "0" }), 0,
    "old save without saved props is silent")
  ok(global == nil, "control must not create or assign a global table")
end

print(string.format("world tests passed: %d assertions", passed))
