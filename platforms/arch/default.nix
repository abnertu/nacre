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
  common = import ../common.nix { inherit inputs lib configuration; };
  inherit (common)
    pkgs
    system
    deploymentName
    homeConfigurationName
    homeConfigurations
    adapterPython
    homeRows
    app
    ;
  aiConfig = checked.ai.resolved;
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
    llamaSwap = import ../../modules/ai/llama-swap.nix { inherit inputs pkgs; };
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
  home-switch = import ./deployment/home/package.nix {
    inherit pkgs;
    activationPackage = homeConfigurations.${homeConfigurationName}.activationPackage;
  };
  deployment = import ./deployment/package.nix {
    inherit
      lib
      pkgs
      deploymentName
      arch-switch
      home-switch
      ;
  };
  runnerDeclared = config.services.gitlabRunner.configFiles != [ ];
  runnerctl = checked.services.gitlabRunner.package;
  inherit (homeRows) homesOf;
  registryRows = map (entry: {
    inherit (entry)
      name
      kind
      hold
      ;
    # A Home Manager package keeps its Arch name: a pacman copy is a duplicate.
    native = entry.arch.name;
    manager = if entry.home then "home-manager" else entry.arch.manager;
    owner = if entry.owners == [ ] then "machine" else lib.concatStringsSep ", " entry.owners;
    homes = if entry.home then homesOf entry.name else [ ];
  }) (lib.filter (entry: entry.install || entry.hold) (builtins.attrValues checked.resolvedPackages));
in
{
  inherit deploymentName homeConfigurations;
  packageManifest = registryRows ++ homeRows.ownRows ++ homeRows.homeRows;

  packages.${system} =
    common.packages deployment
    // {
      inherit
        arch-switch
        home-switch
        llama-prepare
        hotspot-prepare
        ;
    }
    // lib.optionalAttrs runnerDeclared { inherit runnerctl; };

  apps.${system} =
    common.apps {
      inherit deployment;
      nacreDescription = "Install, plan, switch and inspect this machine";
      deploymentDescription = "Build and activate ${deploymentName}";
    }
    // {
      llama-prepare = app llama-prepare "Prepare the pinned llama.cpp build and models";
      hotspot-prepare = app hotspot-prepare "Create the declared hotspot connection";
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
