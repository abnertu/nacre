-- Load each compositor owner in the declared setup order.
---@class Hyprconf.Module
---@field setup fun()

---@class Hyprconf
---@field setup fun()
local M = {}

---@type string[]
local modules = {
  "hyprconf.session.env",
  "hyprconf.session.monitors",
  "hyprconf.session.autostart",
  "hyprconf.compositor.options",
  "hyprconf.input.gestures",
  "hyprconf.compositor.animations",
  "hyprconf.input.binds",
  "hyprconf.compositor.rules",
}

---@return nil
function M.setup()
  for _, name in ipairs(modules) do
    require(name).setup()
  end
end

return M
