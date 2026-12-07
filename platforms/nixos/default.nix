# NixOS outputs of one evaluated configuration: the NixOS system that realizes
# the checked policy with the embedded homes, and the deployment that switches
# to it. Attribute names come from the unchecked configuration and values from
# the checked one, as on Arch.
{
  inputs,
  lib,
  configuration,
  nixosModules,
  self,
}:
let
  inherit (configuration) checked;
  common = import ../common.nix { inherit inputs lib configuration; };
  inherit (common)
    pkgs
    system
    hostName
    deploymentName
    homeConfigurations
    homeRows
    ;
  # The realization as one NixOS module, shared by nixosConfigurations and the
  # VM test.
  nixosModule = import ./system.nix {
    inherit checked homeConfigurations hostName;
    revision = if self == null then null else self.rev or self.dirtyRev or null;
  };
  nixosSystem = inputs.nixpkgs.lib.nixosSystem {
    modules = [ nixosModule ] ++ nixosModules;
  };
  deployment = import ./deployment.nix {
    inherit pkgs deploymentName;
    inherit (nixosSystem.config.system.build) toplevel;
  };
  inherit (homeRows) homesOf;
  owned = lib.genAttrs checked.nixos.modulePackages (_: true);
  registryRows =
    map
      (entry: {
        inherit (entry)
          name
          source
          kind
          hold
          ;
        # A NixOS module installs an owned package, not its nixpkgs path.
        native =
          if entry.source == "native" && !entry.archOnly && !(owned ? ${entry.name}) then entry.nix else null;
        manager = if entry.source == "nix" then "nix" else "nixos";
        owner = if entry.owners == [ ] then "machine" else lib.concatStringsSep ", " entry.owners;
        homes = if entry.source == "nix" then homesOf entry.name else [ ];
      })
      (
        lib.filter (
          entry: entry.install && (owned ? ${entry.name} || !(entry.source == "native" && entry.archOnly))
        ) (builtins.attrValues checked.resolvedPackages)
      );
in
{
  inherit deploymentName homeConfigurations nixosModule;
  nixosConfigurations.${hostName} = nixosSystem;
  # Each declared package with its manager: `nixos` for the system, `nix`
  # for the homes that its entry reaches.
  packageManifest = registryRows ++ homeRows.ownRows ++ homeRows.homeRows;

  packages.${system} = common.packages deployment;

  apps.${system} = common.apps {
    inherit deployment;
    nacreDescription = "Plan, switch and inspect this machine";
    deploymentDescription = "Switch to ${deploymentName}";
  };

  checks.${system} = { };
}
