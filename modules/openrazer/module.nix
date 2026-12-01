# OpenRazer: the daemon, its driver and the tray. It runs only in a graphical
# session; homes and platforms read the derived value instead of the rule.
{ config, lib, ... }:
let
  active = config.hardware.openrazer.active;
in
{
  options.hardware.openrazer = {
    enable = lib.mkEnableOption "OpenRazer";
    active = lib.mkOption {
      type = lib.types.bool;
      readOnly = true;
      internal = true;
      description = "Whether OpenRazer is enabled with the desktop.";
    };
  };
  config = {
    hardware.openrazer.active = config.hardware.openrazer.enable && config.desktop.enable;
    systemd.user.enabledUnits = lib.mkIf active [ "openrazer-daemon.service" ];
    arch.inventory.openrazer = {
      enable = active;
      pacman.required = [
        "openrazer-daemon"
        "openrazer-driver-dkms"
        "linux-headers"
      ];
      aur.defaults = [ "polychromatic" ];
    };
  };
}
