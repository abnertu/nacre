# Arch outputs of one evaluated configuration: arch-switch, the embedded home
# generation and the deployment that runs both. Attribute names come from the
# unchecked configuration and values from the checked one, so an invalid
# configuration fails each value alone.
{
  inputs,
  lib,
  configuration,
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
  deploymentUser = checked.users.users.${username} or (throw "unknown deployment user: ${username}");
  capabilities = import ../../lib/capabilities.nix { config = checked; };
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
  systemSettingsConfig = import ../../lib/system-settings.nix {
    inherit lib;
    config = checked;
  };
  systemSettings = import ./system {
    inherit lib pkgs;
    config = systemSettingsConfig;
    hostName = checked.networking.hostname.name;
  };
  arch-switch = import ./package.nix {
    inherit
      lib
      pkgs
      username
      deploymentUser
      capabilities
      systemSettings
      adapterPython
      aiConfig
      ;
    inherit (checked) arch;
    hardware = {
      inherit (checked.hardware) graphics;
      openrazer = checked.hardware.openrazer.active;
      initramfsModules = checked.hardware.initramfs.modules;
      initramfsImages = checked.hardware.initramfs.images;
    };
    sysctl = lib.filterAttrs (_: value: value != null) checked.boot.kernel.sysctl;
    inherit (checked.boot) kernelModules;
    grubKernelParams = checked.boot.grub.kernelParams;
    nixSettings = checked.nix.settings;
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
  };
  runnerDeclared = config.services.gitlabRunner.configFiles != [ ];
  runnerctl = checked.services.gitlabRunner.package;
  app = package: description: {
    type = "app";
    program = lib.getExe package;
    meta = { inherit description; };
  };
in
{
  inherit deploymentName homeConfigurations;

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
