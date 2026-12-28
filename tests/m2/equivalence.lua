-- Standalone QA probe: sample native tile fields at fixed in-bounds points.
local points = require("points")
local PARAM_KEYS = {
  "fe_lon0", "fe_lat0", "fe_scale", "fe_requested_scale",
  "fe_xmin", "fe_xmax", "fe_ymin", "fe_ymax",
  "fe_use_oom", "fe_oom_enabled", "fe_spawn_assist",
}

script.on_init(function()
  local surface = game.surfaces.nauvis
  local settings = surface.map_gen_settings
  local props = settings.property_expression_names or {}
  local native = props.fe_atlas_active ~= nil
      and tonumber(props.fe_scale) == nil
  local params = {}
  if native then
    local keys = {}
    for _, key in ipairs(PARAM_KEYS) do
      if key ~= "fe_use_oom" and key ~= "fe_spawn_assist" then
        keys[#keys + 1] = key
      end
    end
    local observed = surface.calculate_tile_properties(keys, {{0, 0}})
    for _, key in ipairs(keys) do
      local value = observed[key] and observed[key][1]
      assert(type(value) == "number" and value == value,
             "missing observed property " .. key)
      params[key] = value
    end
  else
    for _, key in ipairs(PARAM_KEYS) do
      local value = tonumber(props[key])
      assert(value ~= nil, "missing observed property " .. key)
      params[key] = value
    end
  end
  local engine = script.active_mods["base"]
  assert(engine ~= nil and engine ~= "", "missing engine version")
  local xmin, xmax = params.fe_xmin, params.fe_xmax
  local ymin, ymax = params.fe_ymin, params.fe_ymax
  assert(xmax > xmin and ymax > ymin and #points > 0,
         "empty or invalid sample set")
  local fields = {"fe_earth_fine", "elevation", "fe_earth_coarse"}
  local rows = {}
  for first = 1, #points, 1000 do
    local block = {}
    for i = first, math.min(first + 999, #points) do
      local x, y = points[i][1], points[i][2]
      assert(xmin <= x and x < xmax and ymin <= y and y < ymax,
             "sample outside half-open box: " .. x .. "," .. y)
      block[#block + 1] = points[i]
    end
    rows[#rows + 1] = helpers.table_to_json(
      surface.calculate_tile_properties(fields, block))
  end
  helpers.write_file("values.txt", table.concat(rows, "\n"), false)
  helpers.write_file("meta.json", helpers.table_to_json({
    engine_version = tostring(engine),
    fearth_version = tostring(script.active_mods["f-earth"] or ""),
    native = native,
    seed = settings.seed,
    params = params,
    samples = #points,
    fields = fields,
  }), false)
end)
