{ config, lib, ... }:
let
  enable = config.desktop.enable && config.programs.sunshine.enable;
in
{
  options.programs.sunshine = {
    enable = lib.mkEnableOption "the Sunshine game-streaming host";
    desktopOnly = lib.mkEnableOption "a Sunshine app list with only the desktop";
  };

  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory.sunshine = {
    inherit enable;
    required = [ "sunshine" ];
  };
  config.systemd = lib.mkIf enable {
    user.enabledUnits = [ "app-dev.lizardbyte.app.Sunshine.service" ];
  };
  # Sunshine captures the display through KMS.
  config.security = lib.mkIf enable {
    fileCapabilities = [
      {
        path = "/usr/bin/sunshine";
        capability = "cap_sys_admin=p";
        package = "sunshine";
      }
    ];
  };
}
