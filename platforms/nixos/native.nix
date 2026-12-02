# Units, files under /etc, kernel settings, the Nix daemon and hardware.
{ checked }:
{ lib, pkgs, ... }:
let
  units = lib.filterAttrs (_: unit: unit.enable) checked.systemd.units;
  resolved = builtins.attrValues checked.resolvedPackages;
  # The nixpkgs derivation of a packaged unit's Arch package, if any.
  unitPackage =
    unit:
    let
      entry = lib.findFirst (
        entry: unit.package != null && !entry.archOnly && entry.arch.name or null == unit.package
      ) null resolved;
    in
    if entry == null then null else lib.getAttrFromPath (lib.splitString "." entry.nix) pkgs;
  # The target that enables a packaged unit, by its suffix.
  target =
    name:
    let
      suffix = lib.last (lib.splitString "." name);
    in
    {
      socket = "sockets.target";
      timer = "timers.target";
      path = "paths.target";
    }
    .${suffix} or "multi-user.target";
  # switch-to-configuration reads these keys, also from drop-ins, as it does
  # for NixOS units: a changed trigger changes the file and restarts the unit.
  hash = values: builtins.hashString "sha256" (builtins.toJSON values);
  service = name: lib.hasSuffix ".service" name;
  switchKeys =
    name: unit:
    lib.optionalString (
      unit.restartTriggers != [ ]
    ) "[Unit]\nX-Restart-Triggers=${hash unit.restartTriggers}\n"
    + lib.optionalString (
      unit.reloadTriggers != [ ]
    ) "[Unit]\nX-Reload-Triggers=${hash unit.reloadTriggers}\n"
    + lib.optionalString (!unit.restartIfChanged && service name) (
      "[Service]\nX-RestartIfChanged=false\n"
      # As on Arch: with reload triggers, a changed unit file reloads the unit.
      + lib.optionalString (unit.reloadTriggers != [ ]) "X-ReloadIfChanged=true\n"
    );
  authored = unit: unit.text != null;
  etcEntries = lib.filterAttrs (_: entry: entry.enable && entry.kind != null) checked.environment.etc;
  packaged = lib.filterAttrs (_: unit: !authored unit) units;
  # A packaged unit takes NixOS's typed unit options, which merge with the
  # NixOS modules and become a drop-in over the unit that a package supplies.
  typed = {
    service = "services";
    socket = "sockets";
    timer = "timers";
    path = "paths";
  };
  suffixOf = name: lib.last (lib.splitString "." name);
  baseOf = name: lib.removeSuffix ".${suffixOf name}" name;
  packagedTyped = lib.filterAttrs (name: _: typed ? ${suffixOf name}) packaged;
in
{
  systemd = lib.mkMerge (
    [
      {
        packages = lib.filter (package: package != null) (lib.mapAttrsToList (_: unitPackage) packaged);
        units =
          lib.mapAttrs (
            name: unit:
            {
              text = unit.text + lib.optionalString (switchKeys name unit != "") "\n${switchKeys name unit}";
              inherit (unit) wantedBy;
            }
            // lib.optionalAttrs (unit.overrideStrategy == "asDropin") { overrideStrategy = "asDropin"; }
          ) (lib.filterAttrs (_: authored) units)
          // lib.mapAttrs (name: _: { wantedBy = [ (target name) ]; }) (
            lib.filterAttrs (name: _: !(typed ? ${suffixOf name})) packaged
          );
      }
    ]
    ++ lib.mapAttrsToList (name: unit: {
      ${typed.${suffixOf name}}.${baseOf name} = {
        wantedBy = [ (target name) ];
        inherit (unit) restartTriggers reloadTriggers;
      }
      // lib.optionalAttrs (suffixOf name == "service" && !unit.restartIfChanged) {
        restartIfChanged = false;
      };
    }) packagedTyped
  );

  # An entry replaces a file that NixOS also writes, as on Arch, instead of
  # merging with it; the paths that the platform maps stay reserved.
  environment.etc = lib.mapAttrs (
    name: entry:
    lib.mapAttrs (_: lib.mkOverride 90) (
      if entry.kind == "target" then
        {
          # A literal link to the target, as on Arch, not through /etc/static.
          source = entry.target;
          mode = "direct-symlink";
        }
      else
        {
          inherit (entry) mode group;
          source =
            if entry.kind == "text" then pkgs.writeText (baseNameOf name) entry.content else entry.sourcePath;
        }
    )
  ) etcEntries;

  boot.kernel.sysctl = lib.filterAttrs (_: value: value != null) checked.boot.kernel.sysctl;
  # As on Arch: a withdrawn sysctl key returns to its value before Nacre, and
  # a module that Nacre loaded is unloaded when unused. Runs before units restart.
  system.activationScripts.nacreRuntime = {
    supportsDryActivation = true;
    text =
      let
        manifest = pkgs.writeText "nacre-runtime.json" (
          builtins.toJSON {
            sysctl = lib.mapAttrs (_: toString) (
              lib.filterAttrs (_: value: value != null) checked.boot.kernel.sysctl
            );
            inherit (checked.boot) kernelModules;
          }
        );
      in
      ''
        PATH=${pkgs.kmod}/bin:$PATH ${pkgs.python3}/bin/python3 -I ${./runtime.py} ${manifest} \
          $([ "''${NIXOS_ACTION:-}" = dry-activate ] && echo --dry-run)
      '';
  };
  boot.kernelModules = checked.boot.kernelModules;
  boot.initrd.kernelModules = lib.mkIf checked.hardware.initramfs.enable checked.hardware.initramfs.modules;

  nix.settings = checked.nix.settings // {
    trusted-users = [
      "root"
      "@wheel"
      checked.deployment.username
    ];
  };

}
