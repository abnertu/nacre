# NixOS policy: the checks of a configuration that the NixOS platform
# realizes. The platform's NixOS module (system.nix) reads the checked result.
{ config, lib, ... }:
let
  # Paths that NixOS writes for the options that the platform maps.
  reserved = [
    "group"
    "gshadow"
    "hostname"
    "locale.conf"
    "localtime"
    "modules-load.d/nixos.conf"
    "nix/nix.conf"
    "os-release"
    "passwd"
    "shadow"
    "subgid"
    "subuid"
    "sysctl.d/60-nixos.conf"
    "systemd/journald.conf"
    "systemd/logind.conf"
    "systemd/timesyncd.conf"
    "vconsole.conf"
  ];
  etcNames = builtins.attrNames (lib.filterAttrs (_: entry: entry.enable) config.environment.etc);
  # Features that NixOS does not support yet: each must stay off.
  unsupported = {
    "programs.ai.llama.enable" = config.programs.ai.llama.enable;
    "programs.ai.claudeDesktop.enable" = config.programs.ai.claudeDesktop.enable;
    "services.gitlabRunner.enable" = config.services.gitlabRunner.enable;
    "programs.sunshine.enable" = config.programs.sunshine.enable;
    "networking.hotspot.enable" = config.networking.hotspot.enable;
    "services.powerpanel.enable" = config.services.powerpanel.enable;
    "hardware.openrazer.enable" = config.hardware.openrazer.enable;
    "boot.grub.kernelParams" = config.boot.grub.kernelParams != [ ];
    "security.fileCapabilities" = config.security.fileCapabilities != [ ];
    "systemd.user.enabledUnits" = config.systemd.user.enabledUnits != [ ];
    # flake.lock pins the NixOS packages.
    "arch.snapshot" = config.arch.snapshot != null;
    "arch.mirrors" = config.arch.mirrors != [ ];
    "arch.aurLock" = config.arch.aurLock != null;
  };
  # A packaged unit must name a declared package. An Arch-only package uses
  # the unit that NixOS supplies, as a unit without a package does.
  resolvedNative = map (entry: entry.arch.name or null) (builtins.attrValues config.resolvedPackages);
  unresolvedUnits = builtins.attrNames (
    lib.filterAttrs (
      _: unit:
      unit.enable
      && unit.text == null
      && unit.package != null
      && !builtins.elem unit.package resolvedNative
    ) config.systemd.units
  );
  held = builtins.attrNames (lib.filterAttrs (_: entry: entry.hold || !entry.manage) config.packages);
in
{
  config = lib.mkIf (config.deployment.platform == "nixos") {
    # nixpkgs has no Claude Desktop; the other unsupported features are off by default.
    programs.ai.claudeDesktop.enable = lib.mkDefault false;
    assertions =
      lib.mapAttrsToList (option: enabled: {
        assertion = !enabled;
        message = "${option} is not supported on NixOS";
      }) unsupported
      ++ map (name: {
        assertion = false;
        message = "systemd.units.\"${name}\".package must name a declared package";
      }) unresolvedUnits
      ++ map (name: {
        assertion = false;
        message = "packages.${name}.hold and manage = false are not supported on NixOS: flake.lock pins every package";
      }) held
      ++ map (name: {
        assertion = !builtins.elem name reserved;
        message = "environment.etc.\"${name}\" names a path that NixOS writes; set its Nacre option instead";
      }) etcNames
      ++ [
        {
          assertion = config.role != "runner";
          message = "role = \"runner\" is not supported on NixOS; set role = \"minimal\" or \"workstation\"";
        }
        {
          assertion = config.arch.extensions == { };
          message = "arch.extensions is Arch-only and not supported on NixOS";
        }
      ];
  };
}
