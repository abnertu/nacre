{ config, lib, ... }:
{
  options.programs.wine.enable = lib.mkEnableOption "Wine and Winetricks";

  config.packageInventory.wine = {
    enable = config.programs.wine.enable;
    defaults = [
      "wine"
      "winetricks"
    ];
  };
}
