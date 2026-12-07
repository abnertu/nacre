# Flake outputs for one machine. Nacre's own flake applies this to its
# fixture; a machine's flake calls
#   nacre.lib.mkFlake { modules = [ ./configuration.nix ]; }
# The selected platform supplies packages, apps, checks and homes. Every
# machine of a platform exposes the same attribute names, so one nacre command
# works with any of them. extraOutputs adds the machine's own packages, apps
# and checks; Nacre's names win on a clash. A NixOS machine also passes
# `nixosModules` (hardware, boot loader, system.stateVersion) and `self`, whose
# revision the system records.
{ inputs }:
{
  modules,
  extraOutputs ? { },
  nixosModules ? [ ],
  self ? null,
}:
let
  inherit (inputs.nixpkgs) lib;
  configuration = import ./eval-configuration.nix { inherit lib inputs modules; };
  inherit (configuration) config checked;
  platform = import (../platforms + "/${config.deployment.platform}") {
    inherit
      inputs
      lib
      configuration
      nixosModules
      self
      ;
  };
in
lib.recursiveUpdate extraOutputs (
  lib.optionalAttrs (platform ? nixosConfigurations) {
    inherit (platform) nixosConfigurations;
    # The realization alone, for a NixOS configuration of the machine's own.
    nixosModules.default = platform.nixosModule;
  }
  // {
    inherit (platform)
      homeConfigurations
      packages
      apps
      checks
      ;
    # A queryable normalized configuration, not a NixOS system.
    lib = {
      configuration = checked;
      # The option declarations; the generated option reference reads them.
      inherit (configuration) options;
      deploymentName = builtins.seq checked platform.deploymentName;
      # Each declared package; `nacre packages` reads it.
      inherit (platform) packageManifest;
      # Each login account as its home sees it.
      accounts = builtins.mapAttrs (
        username: _:
        import ./home/account.nix {
          inherit lib username;
          config = checked;
        }
      ) config.users.users;
    };
  }
)
