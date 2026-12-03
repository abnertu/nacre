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
  inherit (configuration) config checked;
  system = config.nixpkgs.hostPlatform;
  pkgs = inputs.nixpkgs.legacyPackages.${checked.nixpkgs.hostPlatform};
  mkHomeConfiguration = import ../../lib/mk-home-configuration.nix { inherit inputs; };
  hostName = config.networking.hostname.name;
  deploymentName = "${hostName}-${config.role}";
  nacre = import ../../lib/cli/nacre { inherit lib pkgs; };
  homeConfigurations = lib.mapAttrs' (
    username: _:
    lib.nameValuePair "${username}@${hostName}" (mkHomeConfiguration {
      config = checked;
      inherit username;
      packages = [ nacre ];
    })
  ) config.users.users;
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
  homePackages = lib.mapAttrs (
    username: _: homeConfigurations."${username}@${hostName}".config.nacre.packages
  ) config.users.users;
  homesOf = name: builtins.attrNames (lib.filterAttrs (_: names: names ? ${name}) homePackages);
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
  ownRows =
    lib.mapAttrsToList
      (name: owner: {
        inherit name owner;
        source = "nix";
        native = null;
        manager = "nix";
        kind = "required";
        hold = false;
        homes = homesOf name;
      })
      (
        removeAttrs (lib.foldl' (a: b: a // b) { } (builtins.attrValues homePackages)) (
          builtins.attrNames checked.resolvedPackages
        )
      );
  # As on Arch: the reviewed Noctalia preferences of the deployment user.
  username = config.deployment.username;
  noctaliaEnabled =
    config.desktop.enable && (config.users.users.${username}.modules.noctalia-config.enable or false);
  noctalia-config = import ../../modules/noctalia/preferences/package.nix {
    inherit pkgs username;
    adapterPython = inputs.nix-adapter.packages.${system}.adapterPython;
    homeConfiguration = "${username}@${hostName}";
    systemBin = config.desktop.paths.bin;
    inherit (config.deployment) platform;
  };
  app = package: description: {
    type = "app";
    program = lib.getExe package;
    meta = { inherit description; };
  };
in
{
  inherit deploymentName homeConfigurations nixosModule;
  nixosConfigurations.${hostName} = nixosSystem;
  # Each declared package with its manager: `nixos` for the system, `nix`
  # for the homes that its entry reaches.
  packageManifest = registryRows ++ ownRows;

  packages.${system} = {
    inherit nacre deployment;
    ${deploymentName} = deployment;
    default = nacre;
  }
  // lib.optionalAttrs noctaliaEnabled { inherit noctalia-config; };

  apps.${system} = {
    nacre = app nacre "Plan, switch and inspect this machine";
    deployment = app deployment "Switch to ${deploymentName}";
    ${deploymentName} = app deployment "Switch to ${deploymentName}";
  }
  // lib.optionalAttrs noctaliaEnabled {
    noctalia-config = app noctalia-config "Capture or deploy reviewed Noctalia preferences";
  };

  checks.${system} = { };
}
