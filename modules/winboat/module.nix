{ config, lib, ... }:
{
  options.programs.winboat.enable = lib.mkEnableOption "WinBoat Windows applications through Podman";

  # Registered only while enabled: a disabled inventory would give its Nix
  # source to a machine's own `packages.winboat`, which stays native.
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
