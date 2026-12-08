# The NixOS module that realizes the checked Nacre configuration.
{
  checked,
  homeConfigurations,
  hostName,
  revision,
}:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  nixPackage = import ../../lib/nix-package.nix lib;
  # The system installs each package from nixpkgs, except those of Home
  # Manager; Arch-only packages have none, and a feature's NixOS module
  # installs the packages that it owns.
  owned = lib.genAttrs checked.nixos.modulePackages (_: true);
  nativePackages = lib.filter (
    entry: entry.install && !entry.home && !entry.archOnly && !(owned ? ${entry.name})
  ) (builtins.attrValues checked.resolvedPackages);
  loaded = checked.nixos.modulePackages;
  systemPackages = map (nixPackage pkgs) nativePackages;
in
{
  imports = [
    (import ./homes.nix {
      # As on Arch, the deployment activates the deployment user's home only.
      homeConfigurations = lib.filterAttrs (
        name: _: name == "${checked.deployment.username}@${hostName}"
      ) homeConfigurations;
      inherit hostName;
    })
    (import ./accounts.nix { inherit checked; })
    (import ./native.nix { inherit checked; })
    (import ./settings.nix { inherit checked hostName; })
  ]
  ++ checked.nixos.modules;
  # Nacre's own nftables table is the firewall, as on Arch.
  networking.firewall.enable = false;
  assertions = [
    {
      assertion = !config.networking.nftables.enable;
      message = "networking.nftables.enable flushes the Nacre firewall table; set the Nacre networking.firewall options instead";
    }
  ];
  nixpkgs.hostPlatform = checked.nixpkgs.hostPlatform;
  # claude-code is unfree; the homes allow unfree packages too.
  nixpkgs.config.allowUnfree = true;
  system.configurationRevision = lib.mkIf (revision != null) revision;
  environment.systemPackages = systemPackages;
  # Each system package's fonts reach fontconfig, as /usr/share/fonts does on
  # Arch. A changed font set is a new store path, so no stale cache hides it.
  fonts.packages = [
    (pkgs.buildEnv {
      name = "nacre-system-fonts";
      paths = systemPackages;
      pathsToLink = [ "/share/fonts" ];
      ignoreCollisions = true;
    })
  ];
  # The logical names of the system packages, as each home records its own,
  # so `nacre packages` compares names, never store paths.
  system.systemBuilderCommands = ''
    cp ${
      builtins.toFile "nacre-packages.json" (
        builtins.toJSON (map (entry: entry.name) nativePackages ++ loaded)
      )
    } "$out/nacre-packages.json"
  '';
}
