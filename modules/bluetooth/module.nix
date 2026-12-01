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
    systemd.services.bluetooth = lib.mkIf enable { package = "bluez"; };
    arch.inventory.bluetooth = {
      inherit enable;
      pacman.required = [ "bluez" ];
      pacman.defaults = [
        "bluez-utils"
        "blueman"
      ];
    };
  };
}
