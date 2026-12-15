# Arch realization: the native contribution options that features write and
# the merged results that deployment reads, including the files that realize
# the neutral kernel module and sysctl options.
{
  config,
  lib,
  pkgs,
  inputs,
  ...
}:
let
  inherit (lib) mkOption types optionals;
  # The download program of makepkg and the agent lines that it renders for
  # the interpreter of the adapters, as platforms/common.nix gives it to
  # package.nix. It has its own derivation: the drop-in names it, the core
  # manifest holds the drop-in, and arch-switch holds that manifest.
  adapterPython = inputs.nix-adapter.packages.${pkgs.stdenv.hostPlatform.system}.adapterPython;
  makepkgDownload = pkgs.runCommand "makepkg-download" { } ''
    mkdir "$out"
    cp ${./makepkg_download.py} "$out/makepkg_download.py"
    ${adapterPython}/bin/python3 -I "$out/makepkg_download.py" \
      --render ${adapterPython}/bin/python3 >"$out/download-agents.conf"
  '';
  baseline = (import ../../lib/baseline.nix lib).value;
  # The files that the AI adapter writes, relative to /etc.
  etcName = lib.removePrefix "/etc/";
  aiPaths = lib.mapAttrs (_: etcName) (import ./ai/paths.nix);
  # The drop-ins of the system adapter, and the GRUB drop-in of core.
  dropins = import ./system/dropins.nix;
  dropinDir = name: "systemd/${name}.conf.d";
  trimDir = "systemd/system/fstrim.timer.d";
  grubDropin =
    (import ./core/grub.nix {
      inherit lib;
      parameters = [ ];
    }).name;
  # A pacman mirror URL: https, one token, with the $repo and $arch variables.
  mirrorUrl =
    types.addCheck types.str (
      url:
      lib.hasPrefix "https://" url
      && builtins.match "[^[:space:]]+" url != null
      && lib.hasInfix "$repo" url
      && lib.hasInfix "$arch" url
    )
    // {
      description = "https mirror URL with $repo and $arch";
    };
  resolved = builtins.attrValues config.resolvedPackages;
  # The Arch names of one manager among the packages that Arch installs.
  installed =
    manager:
    lib.sort lib.lessThan (
      map (entry: entry.arch.name) (
        lib.filter (entry: entry.install && !entry.home && entry.arch.manager == manager) resolved
      )
    );
  # Paths that other owners write; environment.etc must not name them.
  # A trailing slash reserves a directory and everything under it.
  reservedPaths = [
    # Core: the repository, managed blocks and account databases.
    "pacman.conf"
    (etcName (import ./core/paths.nix).lizardbyte)
    "nix/nix.conf"
    "mkinitcpio.conf"
    grubDropin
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
  ]
  ++ map (name: "${dropinDir name}/${dropins.file}") dropins.names
  ++ [
    "${trimDir}/${dropins.file}"
    # AI.
    aiPaths.caddyMain
    aiPaths.caddySite
    "${dirOf aiPaths.switcherConfig}/"
    aiPaths.switcherUnit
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
  hash =
    values: if values == [ ] then null else builtins.hashString "sha256" (builtins.toJSON values);
  managedUnits = lib.mapAttrsToList (name: unit: {
    inherit name;
    package = if unit.text == null then unit.package else null;
    # A packaged unit always runs; an authored one only when a target wants it.
    start = unit.text == null || unit.wantedBy != [ ];
    triggers = hash unit.restartTriggers;
    reloads = hash unit.reloadTriggers;
    inherit (unit) restartIfChanged;
  }) (lib.filterAttrs (_: unit: !dropin unit) units);
in
{
  imports = [ ./assertions.nix ];

  options.arch = {
    paccache.enable = mkOption {
      type = types.bool;
      default = true;
      description = ''
        Whether the `paccache.timer` of `pacman-contrib` runs. Each week it removes package
        files from `/var/cache/pacman/pkg`; three versions of each package stay. It makes
        `pacman-contrib` a required package. NixOS ignores it.
      '';
    };
    snapshot = mkOption {
      type = types.nullOr (types.strMatching "[0-9]{4}-[0-9]{2}-[0-9]{2}");
      default = null;
      example = "2026-12-01";
      description = ''
        Arch Linux Archive date whose repository packages `nacre upgrade system` installs,
        downgrades included. `nacre upgrade system` moves it to yesterday first.
        Null follows the configured mirrors. `arch.aurLock` locks AUR packages; LizardByte
        packages are never locked.
      '';
    };
    aurLock = mkOption {
      type = types.nullOr types.path;
      default = null;
      example = lib.literalExpression "./aur.lock";
      description = ''
        The lock file of the AUR packages, which `nacre upgrade aur` writes: the AUR commit
        that `nacre upgrade system` builds for each package. A path that does not exist reads
        as an empty lock. An AUR package without an entry is not installed or upgraded.
      '';
    };
    mirrors = mkOption {
      type = types.listOf mirrorUrl;
      default = [ ];
      example = [ "https://mirror.example.org/archlinux/$repo/os/$arch" ];
      description = ''
        Arch mirrors, in order of preference. With `arch.snapshot`, they serve package files
        as `CacheServer` and the archive of that date serves the databases.
        Without it, they become the `Server` list. Empty leaves the mirrorlist alone
        unless `arch.snapshot` is set.
      '';
    };
    pacman = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "Arch repository packages, derived from the package resolution.";
    };
    aur = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "AUR packages, which arch-switch builds from their `arch.aurLock` commit as the login user. Derived from the package resolution.";
    };
    aurLocked = mkOption {
      type = types.attrsOf (types.attrsOf types.anything);
      internal = true;
      readOnly = true;
      description = "The `arch.aurLock` entry of each declared AUR package, with its hold state.";
    };
    lizardbyte = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "Packages from the managed LizardByte repository, derived from the package resolution.";
    };
    hold = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "Installed native packages that update must not upgrade.";
    };
    patched = mkOption {
      type = types.listOf (
        types.submodule {
          options = {
            name = mkOption { type = types.str; };
            version = mkOption { type = types.str; };
            marker = mkOption { type = types.str; };
            pkgbuild = mkOption { type = types.str; };
          };
        }
      );
      default = [ ];
      internal = true;
      description = "Native packages that Nacre builds from a rendered PKGBUILD: name, version, source marker and PKGBUILD directory. A feature module adds its own.";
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
      description = "Paths relative to /etc that an adapter reads as text. Source and target entries stay out of them.";
    };
    etcReserved = mkOption {
      type = types.listOf types.str;
      internal = true;
      readOnly = true;
      description = "Paths relative to /etc that another owner writes. A trailing slash reserves a directory.";
    };
    makepkgDownload = mkOption {
      type = types.submodule {
        options = {
          program = mkOption { type = types.str; };
          agents = mkOption { type = types.str; };
          dropin = mkOption { type = types.str; };
        };
      };
      internal = true;
      readOnly = true;
      # Store path strings, not the derivation: lib/eval-configuration.nix
      # forces all of `arch` with deepSeq, and a derivation overflows it.
      description = "The makepkg download program, the agent lines that wrap the download agents with it, and the name of their makepkg.conf.d drop-in.";
    };
    extensions = mkOption {
      default = { };
      description = ''
        Optional privileged adapters from features or machine flakes.
        arch-switch runs preflight, plan and convergence for ready adapters.
        Only adapters that set `purge` run a purge phase.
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
              description = "Python adapter run as `adapter MANIFEST PHASE`. It exits 20 while not prepared.";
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
              description = ''
                Whether the adapter has a purge phase. `nacre uninstall` runs it before it withdraws the built-in resources.
                The next deployment after the extension goes away also runs it. A failure stops the run.
              '';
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
    systemd.timers.paccache = lib.mkIf config.arch.paccache.enable { package = "pacman-contrib"; };
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.paccache = {
      inherit (config.arch.paccache) enable;
      required = [ "pacman-contrib" ];
    };
    environment.etc = {
      # The archive of the locked date serves every database; mirrors only
      # cache package files, which pacman checks against those databases.
      "pacman.d/mirrorlist" = lib.mkIf (config.arch.snapshot != null || config.arch.mirrors != [ ]) {
        text =
          let
            lines = kind: lib.concatMapStrings (url: "${kind} = ${url}\n") config.arch.mirrors;
            date = lib.replaceStrings [ "-" ] [ "/" ] config.arch.snapshot;
          in
          if config.arch.snapshot == null then
            lines "Server"
          else
            # pacman tries the official mirror of the archive when the archive fails.
            lines "CacheServer"
            + lib.concatMapStrings (archive: "Server = ${archive}/${date}/$repo/os/$arch\n") [
              "https://archive.archlinux.org/repos"
              "https://umea.archive.pkgbuild.com/repos"
            ];
        adopt = baseline true;
      };
      # Derived from typed options at normal priority: change those options instead.
      "modules-load.d/nix-config-podman.conf" = {
        text = lib.concatMapStrings (module: "${module}\n") config.boot.kernelModules;
        adopt = baseline true;
      };
      # Each makepkg run on the host, yay's included, restarts a slow download.
      "makepkg.conf.d/${config.arch.makepkgDownload.dropin}".source = config.arch.makepkgDownload.agents;
      "sysctl.d/99-nix-config.conf" = {
        text = lib.concatStrings (
          lib.mapAttrsToList (key: value: "${key} = ${toString value}\n") config.boot.kernel.sysctl
        );
        adopt = baseline true;
      };
    };

    arch = {
      makepkgDownload = {
        program = "${makepkgDownload}/makepkg_download.py";
        agents = "${makepkgDownload}/download-agents.conf";
        # Nacre's own builds skip it by this name.
        dropin = "60-nix-config.conf";
      };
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
      ]
      # System settings: the agreement checks read the main files and drop-ins.
      ++ lib.concatMap (name: [
        "systemd/${name}.conf"
        (dropinDir name)
      ]) dropins.names
      ++ [ trimDir ];
      etcReserved =
        reservedPaths
        ++ lib.concatMap (extension: extension.reservedPaths) (builtins.attrValues config.arch.extensions);
      pacman = installed "pacman";
      aur = installed "aur";
      lizardbyte = installed "lizardbyte";
      hold = lib.sort lib.lessThan (
        map (entry: entry.arch.name) (lib.filter (entry: entry.hold) resolved)
      );
      aurLocked =
        let
          path = config.arch.aurLock;
          lock =
            if path != null && builtins.pathExists path then
              (builtins.fromJSON (builtins.readFile path)).packages
            else
              { };
        in
        lib.genAttrs (lib.filter (name: lock ? ${name}) config.arch.aur) (
          name: lock.${name} // { hold = builtins.elem name config.arch.hold; }
        );
    };
  };
}
