# Bluetooth: the BlueZ service, its kernel module and packages.
{ config, lib, ... }:
let
  enable = config.hardware.bluetooth.enable;
in
{
  options.hardware.bluetooth.enable = lib.mkEnableOption "Bluetooth" // {
    default = true;
  };
  config = {
    boot.kernelModules = lib.mkIf enable (lib.mkDefault [ "bluetooth" ]);
    systemd.services.bluetooth = lib.mkIf (enable && config.deployment.platform == "arch") {
      package = "bluez";
    };
    nixos.modules = lib.optional enable {
      hardware.bluetooth.enable = true;
      # blueman registers its D-Bus mechanism through the NixOS module.
      services.blueman.enable =
        config.resolvedPackages ? blueman && config.resolvedPackages.blueman.install;
    };
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.bluetooth = {
      inherit enable;
      required = [ "bluez" ];
      defaults = [
        "bluez-utils"
        "blueman"
      ];
    };
  };
}
