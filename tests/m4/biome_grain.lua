-- Synthetic noise calls. No AB assets or source are required for this check.
local function sample(seed, octaves)
  return "multioctave_noise{x=x,seed1 = " .. seed .. ", octaves=" .. octaves .. ",y=y}"
end
local function tile(expression, subgroup)
  return {subgroup = subgroup or "alien-biome-tiles",
          autoplace = {probability_expression = expression}}
end
local tiles = {["water-mud"]={},deepwater={}, absent={subgroup="alien-biome-tiles"}}
local existing = {
  non_ab = tile(sample(1001,6),"other"),
  nested = tile("quick_" .. sample(1001,6)),
  different = tile(sample(1001,3)),
  outside = tile(sample(7,6)),
  dynamic = tile(sample("map_seed",6)),
  nonstring = tile(7),
}
local originals = {}
for k,t in pairs(existing) do
  tiles[k]=t
  originals[k]=t.autoplace.probability_expression
end
for i=1,156 do tiles[i]=tile("42 + " .. sample(1000+i,6)) end
data={raw={tile=tiles,tree={}}}
local install = assert(loadfile("atlas/biomes.lua"))()
local defs = {}
local function define(name, expr) defs[name] = expr end
local options = install(define)
assert(not defs.fe_ab_surface:find("fe_volcano"), "no volcanic tiles enabled")
assert(not options.temperature:find("volcano"), "geothermal heat leaked to air")
for k,value in pairs(originals) do
  assert(tiles[k].autoplace.probability_expression==value,"unexpected edit: "..k)
end
local channels, variants = {}, {}
for i=1,156 do
  local expr = tiles[i].autoplace.probability_expression
  assert(expr:match("^42 %+ if%(fe_atlas_active,"), "missing Earth gate")
  local ending = ", " .. sample(1000+i,6) .. ")"
  assert(expr:sub(-#ending)==ending,"other surfaces lost their original noise")
  local active=expr:sub(1,-#ending-1)
  assert(not variants[active],"duplicate tile mix")
  variants[active]=true
  for n in active:gmatch("seed1%s*=%s*(%d+)") do channels[n]=true end
end
local count=0
for _ in pairs(channels) do count=count+1 end
assert(count==16, "expected sixteen shared fields")
local active = tile(sample(1110,6))
data.raw.tile = {["water-mud"]={}, ["volcanic-orange-heat-3"]=active}
options = install(define)
assert(defs.fe_ab_surface:find("fe_volcano") and defs.fe_ab_surface:find("fe_atlas_active"))
assert(active.autoplace.local_expressions.temperature=="fe_ab_surface")
assert(not options.temperature:find("volcano"))
print("AB grain: 156 distinct mixes, 16 fields, fallbacks preserved")
