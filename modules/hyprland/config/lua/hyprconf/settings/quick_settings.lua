return {
  item = {
    { label = "Edit Apps, Paths & Devices", kind = "edit", path = "lua/hyprconf/context.lua" },
    { label = "Edit Environment Variables", kind = "edit", path = "lua/hyprconf/session/env.lua" },
    { label = "Edit Keybinds", kind = "edit", path = "lua/hyprconf/input/binds.lua" },
    { label = "Edit Autostart", kind = "edit", path = "lua/hyprconf/settings/autostart.lua" },
    { label = "Edit Window Rules", kind = "edit", path = "lua/hyprconf/compositor/rules.lua" },
    {
      label = "Edit Appearance & Input",
      kind = "edit",
      path = "lua/hyprconf/compositor/options.lua",
    },
    { label = "Edit Animation Profiles", kind = "edit", path = "profiles/animation" },
    { label = "Edit Default Profiles", kind = "edit", path = "lua/hyprconf/settings/profiles.lua" },
    {
      label = "GTK Settings (nwg-look)",
      kind = "exec",
      command = "nwg-look",
      require = "nwg-look",
    },
    { label = "QT Apps Settings (qt6ct)", kind = "exec", command = "qt6ct", require = "qt6ct" },
    { label = "QT Apps Settings (qt5ct)", kind = "exec", command = "qt5ct", require = "qt5ct" },
    {
      label = "Choose Hyprland Animations",
      kind = "action",
      command = "profile-selector animation",
    },
    { label = "Choose Monitor Profiles", kind = "action", command = "profile-selector monitor" },
    { label = "Search for Keybinds", kind = "action", command = "keybinds" },
    { label = "Toggle Game Mode", kind = "action", command = "game-mode" },
    { label = "Rainbow Borders Mode", kind = "action", command = "rainbow-menu" },
  },
}
