# Evaluate machine modules against the shared options and assertions.
# `config` is unchecked: message tests read its assertions. `checked` is the
# same configuration once every assertion holds and every value that
# deployment serializes is forced, so each output that reads it fails alike.
{
  lib,
  inputs,
  modules,
}:
let
  evaluated = lib.evalModules {
    class = "nixConfig";
    specialArgs = { inherit inputs; };
    modules = [
      { options = import ./configuration-options.nix { inherit lib; }; }
      ./environment-options.nix
      ./systemd-options.nix
      ./configuration-assertions.nix
      ../roles
      ../platforms/arch/module.nix
      ../platforms/nixos/module.nix
      (
        { config, ... }:
        {
          # Lazy, as in NixOS: only a value that builds something reads it.
          _module.args.pkgs = inputs.nixpkgs.legacyPackages.${config.nixpkgs.hostPlatform};
          # Throughput defaults; features add the keys they need. Override individual keys.
          boot.kernel.sysctl = lib.mapAttrs (_: lib.mkDefault) {
            "net.core.default_qdisc" = "fq";
            "net.ipv4.tcp_congestion_control" = "bbr";
          };
        }
      )
    ]
    ++ lib.concatMap (entry: lib.optional (entry ? module) entry.module) (
      builtins.attrValues (import ../modules)
    )
    ++ modules;
  };
  cfg = evaluated.config;
  failed = map (check: check.message) (lib.filter (check: !check.assertion) cfg.assertions);
  # Home Manager modules can contain recursive package sets. Their own
  # evaluator checks those definitions; force everything else deployment reads.
  serialized = {
    inherit (cfg)
      role
      deployment
      virtualization
      resolvedPackages
      ;
    # The derived Arch values exist only on Arch.
    arch = if cfg.deployment.platform == "arch" then cfg.arch else null;
    inherit (cfg.networking.hostname) name;
    inherit (cfg.hardware) graphics openrazer initramfs;
    inherit (cfg.boot) kernelModules;
    sysctl = cfg.boot.kernel.sysctl;
    grubKernelParams = cfg.boot.grub.kernelParams;
    nixSettings = cfg.nix.settings;
    ai = import ../modules/ai/interface.nix {
      inherit lib;
      raw = cfg.programs.ai;
    };
    inherit (cfg.system) settings;
    powerpanel = cfg.services.powerpanel;
    users = lib.mapAttrs (_: user: builtins.removeAttrs user [ "home" ]) cfg.users.users;
  };
in
{
  inherit (evaluated) options config;
  checked =
    if failed != [ ] then
      throw ("invalid configuration:\n" + lib.concatMapStrings (message: "- ${message}\n") failed)
    else
      builtins.deepSeq serialized cfg;
}
