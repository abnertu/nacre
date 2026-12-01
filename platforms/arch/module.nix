# Arch realization: the native contribution options that features write and
# the merged results that deployment reads, including the files that realize
# the neutral kernel module and sysctl options.
{ config, lib, ... }:
let
  inherit (lib) mkOption types optionals;
  baseline = lib.mkOverride 1100;
  packageSet = source: {
    required = mkOption {
      type = types.listOf types.str;
      default = [ ];
      description = "${source} packages that the inventory's feature needs; exclusion fails.";
    };
    defaults = mkOption {
      type = types.listOf types.str;
      default = [ ];
      description = "${source} packages that `packages.exclude` may withdraw.";
    };
  };
  # The packages of one source from the enabled inventories, without exclusions.
  derived =
    source: extra:
    lib.unique (
      extra
      ++ lib.concatMap (
        inventory:
        inventory.${source}.required
        ++ lib.filter (name: !builtins.elem name config.packages.exclude) inventory.${source}.defaults
      ) (lib.filter (inventory: inventory.enable) (builtins.attrValues config.arch.inventory))
    );
  # Paths that other owners write; environment.etc must not name them.
  # A trailing slash reserves a directory and everything under it.
  reservedPaths = [
    # Core: the repository, managed blocks and account databases.
    "pacman.conf"
    "pacman.d/nix-config-lizardbyte.conf"
    "nix/nix.conf"
    "mkinitcpio.conf"
    "default/grub.d/zz-nix-config-kernel-params.cfg"
    "passwd"
    "group"
    "shadow"
    "gshadow"
    "subuid"
    "subgid"
    "sysusers.d/60-nix-config.conf"
    # System settings.
    "locale.conf"
    "locale.gen"
    "localtime"
    "hostname"
    "vconsole.conf"
    "systemd/timesyncd.conf.d/60-nix-config.conf"
    "systemd/journald.conf.d/60-nix-config.conf"
    "systemd/logind.conf.d/60-nix-config.conf"
    "systemd/system/fstrim.timer.d/60-nix-config.conf"
    "default/ufw"
    "ufw/"
    # AI.
    "caddy/Caddyfile"
    "caddy/conf.d/nix-config-llama.caddy"
    "llama-swap/"
    "systemd/system/llama-swap.service"
  ]
  ++ optionals (config.boot.grub.kernelParams != [ ]) [
    "default/grub"
    "default/grub.d/"
  ];
  units = lib.filterAttrs (_: unit: unit.enable) config.systemd.units;
  dropin = unit: unit.overrideStrategy == "asDropin";
  unitPath =
    name: unit:
    if dropin unit then "systemd/system/${name}.d/overrides.conf" else "systemd/system/${name}";
  # Authored units and drop-ins become files beside environment.etc.
  unitFiles = lib.mapAttrsToList (name: unit: {
    name = unitPath name unit;
    path = "/etc/${unitPath name unit}";
    inherit (unit) text adopt restartIfChanged;
    source = null;
    target = null;
    mode = "0644";
    group = "root";
    unit = name;
    dropin = dropin unit;
  }) (lib.filterAttrs (_: unit: unit.text != null) units);
  etcFiles = lib.mapAttrsToList (name: entry: {
    inherit name;
    path = "/etc/${name}";
    text = entry.content;
    source = entry.sourcePath;
    target = if entry.kind == "target" then entry.target else null;
    inherit (entry) mode group adopt;
    unit = null;
    dropin = false;
    restartIfChanged = false;
  }) (lib.filterAttrs (_: entry: entry.enable && entry.kind != null) config.environment.etc);
  managedUnits = lib.mapAttrsToList (name: unit: {
    inherit name;
    package = if unit.text == null then unit.package else null;
    # A packaged unit always runs; an authored one only when a target wants it.
    start = unit.text == null || unit.wantedBy != [ ];
    triggers =
      if unit.restartTriggers == [ ] then
        null
      else
        builtins.hashString "sha256" (builtins.toJSON unit.restartTriggers);
  }) (lib.filterAttrs (_: unit: !dropin unit) units);
in
{
  imports = [ ./assertions.nix ];

  options.arch = {
    inventory = mkOption {
      type = types.attrsOf (
        types.submodule {
          options = {
            enable = mkOption {
              type = types.bool;
              description = "Whether the feature of this inventory is enabled.";
            };
            pacman = packageSet "Arch repository";
            aur = packageSet "AUR";
          };
        }
      );
      default = { };
      internal = true;
      description = ''
        Package inventories by owner, registered whether or not they are enabled.
        A required package is one that a Nacre unit, session or file starts or loads.
      '';
    };
    pacman = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "Arch repository packages, derived from the enabled inventories.";
    };
    aur = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "AUR packages, installed through yay as the login user; derived from the inventories.";
    };
    lizardbyte = mkOption {
      type = types.listOf types.str;
      default = [ ];
      apply = lib.unique;
      internal = true;
      description = "Packages from the managed LizardByte repository.";
    };
    hold = mkOption {
      type = types.listOf types.str;
      default = [ ];
      apply = lib.unique;
      internal = true;
      description = "Installed packages update must not upgrade.";
    };
    systemUnits = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "System units to enable and keep active, derived from systemd.units.";
    };
    units = mkOption {
      type = types.listOf types.attrs;
      internal = true;
      readOnly = true;
      description = "Enabled non-drop-in units for the core manifest: name, start and trigger hash.";
    };
    etc = mkOption {
      type = types.listOf types.attrs;
      internal = true;
      readOnly = true;
      description = "Enabled environment.etc entries with their resolved content, for the core manifest.";
    };
    systemUsers = mkOption {
      type = types.listOf types.attrs;
      internal = true;
      readOnly = true;
      description = "System accounts for the core manifest, derived from users.systemUsers.";
    };
    systemGroups = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "System groups for the core manifest, derived from users.groups.";
    };
    textPaths = mkOption {
      type = types.listOf types.str;
      default = [ ];
      internal = true;
      description = "Paths relative to /etc that an adapter reads as text; source and target entries stay out of them.";
    };
    etcReserved = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "Paths relative to /etc that another owner writes; a trailing slash reserves a directory.";
    };
    extensions = mkOption {
      default = { };
      description = ''
        Optional privileged adapters from features or machine flakes.
        arch-switch runs preflight, plan and convergence for ready adapters.
        Explicit purge invokes only adapters that opt in through purge.
      '';
      type = types.attrsOf (
        types.submodule {
          options = {
            label = mkOption {
              type = types.str;
              description = "Name shown in progress and skip messages.";
            };
            adapter = mkOption {
              type = types.path;
              description = "Python adapter run as `adapter MANIFEST PHASE`; it exits 20 while not prepared.";
            };
            manifest = mkOption {
              type = types.attrsOf types.anything;
              description = "Manifest passed to the adapter as JSON.";
            };
            requires = mkOption {
              type = types.listOf (types.enum [ "ai" ]);
              default = [ ];
              description = "Built-in optional modules that must be ready first.";
            };
            notReady = mkOption {
              type = types.str;
              default = "preparation has not completed";
              description = "Skip reason while the adapter reports not ready.";
            };
            purge = mkOption {
              type = types.bool;
              default = false;
              description = "Run the adapter's purge phase before built-in retirement; failures stop purge.";
            };
            reservedPaths = mkOption {
              type = types.listOf types.str;
              default = [ ];
              description = ''
                Paths under /etc that the adapter writes itself, relative to /etc.
                A trailing slash reserves a directory. environment.etc cannot name them.
              '';
            };
          };
        }
      );
    };
  };

  # Applies only to Arch machines; other platforms realize the same options.
  config = lib.mkIf (config.deployment.platform == "arch") {
    environment.etc = {
      # Derived from typed options at normal priority: change those options instead.
      "modules-load.d/nix-config-podman.conf" = {
        text = lib.concatMapStrings (module: "${module}\n") config.boot.kernelModules;
        adopt = baseline true;
      };
      "sysctl.d/99-nix-config.conf" = {
        text = lib.concatStrings (
          lib.mapAttrsToList (key: value: "${key} = ${toString value}\n") (
            lib.filterAttrs (_: value: value != null) config.boot.kernel.sysctl
          )
        );
        adopt = baseline true;
      };
    };

    arch = {
      etc = etcFiles ++ unitFiles;
      units = managedUnits;
      systemUnits = map (unit: unit.name) (lib.filter (unit: unit.start) managedUnits);
      systemUsers = lib.mapAttrsToList (name: user: {
        inherit name;
        inherit (user) group description home;
      }) config.users.systemUsers;
      systemGroups = builtins.attrNames config.users.groups;
      textPaths = [
        # Core: boot_value reads the sysctl files.
        "sysctl.d"
        # System settings: the agreement checks read the main files and drop-ins.
        "systemd/timesyncd.conf"
        "systemd/timesyncd.conf.d"
        "systemd/journald.conf"
        "systemd/journald.conf.d"
        "systemd/logind.conf"
        "systemd/logind.conf.d"
        "systemd/system/fstrim.timer.d"
      ];
      etcReserved =
        reservedPaths
        ++ lib.concatMap (extension: extension.reservedPaths) (builtins.attrValues config.arch.extensions);
      inherit (config.packages) hold;
      pacman = derived "pacman" config.packages.extra.pacman;
      aur = derived "aur" config.packages.extra.aur;
    };
  };
}
