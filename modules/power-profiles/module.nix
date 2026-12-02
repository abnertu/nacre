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
    systemd.services.power-profiles-daemon = lib.mkIf (enable && config.deployment.platform == "arch") {
      package = "power-profiles-daemon";
    };
    # Arch starts a packaged unit at once; NixOS would wait for graphical.target.
    nixos.modules = lib.optional enable {
      services.power-profiles-daemon.enable = true;
      systemd.services.power-profiles-daemon.wantedBy = [ "multi-user.target" ];
    };
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.power-profiles = {
      inherit enable;
      required = [ "power-profiles-daemon" ];
    };
  };
}
