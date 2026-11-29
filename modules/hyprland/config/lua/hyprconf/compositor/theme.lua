-- Load Noctalia's runtime palette or use the checked-in defaults.
local ctx = require("hyprconf.context")

---@class Hyprconf.Theme
---@field colors table<string, string>
---@field apply_theme fun()

local primary = "rgb(7aa2f7)"
local surface = "rgb(1a1b26)"
local on_surface = "rgb(c0caf5)"
local secondary = "rgb(bb9af7)"
local on_secondary = "rgb(16161e)"
local error = "rgb(f7768e)"
local on_error = "rgb(16161e)"

local function apply_theme()
  hl.config({
    general = {
      col = {
        active_border = primary,
        inactive_border = surface,
      },
    },
    group = {
      col = {
        border_active = secondary,
        border_inactive = surface,
        border_locked_active = error,
        border_locked_inactive = surface,
      },

      groupbar = {
        col = {
          active = secondary,
          inactive = surface,
          locked_active = error,
          locked_inactive = surface,
        },
        text_color = on_secondary,
        text_color_inactive = on_surface,
        text_color_locked_active = on_error,
        text_color_locked_inactive = on_surface,
      },
    },
  })
end

---@type Hyprconf.Theme
local fallback = {
  colors = {
    primary = primary,
    surface = surface,
    on_surface = on_surface,
    secondary = secondary,
    on_secondary = on_secondary,
    error = error,
    on_error = on_error,
  },
  apply_theme = apply_theme,
}

---@type Hyprconf.Theme?
local selected
local M = {}

function M.reload()
  selected = fallback
  package.loaded.noctalia = nil
  local pattern = ctx.runtime_config_dir .. "/?.lua"
  if not package.searchpath("noctalia", pattern) then
    return
  end

  local original_path = package.path
  package.path = pattern .. ";" .. original_path
  -- Use require so Hyprland watches the generated file for changes.
  local ok, generated = pcall(require, "noctalia")
  package.path = original_path
  if
    ok
    and type(generated) == "table"
    and type(generated.colors) == "table"
    and type(generated.apply_theme) == "function"
  then
    selected = generated
  end
end

---@return Hyprconf.Theme
function M.current()
  if not selected then
    M.reload()
  end
  return assert(selected)
end

return M
