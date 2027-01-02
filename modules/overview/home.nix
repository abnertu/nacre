# The overview configuration, deployed with the graphical-session switch that
# starts its unit (modules/graphical-session/home.nix).
{
  lib,
  pkgs,
  formaConfig,
  ...
}:
let
  baseline = import ../../lib/baseline.nix lib;
  inherit (formaConfig.desktop) overview paths;
in
lib.mkIf overview.enable {
  # The key stays `quickshell`, so a machine's replacement of it keeps working.
  xdg.configFile.quickshell = {
    source = baseline.value (
      import ./configuration.nix {
        inherit pkgs;
        inherit (paths) bin;
        inherit (overview) layout;
      }
    );
    recursive = baseline.value true;
  };
}
