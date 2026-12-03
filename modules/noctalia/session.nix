# Noctalia starts with the graphical session and owns the tray watcher.
{ lib, nacreConfig, ... }:
{
  systemd.user.services.noctalia = {
    Unit = {
      Description = "Noctalia desktop shell";
      After = [ "graphical-session.target" ];
      PartOf = [ "graphical-session.target" ];
      ConditionEnvironment = [ "WAYLAND_DISPLAY" ];
      Wants = lib.optional nacreConfig.programs.vicinae.enable "vicinae.service";
    };
    Service = {
      ExecStart = "${nacreConfig.desktop.paths.bin}/noctalia";
      Restart = "on-failure";
      RestartSec = "2s";
      TimeoutStopSec = "5s";
      Slice = "session-graphical.slice";
    };
    Install.WantedBy = [ "graphical-session.target" ];
  };
}
