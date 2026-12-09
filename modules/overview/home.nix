# The overview configuration, deployed with the graphical-session switch that
# starts its unit (modules/graphical-session/home.nix).
{
  lib,
  pkgs,
  nacreConfig,
  ...
}:
let
  baseline = (import ../../lib/baseline.nix lib).value;
  # The overview runs hyprctl from the platform's program directory.
  quickshell = pkgs.runCommand "quickshell-configuration" { } ''
    mkdir "$out"
    cp -r ${./config} "$out/overview"
    chmod -R u+w "$out"
    substituteInPlace "$out/overview/services/HyprlandQuery.qml" \
      --replace-fail /usr/bin/hyprctl ${nacreConfig.desktop.paths.bin}/hyprctl
  '';
in
lib.mkIf nacreConfig.desktop.overview.enable {
  # The key stays `quickshell`, so a machine's replacement of it keeps working.
  xdg.configFile.quickshell = {
    source = baseline quickshell;
    recursive = baseline true;
  };
}
