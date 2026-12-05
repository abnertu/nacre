{ config, lib, ... }:
{
  options.programs.winboat.enable = lib.mkEnableOption "WinBoat Windows applications through Podman";

  config = lib.mkIf config.programs.winboat.enable {
    packageInventory.winboat = {
      enable = true;
      required = [
        {
          name = "winboat";
          source = "nix";
        }
      ];
    };
  };
}
