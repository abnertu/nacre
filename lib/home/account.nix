# One login account as homes see it: `modules` lists its enabled switches
# while the desktop is enabled, `profiles` its enabled profiles, and
# `homeConfig` its Home Manager overrides.
{
  lib,
  # The checked configuration.
  config,
  username,
}:
let
  selected = values: builtins.attrNames (lib.filterAttrs (_: value: value.enable) values);
  account = config.users.users.${username};
in
(builtins.removeAttrs account [ "home" ])
// {
  profiles = selected account.profiles;
  modules = lib.optionals config.desktop.enable (selected account.modules);
  homeConfig = account.home;
  sources = {
    neovim = account.sources.neovim or null;
    hyprland = account.sources.hyprland or null;
  };
  development = {
    neovimPath = account.development.neovimPath or null;
    hyprlandPath = account.development.hyprlandPath or null;
  };
}
