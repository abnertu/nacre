{ config, lib, ... }:
{
  options.programs.winboat.enable = lib.mkEnableOption "WinBoat Windows applications through Podman";

  # Home Manager installs WinBoat (modules/packages/catalog.nix): the Nix
  # overlay patches it and its FreeRDP client.
  config.packageInventory.winboat = {
    inherit (config.programs.winboat) enable;
    required = [ "winboat" ];
  };
}
