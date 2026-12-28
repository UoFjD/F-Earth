-- Exercise the host event contract without a persistent Factorio profile.
local handler
defines = {events={on_player_created=1}}
script = {on_event=function(id, fn)
  assert(id == 1 and not handler)
  handler = fn
end}
package.loaded["prototypes.generated.starts"] = {
  regions={{id="oceania", sites={{id="tasmania"}}},
           {id="east_asia", sites={{id="beijing"}, {id="tokyo"}}}}
}
local messages, options = {}, {}
local values = {fe_atlas_active={1}, fe_requested_scale={450}, fe_scale={450},
                fe_03_region={2}, fe_start_index={3}, fe_lon0={139.55}, fe_lat0={35.85}}
game = {
  players={{print=function(msg) messages[#messages+1] = msg end}},
  surfaces={nauvis={
    map_gen_settings={property_expression_names=options},
    calculate_tile_properties=function(keys)
      local output = {}
      for _,k in ipairs(keys) do output[k] = assert(values[k], k) end
      return output
    end
  }}
}
dofile("atlas/control.lua")
local function created()
  messages = {}
  handler{player_index=1}
  return messages[1]
end
options.fe_04_oceania = "fe_random_oceania"
assert(not created(), "inactive random selector should be silent")
options.fe_05_east_asia = "fe_random_east_asia"
assert(created(), "show the selected location for regional random")
assert(messages[1][2][1] == "noise-expression.fe_start_tokyo")
values.fe_03_region = {0}
assert(created()[2][1] == "noise-expression.fe_start_tokyo")
values.fe_start_index = {0}
values.fe_03_region = {-1}
assert(created()[1] == "f-earth.random-land")
values.fe_scale = {390}
created()
assert(#messages == 2)
values.fe_atlas_active = {0}
assert(not created(), "no Earth messages on exempt maps")
print("Native start notices passed")
