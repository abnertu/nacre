# The Home Manager configuration of one login account: profiles, home
# modules, AI home files and the account's own modules.
{ inputs }:
{
  # The checked configuration.
  config,
  username,
  # Packages every home on this host receives, such as the operator command.
  packages ? [ ],
}:
let
  inherit (inputs.nixpkgs) lib;
  system = config.nixpkgs.hostPlatform;
  hostName = config.networking.hostname.name;
  inherit (config.deployment) platform;
  capabilities = import ./capabilities.nix { inherit config; };
  hardware = {
    inherit (config.hardware) graphics;
    openrazer = config.hardware.openrazer.active;
    initramfsModules = config.hardware.initramfs.modules;
    initramfsImages = config.hardware.initramfs.images;
  };
  ai = import ../modules/ai/interface.nix {
    inherit lib;
    raw = config.programs.ai;
  };
  selected = values: builtins.attrNames (lib.filterAttrs (_: value: value.enable) values);
  account = config.users.users.${username};
  user = (builtins.removeAttrs account [ "home" ]) // {
    profiles = selected account.profiles;
    modules = lib.optionals config.desktop.enable (selected account.modules);
    homeConfig = account.home;
  };
  pkgs = import inputs.nixpkgs {
    inherit system;
    config.allowUnfree = true;
  };
  profileRegistry = import ../profiles;
  moduleRegistry = import ../modules/home;
  resolve =
    registry: kind: name:
    if builtins.hasAttr name registry then
      registry.${name}.module
    else
      throw "unknown ${kind}: ${name}";
  userNormalized = user // {
    sources = {
      neovim = user.sources.neovim or null;
      hyprland = user.sources.hyprland or null;
    };
    development = {
      neovimPath = user.development.neovimPath or null;
      hyprlandPath = user.development.hyprlandPath or null;
    };
  };
in
assert lib.assertMsg (platform == "arch") "unsupported platform: ${platform}";
inputs.home-manager.lib.homeManagerConfiguration {
  inherit pkgs;

  extraSpecialArgs = {
    inherit
      inputs
      hostName
      platform
      hardware
      capabilities
      ;
    user = userNormalized;
  };

  modules = [
    {
      home = {
        inherit username;
        inherit (userNormalized) homeDirectory;
        inherit (userNormalized) stateVersion;
      };

      programs.home-manager.enable = true;
      home.packages = packages;
    }
  ]
  ++ [
    (import ../modules/ai {
      inherit lib;
      config = ai;
      skillSources = {
        inherit (inputs)
          matt-pocock-skills
          obsidian-skills
          vercel-skills
          abnertu-skills
          ;
        gh = pkgs.gh.src;
      };
    }).homeModule
  ]
  ++ [ (userNormalized.homeConfig or { }) ]
  ++ [
    ({ lib, ... }: {
      options.workstation.capabilities = lib.mkOption {
        type = lib.types.attrsOf (
          lib.types.submodule {
            options.enable = lib.mkOption {
              type = lib.types.bool;
              default = true;
              description = "Whether the account enables this home capability.";
            };
          }
        );
        default = { };
        internal = true;
        description = "Home capabilities that the deployment enables, keyed by home module name.";
      };
      config.workstation.capabilities = lib.genAttrs [ "noctalia-config" ] (name: {
        enable = builtins.elem name userNormalized.modules;
      });
    })
  ]
  ++ [
    ../modules/noctalia/preferences
    ../modules/fcitx5/home.nix
    ../modules/sunshine/home.nix
  ]
  ++ userNormalized.homeModules
  ++ builtins.filter (module: module != null) (
    map (resolve profileRegistry "profile") (
      builtins.filter (name: capabilities.desktop.enable || name != "workstation") userNormalized.profiles
    )
  )
  ++ map (resolve moduleRegistry "home module") userNormalized.modules;
}
