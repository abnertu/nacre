# The account's half of nix.gc: a root collection prunes only the system
# profiles, so each home gets Home Manager's user timer for its own profiles.
{ lib, nacreConfig, ... }:
let
  gc = nacreConfig.nix.gc;
in
{
  config = lib.mkIf gc.enable {
    nix.gc = {
      automatic = true;
      inherit (gc) dates;
      options = gc.arguments;
    };
  };
}
