-- Noctalia looks for require("noctalia") before adding its own include here.
-- Keep its hooks away from the writable entry point in the source checkout.
local root = debug.getinfo(1, "S").source:sub(2):match("(.+)/[^/]+$") or "."
package.path = root .. "/?.lua;" .. package.path
require("hyprland-source")
