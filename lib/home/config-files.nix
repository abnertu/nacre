# Default desktop configuration: the terminal, cava, toolkit theming that follows
# Noctalia's palette and Electron's Wayland flags.
# Sources are defaults: a machine's home module replaces one with its own.
{
  config,
  lib,
  ...
}:
let
  baseline = (import ../baseline.nix lib).value;
  sourceRoot = ../../files/home;
  directory = name: {
    source = baseline (sourceRoot + "/.config/${name}");
    recursive = baseline true;
  };
  file = name: { source = baseline (sourceRoot + "/.config/${name}"); };
  # qt5ct and qt6ct need an absolute path to the palette Noctalia generates.
  qtConfig =
    version:
    builtins.replaceStrings [ "@configHome@" ] [ config.xdg.configHome ] (
      builtins.readFile (sourceRoot + "/.config/qt${version}ct/qt${version}ct.conf")
    );
in
{
  xdg.configFile = lib.genAttrs [ "cava" "ghostty" "gtk-3.0" "gtk-4.0" "swappy" ] directory // {
    "qt5ct/qt5ct.conf".text = baseline (qtConfig "5");
    "qt6ct/qt6ct.conf".text = baseline (qtConfig "6");
    "electron-flags.conf" = file "electron-flags.conf";
  };
}
