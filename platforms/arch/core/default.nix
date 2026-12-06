# Core native policy for the privileged core adapter. One manifest drives
# preflight, convergence and purge, so purge always matches what is managed.
{
  lib,
  pkgs,
  # The checked configuration.
  config,
  extensions ? [ ],
}:
let
  inherit (config) arch;
  inherit (config.deployment) username;
  deploymentUser = config.users.users.${username};
  inherit (config.hardware) initramfs;
  grubKernelParams = config.boot.grub.kernelParams;
  nixSettings = config.nix.settings;
  sysctl = lib.filterAttrs (_: value: value != null) config.boot.kernel.sysctl;
  files = ../files;
  read = name: builtins.readFile (files + "/${name}");
  grub = import ./grub.nix {
    inherit lib;
    parameters = grubKernelParams;
  };
  repository =
    if arch.lizardbyte == [ ] then
      null
    else
      {
        name = "lizardbyte";
        path = "/etc/pacman.d/nix-config-lizardbyte.conf";
        text = read "pacman-lizardbyte.conf";
        source = "${files}/pacman-lizardbyte.conf";
        include = "Include = /etc/pacman.d/nix-config-lizardbyte.conf";
      };
  nixBlock = {
    path = "/etc/nix/nix.conf";
    name = "settings";
    # Marks a host whose deployment keeps receipts (core/receipts.py RECEIPT_LINE).
    text =
      "# nix-config receipts 1\n"
      + lib.concatStrings (
        lib.mapAttrsToList
          (
            key: value:
            let
              rendered =
                if builtins.isList value then
                  lib.concatStringsSep " " value
                else if builtins.isBool value then
                  lib.boolToString value
                else
                  toString value;
            in
            "${key} = ${rendered}\n"
          )
          (
            nixSettings
            // {
              trusted-users = [
                "root"
                "@wheel"
                username
              ];
            }
          )
      );
    action = "nix-daemon";
    create = true;
  };
  initramfsBlock = {
    path = "/etc/mkinitcpio.conf";
    name = "modules";
    text = "MODULES+=(${lib.concatMapStrings (module: " ${module}") initramfs.modules} )\n";
    action = "initramfs";
    create = false;
  };
  manifest = {
    user = username;
    etc = arch.etc ++ lib.optional (grubKernelParams != [ ]) grub;
    inherit repository;
    inherit (arch) units;
    # Declared native Arch packages, which package withdrawal compares.
    packages = lib.sort lib.lessThan (arch.pacman ++ arch.aur ++ arch.lizardbyte);
    patched = map (package: package.name) arch.patched;
    blocks = lib.optional initramfs.enable initramfsBlock ++ [ nixBlock ];
    initramfsImages = lib.optionals initramfs.enable initramfs.images;
    groups = lib.unique (
      config.deployment.groups ++ deploymentUser.groups ++ lib.optional deploymentUser.admin "wheel"
    );
    # The nix.conf block restarts nix-daemon; units restart by their triggers.
    restarts = [
      {
        action = "nix-daemon";
        unit = "nix-daemon.service";
        onlyIfActive = false;
      }
    ];
    inherit (config.boot) kernelModules;
    inherit grubKernelParams;
    sysctl = lib.mapAttrs (_: toString) sysctl;
    inherit (config.boot.kernel) sysctlModules;
    inherit (config.security) fileCapabilities;
    inherit extensions;
    inherit (arch) systemUsers systemGroups;
    purge = {
      # Uninstall removes the initramfs block too, then rebuilds the images.
      blocks = lib.optional initramfs.enable initramfsBlock ++ [ nixBlock ];
    };
  };
in
{
  inherit manifest;
  manifestFile = pkgs.writeText "arch-core.json" (builtins.toJSON manifest);
}
