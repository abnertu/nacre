-- profile: Layered Wind
-- Declare the animation profile settings.
-- credit https://github.com/mahaveergurjar

local profile = require("hyprconf.profiles")

profile.apply_animation({
  enabled = true,
  curves = {
    { name = "wind", points = { { 0.05, 0.9 }, { 0.1, 1.05 } } },
    { name = "winIn", points = { { 0.1, 1.1 }, { 0.1, 1.1 } } },
    { name = "winOut", points = { { 0.3, -0.3 }, { 0, 1 } } },
    { name = "liner", points = { { 1, 1 }, { 1, 1 } } },
    { name = "md3_standard", points = { { 0.2, 0 }, { 0, 1 } } },
    { name = "md3_decel", points = { { 0.05, 0.7 }, { 0.1, 1 } } },
    { name = "md3_accel", points = { { 0.3, 0 }, { 0.8, 0.15 } } },
    { name = "overshot", points = { { 0.05, 0.9 }, { 0.1, 1.1 } } },
    { name = "crazyshot", points = { { 0.1, 1.5 }, { 0.76, 0.92 } } },
    { name = "hyprnostretch", points = { { 0.05, 0.9 }, { 0.1, 1 } } },
    { name = "menu_decel", points = { { 0.1, 1 }, { 0, 1 } } },
    { name = "menu_accel", points = { { 0.38, 0.04 }, { 1, 0.07 } } },
    { name = "easeInOutCirc", points = { { 0.85, 0 }, { 0.15, 1 } } },
    { name = "easeOutCirc", points = { { 0, 0.55 }, { 0.45, 1 } } },
    { name = "easeOutExpo", points = { { 0.16, 1 }, { 0.3, 1 } } },
    { name = "softAcDecel", points = { { 0.26, 0.26 }, { 0.15, 1 } } },
    { name = "md2", points = { { 0.4, 0 }, { 0.2, 1 } } },
  },
  animations = {
    { leaf = "border", enabled = true, speed = 1, bezier = "liner" },
    {
      leaf = "borderangle",
      enabled = true,
      speed = 30,
      bezier = "liner",
      style = "once",
    },
    {
      leaf = "windows",
      enabled = true,
      speed = 6,
      bezier = "wind",
      style = "slide",
    },
    {
      leaf = "windowsIn",
      enabled = true,
      speed = 6,
      bezier = "winIn",
      style = "slide",
    },
    {
      leaf = "windowsOut",
      enabled = true,
      speed = 5,
      bezier = "winOut",
      style = "slide",
    },
    {
      leaf = "windowsMove",
      enabled = true,
      speed = 5,
      bezier = "wind",
      style = "slide",
    },
    { leaf = "fade", enabled = true, speed = 3, bezier = "md3_decel" },
    {
      leaf = "layersIn",
      enabled = true,
      speed = 3,
      bezier = "menu_decel",
      style = "slide",
    },
    { leaf = "layersOut", enabled = true, speed = 1.6, bezier = "menu_accel" },
    { leaf = "fadeLayersIn", enabled = true, speed = 2, bezier = "menu_decel" },
    {
      leaf = "fadeLayersOut",
      enabled = true,
      speed = 4.5,
      bezier = "menu_accel",
    },
    {
      leaf = "workspaces",
      enabled = true,
      speed = 7,
      bezier = "menu_decel",
      style = "slide",
    },
    { leaf = "workspaces", enabled = true, speed = 5, bezier = "wind" },
    {
      leaf = "specialWorkspace",
      enabled = true,
      speed = 3,
      bezier = "md3_decel",
      style = "slidefadevert 15%",
    },
    {
      leaf = "specialWorkspace",
      enabled = true,
      speed = 3,
      bezier = "md3_decel",
      style = "slidevert",
    },
  },
})
