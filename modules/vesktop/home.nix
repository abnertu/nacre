{
  config,
  lib,
  pkgs,
  capabilities,
  ...
}:
let
  defaults = ../../files/home/.config/vesktop;
  target = "${config.xdg.configHome}/vesktop";
in
lib.mkIf capabilities.programs.vesktop.enable {
  # Vesktop saves each JSON file with a rename. Seed the files after Home
  # Manager has removed old links and before the session can start Vesktop.
  home.activation.seedVesktopSettings =
    lib.hm.dag.entryBetween [ "reloadSystemd" ] [ "linkGeneration" ]
      ''
        run ${lib.getExe pkgs.python3} ${./seed-settings.py} ${defaults} ${lib.escapeShellArg target}
      '';
}
