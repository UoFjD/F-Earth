"""Test-only omissions in the temporary probe mod. Nothing is injected into F-Earth."""

# Each edit operates on the final prototype registry, after the unmodified
# F-Earth ZIP has loaded. Never write inside the mod or a player's mod folder.
EDITS = {
    "coast": """
n.fe_earth_fine.expression="if(fe_earth_coarse > 0, 1, -1)"
n.fe_earth_fine.local_expressions=nil""",
    "snow": 'n.fe_ab_ground_heat.expression="fe_ab_heat"',
    "volcanoes": 'n.fe_volcano.expression="0" n.fe_volcano.local_expressions=nil',
    "rivers": 'n.fe_river_cut.expression="100"',
    "canals": 'n.fe_canal_cut.expression="100"',
    "fords": 'data.raw.tile["water-shallow"].autoplace.probability_expression="-inf"',
    "climate": """
for _,k in ipairs({"temperature","moisture","aux"}) do p[k]="fe_original_"..k end""",
    "mountains": """
for _,k in ipairs({"cliffiness","cliff_elevation"}) do p[k]="fe_original_"..k end""",
    "resources": """
for _,ore in ipairs({"iron-ore","copper-ore","coal","crude-oil","uranium-ore","stone"}) do
  p["default-"..ore.."-patches"]=nil
  p["entity:"..ore..":richness"]=nil
end""",
}


def omit(mods, names):
    removed = set(names)
    if not removed:
        return
    if "rivers" in removed:
        removed.add("fords")
    target = mods / "fe-probe_0.1.0" / "data-final-fixes.lua"
    code = ['local n=data.raw["noise-expression"]',
            'local p=data.raw.planet.nauvis.map_gen_settings.property_expression_names']
    code.extend(EDITS[name] for name in sorted(removed))
    if "resources" in removed:
        code.append('if n.fe_oil_start then n.fe_oil_start.expression="0" end')
        code.append('if p["entity:crude-oil:probability"]=="fe_oil_probability" then '
                    'p["entity:crude-oil:probability"]=nil end')
    with target.open("x", encoding="utf-8") as f:
        f.write("\n".join(code)+"\n")
