# The Home Manager configuration of one login account: the registry's home
# parts by their gates, profiles and the account's own modules. Home modules
# receive `nacreConfig`, the checked configuration, and `user`, the account.
{ inputs }:
{
  # The checked configuration.
  config,
  username,
  # Packages every home on this host receives, such as the operator command.
  packages ? [ ],
}:
let
  nixPackage = import ./nix-package.nix lib;
  inherit (inputs.nixpkgs) lib;
  inherit (config.deployment) platform;
  user = import ./home/account.nix { inherit lib config username; };
  pkgs = import inputs.nixpkgs {
    system = config.nixpkgs.hostPlatform;
    config.allowUnfree = true;
    overlays = lib.optional config.programs.winboat.enable (
      import ../modules/winboat/overlay.nix {
        inherit inputs;
        guestManifest = config.programs.winboat.guest.manifest;
      }
    );
  };
  profileRegistry = import ../profiles;
  parts = lib.concatMap (entry: entry.home or [ ]) (builtins.attrValues (import ../modules));
  gated = gate: name: map (part: part.module) (lib.filter (part: part.${gate} or null == name) parts);
  # The workstation profile applies only with the desktop.
  profiles = builtins.filter (name: config.desktop.enable || name != "workstation") user.profiles;
  # The registry packages that Home Manager installs; they reach every home.
  registryEntries = lib.filter (entry: entry.install && entry.home) (
    builtins.attrValues config.resolvedPackages
  );
  installedPackages = packages ++ map (nixPackage pkgs) registryEntries;
  profileModules = lib.concatMap (
    name:
    if builtins.hasAttr name profileRegistry then
      lib.optional (profileRegistry.${name}.module != null) profileRegistry.${name}.module
      ++ gated "profile" name
    else
      throw "unknown profile: ${name}"
  ) profiles;
in
assert lib.assertMsg (builtins.elem platform [
  "arch"
  "nixos"
]) "unsupported platform: ${platform}";
inputs.home-manager.lib.homeManagerConfiguration {
  inherit pkgs;

  extraSpecialArgs = {
    inherit inputs user;
    nacreConfig = config;
  };

  modules = [
    ./home/packages.nix
    ./home/development-links.nix
    {
      home = {
        inherit username;
        inherit (user) homeDirectory stateVersion;
      };

      programs.home-manager.enable = true;
      home.packages = installedPackages;
      nacre.installedPackages = installedPackages;
      nacre.packages =
        lib.genAttrs (map lib.getName packages) (_: "nacre")
        // lib.listToAttrs (
          map (
            entry:
            lib.nameValuePair entry.name (
              if entry.owners == [ ] then "machine" else lib.concatStringsSep ", " entry.owners
            )
          ) registryEntries
        );
    }
  ]
  ++ map (part: part.always) (lib.filter (part: part ? always) parts)
  ++ [ user.homeConfig ]
  ++ user.homeModules
  ++ profileModules
  ++ lib.concatMap (gated "switch") user.modules;
}
