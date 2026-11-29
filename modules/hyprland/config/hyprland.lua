-- Load the compositor declarations and apply the generated theme last.
---@type string
local config_dir = (debug.getinfo(1, "S").source:sub(2):match("(.+)/[^/]+$")) or "."

package.path = table.concat({
  config_dir .. "/lua/?.lua",
  config_dir .. "/lua/?/init.lua",
  config_dir .. "/?.lua",
  package.path,
}, ";")

local theme = require("hyprconf.compositor.theme")
theme.reload()
require("hyprconf").setup()

-- Noctalia looks for require("noctalia") in this file before adding its own include.
theme.current().apply_theme()
