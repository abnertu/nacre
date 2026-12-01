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
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.power-profiles = {
      inherit enable;
      required = [ "power-profiles-daemon" ];
    };
  };
}
