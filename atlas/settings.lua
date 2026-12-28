for i, feature in ipairs({"rivers", "canals", "river-fords", "climate", "mountains", "resources"}) do
  data:extend({{
    type = "bool-setting",
    name = "f-earth-" .. feature,
    setting_type = "startup",
    default_value = true,
    order = "f-" .. i,
  }})
end
