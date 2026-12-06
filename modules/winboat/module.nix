{ config, lib, ... }:
{
  options.programs.winboat.enable = lib.mkEnableOption "WinBoat Windows applications through Podman";

  config = lib.mkIf config.programs.winboat.enable {
    packageInventory.winboat = {
      enable = true;
      required = [
        # An exception to the native rule for GUI packages: the Nix overlay
        # patches WinBoat and its FreeRDP client.
        {
          name = "winboat";
          source = "nix";
        }
      ];
    };
  };
}
