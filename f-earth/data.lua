local bounds = require("prototypes.bounds")
local terrain = require("prototypes.terrain")
local earth = require("prototypes.generated.earth")

terrain.apply(data, earth, bounds.compute(settings.startup))
