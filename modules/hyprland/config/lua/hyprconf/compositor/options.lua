-- Declare input, layout and appearance options for the compositor.
local colors = require("hyprconf.compositor.colors")
local ctx = require("hyprconf.context")
local fs = require("hyprconf.util.fs")

---@class Hyprconf.Options
---@field setup fun()
local M = {}

---@return nil
function M.setup()
  hl.config({
    general = {
      border_size = 1,
      gaps_in = 6,
      gaps_out = 12,
      resize_on_border = true,
      layout = "scrolling",
    },

    decoration = {
      rounding = 16,
      rounding_power = 2,
      active_opacity = 1.0,
      inactive_opacity = 0.9,
      fullscreen_opacity = 1.0,
      dim_inactive = true,
      dim_strength = 0.1,
      dim_special = 0.8,
      shadow = {
        enabled = true,
        range = 5,
        render_power = 2,
        color = colors.get("color12"),
        color_inactive = colors.get("color10"),
      },
      blur = {
        enabled = true,
        size = 5,
        passes = 2,
        ignore_opacity = true,
        new_optimizations = true,
        special = true,
        popups = true,
        vibrancy = 0.1696,
      },
    },

    input = {
      kb_layout = "us",
      repeat_rate = 50,
      repeat_delay = 300,
      sensitivity = 0,
      numlock_by_default = true,
      left_handed = false,
      follow_mouse = 1,
      float_switch_override_focus = false,
      touchpad = {
        disable_while_typing = true,
        natural_scroll = true,
        clickfinger_behavior = false,
        middle_button_emulation = false,
        tap_to_click = true,
        drag_lock = false,
      },
      touchdevice = { enabled = true },
      tablet = { transform = 0, left_handed = false },
    },

    gestures = {
      workspace_swipe_distance = 500,
      workspace_swipe_invert = true,
      workspace_swipe_min_speed_to_force = 30,
      workspace_swipe_cancel_ratio = 0.5,
      workspace_swipe_create_new = true,
      workspace_swipe_forever = true,
    },

    dwindle = {
      preserve_split = true,
    },

    master = {
      new_status = "master",
      new_on_top = true,
      mfact = 0.5,
    },

    scrolling = {
      column_width = 0.5,
      fullscreen_on_one_column = true,
      explicit_column_widths = "0.333, 0.5, 0.667, 1.0",
      follow_focus = false,
      focus_fit_method = 1,
      wrap_focus = false,
      wrap_swapcol = false,
    },

    misc = {
      disable_hyprland_logo = true,
      disable_splash_rendering = true,
      vrr = 2,
      mouse_move_enables_dpms = true,
      enable_swallow = false,
      swallow_regex = "^(com\\.mitchellh\\.ghostty)$",
      focus_on_activate = false,
      initial_workspace_tracking = 0,
      middle_click_paste = false,
      enable_anr_dialog = true,
      anr_missed_pings = 15,
      allow_session_lock_restore = true,
      on_focus_under_fullscreen = 1,
    },

    binds = {
      workspace_back_and_forth = false,
      allow_workspace_cycles = false,
      hide_special_on_workspace_change = true,
      pass_mouse_when_bound = false,
    },

    xwayland = {
      enabled = true,
      force_zero_scaling = true,
    },

    render = { direct_scanout = 0 },

    cursor = {
      sync_gsettings_theme = true,
      no_hardware_cursors = 1,
      enable_hyprcursor = true,
      warp_on_change_workspace = 2,
      no_warps = true,
    },

    animations = { enabled = true, workspace_wraparound = false },
  })

  -- Keep a toggled-off touchpad off across reloads.
  local touchpad = fs.read(ctx.touchpad_state)
  hl.device({
    name = ctx.touchpad_device,
    enabled = not (touchpad and touchpad:match("^false")),
  })
end

return M
