-- Test-only control: add short wavelengths to the unchanged 0.2.1 polygon model.
assert(mods["f-earth"] == "0.2.1", "use the original vector package for this control")
local locals = data.raw["noise-expression"].fe_earth_fine.local_expressions
locals.vu = locals.fe_lon
locals.vv = "fe_lat0 - floor(y) / fe_scale"
locals.vfade = "clamp(min(180 - abs(vu), 90 - abs(vv)) / 0.5, 0, 1)"

local function axis(coord, seed)
  local function noise(wavelength, n)
    local w = "(" .. wavelength .. " / fe_scale)"
    return "clamp(basis_noise(vu / " .. w .. ", vv / " .. w .. ", map_seed, " .. n .. ", 1, 1), -1, 1)"
  end
  return coord .. " + vfade * ((0.7 / fe_scale) * " .. noise(9, seed) ..
      " + (0.25 / fe_scale) * " .. noise(4.5, seed + 2) .. ")"
end
locals.fe_lon = axis("vu", 8821)
locals.fe_lat = axis("vv", 8822)
