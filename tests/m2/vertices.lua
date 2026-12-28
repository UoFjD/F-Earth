-- Offline QA only. Find integer grid points that actually enter a vertex box.
local input = require("vertices")

script.on_init(function()
  local s = game.surfaces.nauvis
  local p = s.calculate_tile_properties(
    {"fe_scale","fe_lon0","fe_lat0","fe_xmin","fe_xmax","fe_ymin","fe_ymax"}, {{0,0}})
  local scale, lon, lat = p.fe_scale[1], p.fe_lon0[1], p.fe_lat0[1]
  local xmin, xmax = p.fe_xmin[1], p.fe_xmax[1] - 1
  local ymin, ymax = p.fe_ymin[1], p.fe_ymax[1] - 1
  -- Stages 1..3 total at most 0.0356 degrees, capped at 900 tiles/degree.
  -- Stage 4 is capped at 0.43 tile. Pad by two tiles for float rounding.
  local pad = math.ceil(0.0356 * math.min(900, scale) + 0.43 + input.radius * scale) + 2
  local hits, points, queries = {}, {}, 0
  for _, vertex in ipairs(input.vertices) do
    local u, v = vertex[1], vertex[2]
    local cy = math.floor((lat - v) * scale + 0.5)
    local top, bottom = math.max(ymin, cy - pad), math.min(ymax, cy + pad)
    for wrap = -1, 1 do
      local cx = math.floor((u + 360 * wrap - lon) * scale + 0.5)
      local left, right = math.max(xmin, cx - pad), math.min(xmax, cx + pad)
      if left <= right and top <= bottom then
        local n = 0
        for y = top, bottom do
          for x = left, right do
            n = n + 1
            local point = points[n] or {}
            point[1], point[2] = x, y
            points[n] = point
          end
        end
        for i = #points, n + 1, -1 do points[i] = nil end
        queries = queries + n
        local warp = s.calculate_tile_properties({"fe_bend_fe_lon","fe_bend_fe_lat"}, points)
        local xs, ys = warp.fe_bend_fe_lon, warp.fe_bend_fe_lat
        assert(#xs == n and #ys == n)
        for i = 1, n do
          if math.abs(xs[i] - u) <= input.radius and math.abs(ys[i] - v) <= input.radius then
            hits[#hits+1] = {points[i][1], points[i][2]}
          end
        end
      end
    end
  end
  helpers.write_file("scan.json", helpers.table_to_json({
    seed=s.map_gen_settings.seed, scale=scale, pad=pad, queries=queries, hits=hits
  }))
end)
