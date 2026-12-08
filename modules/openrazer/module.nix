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
    unit = lib.mkOption {
      type = lib.types.str;
      readOnly = true;
      internal = true;
      description = "The systemd user unit of the OpenRazer daemon.";
    };
  };
  config = {
    hardware.openrazer.active = config.hardware.openrazer.enable && config.desktop.enable;
    hardware.openrazer.unit = "openrazer-daemon.service";
    systemd.user.enabledUnits = lib.mkIf active [ config.hardware.openrazer.unit ];
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.openrazer = {
      enable = active;
      required = [
        "openrazer-daemon"
        "openrazer-driver-dkms"
        "linux-headers"
      ];
      defaults = [ "polychromatic" ];
    };
  };
}
