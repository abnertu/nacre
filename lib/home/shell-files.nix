# Default configuration for the base profile's terminal tools; btop selects
# the theme Noctalia writes when the desktop runs. Sources are defaults:
# a machine's home module replaces one with its own.
{ lib, ... }:
let
  baseline = (import ../baseline.nix lib).value;
  sourceRoot = ../../files/home;
in
{
  xdg.configFile = lib.genAttrs [ "btop" "fastfetch" ] (name: {
    source = baseline (sourceRoot + "/.config/${name}");
    recursive = baseline true;
  });
  # Powerlevel10k's prompt; without it p10k starts its configuration wizard.
  home.file.".p10k.zsh".source = baseline (sourceRoot + "/.p10k.zsh");
}
