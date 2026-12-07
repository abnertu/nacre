# The outputs that both platforms build alike from one evaluated configuration:
# the homes, nacre, the reviewed Noctalia preferences, the home package rows and
# the shared packages and apps. Attribute names come from the unchecked
# configuration and values from the checked one, so an invalid configuration
# fails each value alone.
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
  mkHomeConfiguration = import ../lib/mk-home-configuration.nix { inherit inputs; };
  hostName = config.networking.hostname.name;
  deploymentName = "${hostName}-${config.role}";
  homeConfigurationName = "${config.deployment.username}@${hostName}";
  nacre = import ../lib/cli/nacre { inherit lib pkgs; };
  adapterPython = inputs.nix-adapter.packages.${system}.adapterPython;
  homeConfigurations = lib.mapAttrs' (
    username: _:
    lib.nameValuePair "${username}@${hostName}" (mkHomeConfiguration {
      config = checked;
      inherit username;
      packages = [ nacre ];
    })
  ) config.users.users;
  noctaliaEnabled =
    config.desktop.enable
    && (config.users.users.${config.deployment.username}.modules.noctalia-config.enable or false);
  noctalia-config = import ../modules/noctalia/preferences/package.nix {
    inherit pkgs adapterPython;
    inherit (checked.deployment) username;
    homeConfiguration = homeConfigurationName;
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
  inherit
    system
    pkgs
    hostName
    deploymentName
    homeConfigurationName
    nacre
    adapterPython
    homeConfigurations
    app
    ;
  # Each declared package's Nix homes; the homes add Nacre's own packages and
  # their other packages.
  homeRows = import ../lib/home-package-rows.nix {
    inherit lib homeConfigurations hostName;
    inherit (config.users) users;
    inherit (checked) resolvedPackages;
  };
  # The packages and apps of every machine: nacre, the deployment under its
  # generic and its own name, and the Noctalia preferences tool when enabled.
  packages =
    deployment:
    {
      inherit nacre deployment;
      ${deploymentName} = deployment;
      default = nacre;
    }
    // lib.optionalAttrs noctaliaEnabled { inherit noctalia-config; };
  apps =
    {
      deployment,
      nacreDescription,
      deploymentDescription,
    }:
    {
      nacre = app nacre nacreDescription;
      deployment = app deployment deploymentDescription;
      ${deploymentName} = app deployment deploymentDescription;
    }
    // lib.optionalAttrs noctaliaEnabled {
      noctalia-config = app noctalia-config "Capture or deploy reviewed Noctalia preferences";
    };
}
