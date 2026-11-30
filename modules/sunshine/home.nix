{
  capabilities,
  config,
  lib,
  pkgs,
  user,
  ...
}:
let
  baseline = import ../../lib/home-baseline.nix lib;
  active = capabilities.desktop.enable && capabilities.programs.sunshine.enable;
  desktopSession = active && builtins.elem "graphical-session" user.modules;
  unit = "app-dev.lizardbyte.app.Sunshine.service";
  dropIn = "systemd/user/${unit}.d/60-nix-config-profile.conf";
  profilePath = lib.escapeShellArg "${config.xdg.configHome}/${dropIn}";
  apps = pkgs.writeText "sunshine-desktop-apps.json" (
    builtins.toJSON {
      env = { };
      apps = [
        {
          name = "Desktop";
          image-path = "desktop.png";
        }
      ];
    }
  );
  readlink = lib.getExe' pkgs.coreutils "readlink";
  systemctl = lib.getExe' pkgs.systemd "systemctl";
in
{
  xdg.configFile."systemd/user/${unit}.d/override.conf" = lib.mkIf desktopSession (baseline {
    text = ''
      [Service]
      Restart=on-failure
      RestartSec=5s

      [Install]
      WantedBy=graphical-session.target
    '';
  });
  xdg.configFile.${dropIn} = lib.mkIf (active && capabilities.programs.sunshine.desktopOnly) {
    text = ''
      [Service]
      ExecStart=
      ExecStart=/usr/bin/sunshine file_apps=${apps}
    '';
  };

  # Keep the packaged service as the startup owner. Reload the selected app list
  # when Home Manager links or withdraws its drop-in.
  home.activation.rememberSunshineProfile = lib.hm.dag.entryBefore [ "linkGeneration" ] ''
    sunshineProfileBefore="$(${readlink} -e ${profilePath} || true)"
  '';
  home.activation.reloadSunshineProfile =
    lib.hm.dag.entryAfter [ "reloadSystemd" "linkGeneration" ]
      ''
        sunshineProfileAfter="$(${readlink} -e ${profilePath} || true)"
        if [[ "$sunshineProfileBefore" != "$sunshineProfileAfter" ]]; then
          run ${systemctl} --user daemon-reload
          run ${systemctl} --user try-restart ${unit}
        fi
      '';
}
