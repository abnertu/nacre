# Arch outputs of one evaluated configuration: arch-switch, the embedded home
# generation and the deployment that runs both. Attribute names come from the
# unchecked configuration and values from the checked one, so an invalid
# configuration fails each value alone.
{
  inputs,
  lib,
  configuration,
  ...
}:
let
  inherit (configuration) config checked;
  system = config.nixpkgs.hostPlatform;
  # Every value, even one that reads no policy, fails on an invalid configuration.
  pkgs = inputs.nixpkgs.legacyPackages.${checked.nixpkgs.hostPlatform};
  mkHomeConfiguration = import ../../lib/mk-home-configuration.nix { inherit inputs; };
  hostName = config.networking.hostname.name;
  deploymentName = "${hostName}-${config.role}";
  homeConfigurationName = "${config.deployment.username}@${hostName}";
  homeConfigurations = lib.mapAttrs' (
    username: _:
    lib.nameValuePair "${username}@${hostName}" (mkHomeConfiguration {
      config = checked;
      inherit username;
      packages = [ nacre ];
    })
  ) config.users.users;
  inherit (checked.deployment) username;
  nacre = import ../../lib/cli/nacre { inherit lib pkgs; };
  adapterPython = inputs.nix-adapter.packages.${system}.adapterPython;
  aiConfig = import ../../modules/ai/interface.nix {
    inherit lib;
    raw = checked.programs.ai;
  };
  ai = import ../../modules/ai {
    inherit lib;
    config = aiConfig;
    skillSources = {
      inherit (inputs)
        matt-pocock-skills
        obsidian-skills
        vercel-skills
        abnertu-skills
        ;
      gh = pkgs.gh.src;
    };
  };
  systemSettingsConfig = checked.system.settings;
  systemSettings = import ./system {
    inherit lib pkgs;
    config = systemSettingsConfig;
    hostName = checked.networking.hostname.name;
  };
  arch-switch = import ./package.nix {
    inherit
      lib
      pkgs
      systemSettings
      adapterPython
      aiConfig
      ;
    config = checked;
    aiArtifacts = ai.artifacts;
  };
  llama-prepare = import ../../modules/ai/package.nix {
    inherit lib pkgs adapterPython;
    inherit (ai) artifacts;
  };
  hotspot-prepare = import ./system/prepare-package.nix {
    inherit pkgs adapterPython;
    inherit (systemSettingsConfig) hotspot;
  };
  home-switch = import ../../lib/deployment/home/package.nix {
    inherit pkgs;
    activationPackage = homeConfigurations.${homeConfigurationName}.activationPackage;
  };
  deployment = import ../../lib/deployment/package.nix {
    inherit
      lib
      pkgs
      deploymentName
      arch-switch
      home-switch
      ;
  };
  noctaliaEnabled =
    config.desktop.enable
    && (config.users.users.${config.deployment.username}.modules.noctalia-config.enable or false);
  noctalia-config = import ../../modules/noctalia/preferences/package.nix {
    inherit pkgs adapterPython username;
    homeConfiguration = homeConfigurationName;
    systemBin = config.desktop.paths.bin;
    inherit (config.deployment) platform;
  };
  runnerDeclared = config.services.gitlabRunner.configFiles != [ ];
  runnerctl = checked.services.gitlabRunner.package;
  # Each declared package with its manager and the homes that its Nix entry
  # reaches; Nacre's own home packages are required Nix rows.
  homePackages = lib.mapAttrs (
    username: _: homeConfigurations."${username}@${hostName}".config.nacre.packages
  ) config.users.users;
  homesOf = name: builtins.attrNames (lib.filterAttrs (_: names: names ? ${name}) homePackages);
  registryRows = map (entry: {
    inherit (entry)
      name
      source
      kind
      hold
      ;
    native = if entry.nixOnly then null else entry.arch.name;
    manager = if entry.source == "nix" then "nix" else entry.arch.manager;
    owner = if entry.owners == [ ] then "machine" else lib.concatStringsSep ", " entry.owners;
    homes = if entry.source == "nix" then homesOf entry.name else [ ];
  }) (lib.filter (entry: entry.install || entry.hold) (builtins.attrValues checked.resolvedPackages));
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
  app = package: description: {
    type = "app";
    program = lib.getExe package;
    meta = { inherit description; };
  };
in
{
  inherit deploymentName homeConfigurations;
  packageManifest = registryRows ++ ownRows;

  packages.${system} = {
    inherit
      arch-switch
      home-switch
      llama-prepare
      hotspot-prepare
      nacre
      deployment
      ;
    ${deploymentName} = deployment;
    default = nacre;
  }
  // lib.optionalAttrs noctaliaEnabled { inherit noctalia-config; }
  // lib.optionalAttrs runnerDeclared { inherit runnerctl; };

  apps.${system} = {
    nacre = app nacre "Install, plan, switch and inspect this machine";
    deployment = app deployment "Build and activate ${deploymentName}";
    ${deploymentName} = app deployment "Build and activate ${deploymentName}";
    arch-switch = app arch-switch "Converge Arch-native policy";
    home-switch = app home-switch "Activate ${homeConfigurationName} through Home Manager";
    llama-prepare = app llama-prepare "Prepare the pinned llama.cpp build and models";
    hotspot-prepare = app hotspot-prepare "Create the declared hotspot connection";
  }
  // lib.optionalAttrs noctaliaEnabled {
    noctalia-config = app noctalia-config "Capture or deploy reviewed Noctalia preferences";
  }
  // lib.optionalAttrs runnerDeclared {
    runnerctl = app runnerctl "Manage the declared GitLab Runner instances";
  };

  checks.${system} = lib.optionalAttrs runnerDeclared {
    gitlab-runner-config = pkgs.runCommand "gitlab-runner-config" { } ''
      ${runnerctl}/bin/runnerctl validate > "$out"
    '';
  };
}
