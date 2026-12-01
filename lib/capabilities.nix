# The feature switches that homes read as `capabilities`.
{ config }:
{
  inherit (config) desktop programs;
  networking = config.networking.networkmanager.enable;
  bluetooth = config.hardware.bluetooth.enable;
  power = config.services.powerProfilesDaemon.enable;
  tailscale = config.services.tailscale.enable;
  initramfs = config.hardware.initramfs.enable;
}
