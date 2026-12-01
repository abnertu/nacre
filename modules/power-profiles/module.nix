# power-profiles-daemon: its service and package.
{ config, lib, ... }:
let
  enable = config.services.powerProfilesDaemon.enable;
in
{
  options.services.powerProfilesDaemon.enable = lib.mkEnableOption "power-profiles-daemon" // {
    default = true;
  };
  config = {
    systemd.services.power-profiles-daemon = lib.mkIf enable { package = "power-profiles-daemon"; };
    arch.inventory.power-profiles = {
      inherit enable;
      pacman.required = [ "power-profiles-daemon" ];
    };
  };
}
