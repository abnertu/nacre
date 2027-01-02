# Configuration evaluation against the fixture: option types, assertions and
# the values that the deployment derives from them.
{
  lib,
  pkgs,
  inputs,
}:
let
  fixtures = import ./lib.nix { inherit inputs lib; };
  inherit (fixtures) evaluate;
  base = evaluate [ ];
  disabledModule = {
    networking.firewall.enable = false;
    networking.networkmanager.enable = false;
    hardware.bluetooth.enable = false;
    programs.ai.enable = false;
    programs.sunshine.enable = false;
    programs.vesktop.enable = false;
    programs.vicinae.enable = false;
    virtualization.enable = false;
    services.tailscale.enable = false;
    services.timesyncd.enable = false;
    services.journald.enable = false;
    services.logind.enable = false;
    services.fstrim.enable = false;
    services.powerProfilesDaemon.enable = false;
    services.powerpanel.enable = false;
    console.enable = false;
    time.enable = false;
    i18n.enable = false;
    users.users.fixture.modules.noctalia-config.enable = false;
    hardware.graphics = "generic";
    hardware.openrazer.enable = false;
  };
  disabled = evaluate [ disabledModule ];
  packages = disabled.config.arch;
  # Every optional capability off still builds a deployment and a minimal home.
  minimal = fixtures.flake [
    disabledModule
    (
      { lib, ... }:
      {
        users.users.fixture = {
          modules.hyprland.enable = false;
          modules.noctalia-storage.enable = false;
          homeModules = lib.mkForce [ ];
        };
      }
    )
  ];
  home = fixtures.home [ disabledModule ] "fixture";
  # What `forma install` writes for a new machine, without this host's defaults.
  freshInstall = (import ../lib/mk-flake.nix { inherit inputs; }) {
    modules = [
      (builtins.toFile "configuration.nix" (
        builtins.replaceStrings
          [
            "@role@"
            "  # @runner@"
            "@hostname@"
            "@timezone@"
            "@locale@"
            "@username@"
            "@description@"
            "@graphics@"
            "    # @microcode@\n"
            "@images@"
            "@snapshot@"
            "[ \"@mirrors@\" ]"
          ]
          [
            "workstation"
            ""
            "box"
            "UTC"
            "en_US.UTF-8"
            "alice"
            "Alice"
            "generic"
            ""
            "/boot/initramfs-linux.img"
            "2026-12-01"
            "[ \"https://mirror.example.org/$repo/os/$arch\" ]"
          ]
          (builtins.readFile ../templates/machine/configuration.nix)
      ))
    ];
  };
  # The minimal role alone drops the graphical session; host defaults beat roles.
  minimalRole = fixtures.flake [ { role = "minimal"; } ];
  roleBelowHost = evaluate [ { desktop.enable = lib.mkDefault false; } ];
  overrideModule = {
    networking.hostname.name = "overridden";
    users.users.fixture.home = {
      programs.git.enable = false;
      home.packages = [ pkgs.hello ];
    };
  };
  override = evaluate [ overrideModule ];
  headlessHome = fixtures.home [ { desktop.enable = false; } ] "fixture";
  overriddenHome = (fixtures.flake [ overrideModule ]).homeConfigurations."fixture@overridden";
  # Switch paths of a configuration value; `options` is the matching option
  # tree, or null inside a submodule value.
  enablePaths =
    path: options: value:
    if builtins.isAttrs value then
      lib.concatLists (
        lib.mapAttrsToList (
          name: child:
          let
            option = if options == null then null else options.${name} or null;
          in
          if name == "enable" && child then
            [ (path ++ [ name ]) ]
          # Home configuration and internal, derived options are not switches.
          else if name == "home" || (lib.isOption option && option.internal or false) then
            [ ]
          else
            enablePaths (path ++ [ name ]) (if lib.isOption option then null else option) child
        ) value
      )
    else
      [ ];
  allSwitches = enablePaths [ ] base.options base.config;
  switchesWork = lib.all (
    path:
    let
      extra = lib.setAttrByPath path false;
      result = evaluate [
        (lib.recursiveUpdate extra (
          lib.optionalAttrs (
            path == [
              "users"
              "users"
              "fixture"
              "profiles"
              "workstation"
              "enable"
            ]
          ) { role = "minimal"; }
        ))
      ];
    in
    !(lib.getAttrFromPath path result.config) && builtins.seq result.checked true
  ) allSwitches;
  merged = evaluate [
    {
      imports = [
        {
          networking.firewall.rules = [
            {
              protocol = "tcp";
              fromPort = 1234;
            }
          ];
        }
      ];
    }
    {
      networking.firewall.rules = [
        {
          protocol = "udp";
          fromPort = 1234;
        }
      ];
    }
  ];
  valid = module: (builtins.tryEval (evaluate [ module ]).checked).success;
  # WinBoat guest declarations: the fixture, and changes that evaluation rejects.
  guestFixture = ./fixtures/winboat-guest.nix;
  guestApp = {
    url = "https://localhost:47613/extra.exe";
    installed = "C:\\Extra\\extra.exe";
  };
  guestKey = "HKCU\\Software\\FormaFixture\\Provision";
  guestRejected = lib.mapAttrs (_: change: { imports = [ guestFixture ] ++ [ change ]; }) {
    http-url.programs.winboat.guest.apps.extra = guestApp // {
      url = "http://localhost:47613/extra.exe";
      verify.signer = "Extra";
    };
    no-verify.programs.winboat.guest.apps.extra = guestApp;
    both-verify.programs.winboat.guest.apps.extra = guestApp // {
      verify = {
        signer = "Extra";
        sha256 = lib.fixedWidthString 64 "a" "";
      };
    };
    short-sha256.programs.winboat.guest.apps.extra = guestApp // {
      verify.sha256 = lib.fixedWidthString 63 "a" "";
    };
    non-hex-sha256.programs.winboat.guest.apps.extra = guestApp // {
      verify.sha256 = lib.fixedWidthString 63 "a" "" + "g";
    };
    other-hive.programs.winboat.guest.registry."HKCR\\FormaFixture".Value = {
      type = "string";
      value = "x";
    };
    negative-dword.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "dword";
      value = -1;
    };
    wide-dword.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "dword";
      value = 4294967296;
    };
    negative-qword.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "qword";
      value = -1;
    };
    string-dword.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "dword";
      value = "1";
    };
    integer-string.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "string";
      value = 1;
    };
    string-multi.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "multiString";
      value = "line";
    };
    early-directory.programs.winboat.guest.apps.extra = guestApp // {
      verify.signer = "Extra";
      arguments = [
        "/D=C:\\Extra"
        "/S"
      ];
    };
    app-case.programs.winboat.guest.apps.Forma-Fixture-Signed = guestApp // {
      verify.signer = "Extra";
    };
    key-case.programs.winboat.guest.registry."HKCU\\Software\\formafixture\\provision".Extra = {
      type = "string";
      value = "x";
    };
    empty-multi-line.programs.winboat.guest.registry.${guestKey}.Extra = {
      type = "multiString";
      value = [
        "line"
        ""
      ];
    };
    disabled.programs.winboat.enable = lib.mkForce false;
    value-case.programs.winboat.guest.registry.${guestKey}.TEXT = {
      type = "string";
      value = "x";
    };
  };
  # The system settings that platforms realize.
  settingsOf = evaluated: evaluated.checked.system.settings;
  hotspotOff = evaluate [ { networking.hotspot.enable = false; } ];
  hotspotParentOff = evaluate [
    {
      networking.hotspot.enable = true;
      networking.networkmanager.enable = false;
    }
  ];
  # environment.etc: the failed assertion messages, sorted because shared and
  # platform modules both own assertions, and the manifest entries.
  etcFailed =
    module:
    lib.sort lib.lessThan (
      map (check: check.message) (
        lib.filter (check: !check.assertion) (evaluate [ module ]).config.assertions
      )
    );
  # Cifra in place of gnome-keyring, with the named package of its flake.
  cifraModule.services = {
    cifra.enable = true;
    gnomeKeyring.enable = false;
  };
  cifraFixtures =
    package:
    import ./lib.nix {
      inherit lib;
      inputs = fixtures.withCifra package;
    };
  cifraFailed =
    package: module:
    map (check: check.message) (
      lib.filter (check: !check.assertion)
        ((cifraFixtures package).evaluate [
          cifraModule
          module
        ]).config.assertions
    );
  etcFile = text: builtins.toFile "etc-entry" text;
  etcText =
    modules: name:
    (lib.findFirst (entry: entry.name == name) null (evaluate modules).config.arch.etc).text;
  mainConf = "NetworkManager/conf.d/main.conf";
  # Forwarding keys and container modules belong to the features that need them.
  forwarding = [
    "net.bridge.bridge-nf-call-iptables"
    "net.ipv4.ip_forward"
    "net.ipv6.conf.all.forwarding"
  ];
  kernelOf =
    extra:
    let
      inherit (evaluate [ (disabledModule // extra) ]) checked;
    in
    {
      keys = lib.filter (key: builtins.elem key forwarding) (
        builtins.attrNames checked.boot.kernel.sysctl
      );
      modules = checked.boot.kernelModules;
    };
  # Each output value of a machine fails when one assertion fails.
  outputValues =
    machine:
    lib.mapAttrsToList (_: package: package.drvPath) machine.packages.x86_64-linux
    ++ lib.mapAttrsToList (_: app: app.program) machine.apps.x86_64-linux
    ++ lib.mapAttrsToList (_: home: home.activationPackage.drvPath) machine.homeConfigurations
    ++ [
      machine.lib.deploymentName
      (builtins.seq machine.lib.configuration true)
    ];
  evaluates = value: (builtins.tryEval (builtins.deepSeq value true)).success;
  # A machine home module overrides the defaults of Forma's home modules.
  homeWith = config: (fixtures.home [ { users.users.fixture.home = config; } ] "fixture").config;
  plainAndDefault =
    get: set: value:
    lib.all (wrap: get (homeWith (set (wrap value))) == value) [
      (x: x)
      lib.mkDefault
    ];
  demoService = {
    systemd.services.demo = {
      description = "Demo";
      after = [ "network.target" ];
      environment.A = "1";
      serviceConfig = {
        ExecStart = [
          ""
          "/usr/bin/true"
        ];
        NoNewPrivileges = true;
        TimeoutSec = 5;
      };
      wantedBy = [ "multi-user.target" ];
    };
  };
  demoTimers = {
    systemd.timers.demo = {
      description = "Demo timer";
      timerConfig.OnCalendar = "daily";
      wantedBy = [ "timers.target" ];
    };
    systemd.sockets.demo = {
      socketConfig = {
        ListenStream = [ "/run/demo.sock" ];
        SocketMode = "0600";
      };
      wantedBy = [ "sockets.target" ];
    };
    systemd.paths.demo = {
      after = [ "local-fs.target" ];
      pathConfig.PathChanged = "/etc/demo";
      wantedBy = [ "paths.target" ];
    };
  };
  # Direct text for a typed unit conflicts with its rendered text.
  directTextFails =
    unit:
    !(builtins.tryEval (
      builtins.deepSeq
        (evaluate [
          demoTimers
          { systemd.units.${unit}.text = "[Unit]\n"; }
        ]).config.systemd.units.${unit}.text
        true
    )).success;
  relativeMessage =
    name: "environment.etc.\"${name}\" must be a relative path without empty, . or .. components";
in
# A machine that adds one Nix setting keeps the baseline of the others.
assert
  let
    settings = (evaluate [ { nix.settings.http2 = false; } ]).config.nix.deployedSettings;
  in
  lib.assertMsg (
    settings.http2 == false && settings ? experimental-features && settings ? max-jobs
  ) "nix.settings: one added key drops the baseline: ${builtins.toJSON settings}";
# A lock path that does not exist reads as an empty lock.
assert freshInstall.lib.configuration.arch.aurLock != null;
assert freshInstall.lib.configuration.arch.aurLocked == { };
# On both platforms, each home holds each Home Manager package exactly once,
# and no native list or system package holds it.
assert
  let
    module = {
      programs.winboat.enable = true;
      virtualization = {
        enable = true;
        kvm.enable = true;
        podman.enable = true;
      };
      users.users.second = fixtures.login {
        homeDirectory = "/home/second";
        profiles = [ "base" ];
      };
    };
    names = [
      "nix-output-monitor"
      "winboat"
    ];
    once =
      home:
      lib.all (
        name: lib.count (package: lib.getName package == name) home.config.home.packages == 1
      ) names;
    arch = fixtures.flake [ module ];
    inherit (arch.lib.configuration.arch) pacman aur lizardbyte;
    nixos = (import ../lib/mk-flake.nix { inherit inputs; }) {
      modules = [
        ./fixtures/nixos-desktop/configuration.nix
        module
      ];
      nixosModules = [ ./fixtures/nixos/hardware.nix ];
    };
    systemNames = map lib.getName nixos.nixosConfigurations.nixdesktop.config.environment.systemPackages;
  in
  lib.all once (builtins.attrValues arch.homeConfigurations)
  && lib.all once (builtins.attrValues nixos.homeConfigurations)
  && builtins.length (builtins.attrNames nixos.homeConfigurations) == 2
  && lib.all (name: !builtins.elem name (pacman ++ aur ++ lizardbyte ++ systemNames)) names;
assert valid guestFixture;
assert lib.assertMsg (lib.filterAttrs (_: valid) guestRejected == { })
  "accepted invalid WinBoat guest declarations: ${
    toString (builtins.attrNames (lib.filterAttrs (_: valid) guestRejected))
  }";
assert
  !(valid {
    programs.winboat.enable = true;
    desktop.enable = false;
  });
assert
  !(valid {
    programs.winboat.enable = true;
    virtualization.podman.enable = false;
  });
assert etcFailed { environment.etc."/abs".text = "x"; } == [ (relativeMessage "/abs") ];
assert etcFailed { environment.etc."a/../b".text = "x"; } == [ (relativeMessage "a/../b") ];
assert etcFailed { environment.etc."a//b".text = "x"; } == [ (relativeMessage "a//b") ];
assert
  etcFailed { environment.etc."passwd".text = "x"; } == [
    "environment.etc.\"passwd\" names a path that another Forma owner writes"
  ];
assert
  etcFailed {
    environment.etc."a".text = "x";
    environment.etc."a/b".text = "y";
  } == [ "environment.etc.\"a\" is a directory of another entry" ];
assert
  etcFailed {
    environment.etc."both" = {
      text = "x";
      source = etcFile "y";
    };
  } == [ "environment.etc.\"both\" defines both text and source at the same priority" ];
assert
  etcFailed { environment.etc."empty".mode = "0600"; } == [
    "environment.etc.\"empty\" defines neither text, source nor target"
  ];
assert
  etcFailed {
    users.groups = {
      svc = { };
      Upper = { };
    };
    users.systemUsers = {
      svc.group = "svc";
      fixture.group = "svc";
      orphan.group = "missing";
      "this-name-is-far-too-long-for-sysusers".group = "svc";
    };
  } == [
    "users.groups.\"Upper\" must match [a-z_][a-z0-9_-]{0,30}"
    "users.systemUsers.\"fixture\" is also a login account in users.users"
    "users.systemUsers.\"orphan\".group missing is not declared in users.groups"
    "users.systemUsers.\"this-name-is-far-too-long-for-sysusers\" must match [a-z_][a-z0-9_-]{0,30}"
  ];
assert lib.all
  (
    account:
    !(builtins.tryEval (
      builtins.deepSeq
        (evaluate [
          {
            users.groups.svc = { };
            users.systemUsers.svc = account;
          }
        ]).config.arch.systemUsers
        true
    )).success
  )
  [
    {
      group = "svc";
      description = "50% load";
    }
    {
      group = "svc";
      home = "/a//b";
    }
    {
      group = "svc";
      home = "/a/..";
    }
    {
      group = "svc";
      home = "/a:b";
    }
  ];
assert
  etcFailed {
    systemd.timers.fstrim.wantedBy = [ "multi-user.target" ];
    systemd.services.getty-extra = {
      overrideStrategy = "asDropin";
      serviceConfig.Nice = 5;
      wantedBy = [ "multi-user.target" ];
    };
  } == [
    "systemd.units.\"fstrim.timer\".wantedBy needs an authored unit; a packaged unit or drop-in keeps its own [Install]"
    "systemd.units.\"getty-extra.service\".wantedBy needs an authored unit; a packaged unit or drop-in keeps its own [Install]"
  ];
# A drop-in in environment.etc belongs to its unit, so its change reloads
# systemd. A drop-in unit reaches the engine only to restart or reload.
assert
  let
    inherit
      ((evaluate [
        {
          environment.etc."systemd/system/demo.timer.d/60-nix-config.conf".text = "[Timer]\n";
          environment.etc."systemd/demo.conf.d/60-nix-config.conf".text = "[Demo]\n";
          systemd.services = lib.genAttrs [ "quiet" "demo" ] (name: {
            overrideStrategy = "asDropin";
            package = "systemd";
            reloadFiles = lib.optional (name == "demo") "systemd/demo.conf.d/60-nix-config.conf";
          });
        }
      ]).config.arch
      )
      etc
      units
      ;
    unitOf =
      name: lib.getAttrs [ "unit" "dropin" ] (lib.findFirst (entry: entry.name == name) null etc);
    demo = lib.findFirst (unit: unit.name == "demo.service") null units;
  in
  unitOf "systemd/system/demo.timer.d/60-nix-config.conf" == {
    unit = "demo.timer";
    dropin = true;
  }
  &&
    unitOf "systemd/demo.conf.d/60-nix-config.conf" == {
      unit = null;
      dropin = false;
    }
  && !demo.start
  && demo.package == null
  && demo.triggers == null
  && demo.reloads != null
  && !(lib.any (unit: unit.name == "quiet.service") units);
# A restart of logind can end the sessions, so its settings only reload it.
# A disabled section leaves nothing to the engine.
assert
  let
    logind =
      enable:
      let
        inherit (evaluate [ { services.logind = { inherit enable; }; } ]) config;
      in
      {
        file = lib.any (entry: entry.name == "systemd/logind.conf.d/60-nix-config.conf") config.arch.etc;
        unit = lib.findFirst (unit: unit.name == "systemd-logind.service") null config.arch.units;
      };
    managed = logind true;
  in
  managed.file
  && managed.unit.reloads != null
  && managed.unit.triggers == null
  &&
    logind false == {
      file = false;
      unit = null;
    };
assert etcText [ { environment.etc.${mainConf}.text = "plain\n"; } ] mainConf == "plain\n";
assert
  etcText [ { environment.etc.${mainConf}.text = lib.mkDefault "default\n"; } ] mainConf
  == "default\n";
assert
  etcFailed {
    environment.etc = {
      "relative".target = "usr/share/x";
      "store".target = "${builtins.storeDir}/x";
      "moded" = {
        target = "/x";
        mode = "0600";
      };
      "plain".source = "/home/user/key";
      "folder".source = ../lib;
      "sysctl.d/90-x.conf".source = etcFile "x";
      "sysctl.d".target = "/x";
    };
  } == [
    "environment.etc.\"folder\".source must be a Nix path to a regular file or a store path with its context"
    "environment.etc.\"moded\" is a symlink; it keeps the default mode and group"
    "environment.etc.\"plain\".source must be a Nix path to a regular file or a store path with its context"
    "environment.etc.\"relative\".target must be an absolute path outside ${builtins.storeDir}"
    "environment.etc.\"store\".target must be an absolute path outside ${builtins.storeDir}"
    "environment.etc.\"sysctl.d\" is a directory of another entry"
    "environment.etc.\"sysctl.d\" is at or under a path that an adapter reads as text; declare it with text"
    "environment.etc.\"sysctl.d/90-x.conf\" is at or under a path that an adapter reads as text; declare it with text"
  ];
assert
  !(builtins.tryEval (
    builtins.deepSeq (etcText [
      { environment.etc."sysctl.d/99-nix-config.conf".text = "x = 1\n"; }
    ] "sysctl.d/99-nix-config.conf") true
  )).success;
assert
  (evaluate [ demoService ]).config.systemd.units."demo.service".text == ''
    [Unit]
    After=network.target
    Description=Demo

    [Service]
    Environment="A=1"
    ExecStart=
    ExecStart=/usr/bin/true
    NoNewPrivileges=true
    TimeoutSec=5

    [Install]
    WantedBy=multi-user.target
  '';
assert
  lib.mapAttrs (name: _: (evaluate [ demoTimers ]).config.systemd.units.${name}.text) {
    "demo.timer" = null;
    "demo.socket" = null;
    "demo.path" = null;
  } == {
    "demo.timer" = ''
      [Unit]
      Description=Demo timer

      [Timer]
      OnCalendar=daily

      [Install]
      WantedBy=timers.target
    '';
    "demo.socket" = ''
      [Socket]
      ListenStream=/run/demo.sock
      SocketMode=0600

      [Install]
      WantedBy=sockets.target
    '';
    "demo.path" = ''
      [Unit]
      After=local-fs.target

      [Path]
      PathChanged=/etc/demo

      [Install]
      WantedBy=paths.target
    '';
  };
assert lib.all directTextFails [
  "demo.timer"
  "demo.socket"
  "demo.path"
];
assert
  etcFailed (demoService // { environment.etc."systemd/system/demo.service".text = "x"; })
  == [ "environment.etc.\"systemd/system/demo.service\" is the file of a systemd.units declaration" ];
assert
  !(builtins.tryEval (
    builtins.deepSeq
      (evaluate [
        demoService
        { systemd.units."demo.service".text = "[Service]\n"; }
      ]).config.systemd.units."demo.service".text
      true
  )).success;
assert
  kernelOf { } == {
    keys = [ ];
    modules = [ ];
  };
assert (kernelOf { virtualization.enable = true; }).keys == forwarding;
assert
  kernelOf {
    networking.networkmanager.enable = true;
    networking.hotspot.enable = true;
  } == {
    keys = [ "net.ipv4.ip_forward" ];
    modules = [ ];
  };
assert
  kernelOf { services.tailscale.enable = true; } == {
    keys = [ "net.ipv4.ip_forward" ];
    modules = [ ];
  };
# modules/packages: machine entries add, withdraw and hold packages.
assert
  let
    arch =
      (evaluate [
        {
          packages = {
            meld = { };
            onlyoffice.arch.aur = "onlyoffice-bin";
            mpv-mpris.enable = false;
            yt-dlp.enable = false;
            gh.hold = true;
            gimp = { };
          };
        }
      ]).checked.arch;
  in
  lib.all (name: builtins.elem name arch.pacman) [
    "meld"
    "github-cli"
    "gimp"
  ]
  && !builtins.elem "yt-dlp" arch.pacman
  && builtins.elem "onlyoffice-bin" arch.aur
  && !builtins.elem "mpv-mpris" arch.aur
  && arch.hold == [ "github-cli" ];
# A hold-only entry holds a package that Forma does not install.
assert
  let
    arch =
      (evaluate [
        {
          packages.linux = {
            manage = false;
            hold = true;
          };
        }
      ]).checked.arch;
  in
  arch.hold == [ "linux" ] && !builtins.elem "linux" arch.pacman;
# Each installed package that the catalog does not give to Home Manager is in
# one native list on Arch and in the system packages on NixOS, and is no home
# entry of Forma. A Home Manager program may still add its own copy.
assert
  let
    nixPackage = import ../lib/nix-package.nix lib;
    native = lib.filter (entry: entry.install && !entry.home);
    arch = fixtures.flake [ { packages.meld = { }; } ];
    inherit (arch.lib.configuration.arch) pacman aur lizardbyte;
    archEntries = native (builtins.attrValues arch.lib.configuration.resolvedPackages);
    archHome = arch.homeConfigurations."fixture@fixture".config.forma.packages;
    nixos = (import ../lib/mk-flake.nix { inherit inputs; }) {
      modules = [
        ./fixtures/nixos/configuration.nix
        { packages.meld = { }; }
      ];
      nixosModules = [ ./fixtures/nixos/hardware.nix ];
    };
    system = nixos.nixosConfigurations.nixfixture;
    systemPaths = map (package: package.outPath) system.config.environment.systemPackages;
    owned = nixos.lib.configuration.nixos.modulePackages;
    nixosEntries = lib.filter (entry: !entry.archOnly && !builtins.elem entry.name owned) (
      native (builtins.attrValues nixos.lib.configuration.resolvedPackages)
    );
    nixosHome = nixos.homeConfigurations."fixture@nixfixture".config.forma.packages;
  in
  archEntries != [ ]
  && lib.all (
    entry:
    lib.count (name: name == entry.arch.name) (pacman ++ aur ++ lizardbyte) == 1
    && !(archHome ? ${entry.name})
  ) archEntries
  && nixosEntries != [ ]
  && lib.all (
    entry:
    builtins.elem (nixPackage system.pkgs entry).outPath systemPaths && !(nixosHome ? ${entry.name})
  ) nixosEntries;
# The configuration of a profile reaches only the homes that have it. Neovim is a
# package of the platform, so no home holds it.
assert
  let
    second = {
      users.users.second = fixtures.login {
        homeDirectory = "/home/second";
        profiles = [ "base" ];
      };
    };
    machine = fixtures.flake [
      { desktop.enable = false; }
      second
    ];
    inherit (machine.lib.configuration) arch;
    names = name: map lib.getName (homeOf name).home.packages;
    homeOf = name: machine.homeConfigurations."${name}@fixture".config;
    both = [
      "fixture"
      "second"
    ];
    overridden =
      (fixtures.home [
        { users.users.fixture.home.programs.zsh.shellAliases.v = "vim"; }
      ] "fixture").config.programs.zsh.shellAliases.v;
  in
  lib.all (name: !builtins.elem "neovim" (names name)) both
  && builtins.elem "neovim" arch.pacman
  && (homeOf "fixture").programs.zsh.shellAliases ? v
  && !((homeOf "second").programs.zsh.shellAliases ? v)
  && overridden == "vim";
# lib.packageManifest: each row's kind, owner and homes, Forma's own home
# packages, a withdrawn package that stays held, and the packages that a home
# installs outside Forma's entries.
assert
  let
    manifest =
      (fixtures.flake [
        {
          desktop.enable = false;
          packages.yq = { };
          packages.yt-dlp = {
            enable = false;
            hold = true;
          };
          # A withdrawn, held package that the home installs on its own.
          packages.bat = {
            enable = false;
            hold = true;
          };
          users.users.fixture.homeModules = [
            (builtins.toFile "bat.nix" "{ programs.bat.enable = true; }")
          ];
          users.users.second = fixtures.login {
            homeDirectory = "/home/second";
            profiles = [ "base" ];
          };
        }
      ]).lib.packageManifest;
    row = name: lib.findFirst (entry: entry.name == name) null manifest;
    homeRow = name: lib.findFirst (entry: entry.name == name && entry.kind == "home") null manifest;
    homeEntry = name: homes: {
      inherit name homes;
      native = null;
      manager = "home-manager";
      owner = "home-manager";
      kind = "home";
      hold = false;
    };
    both = [
      "fixture"
      "second"
    ];
  in
  homeRow "fzf" == homeEntry "fzf" both
  && homeRow "git" == homeEntry "git" both
  && homeRow "password-store" == null
  && homeRow "zsh" == homeEntry "zsh" both
  && (row "zsh").kind == "required"
  && homeRow "bat" == homeEntry "bat" [ "fixture" ]
  && (row "bat").kind == "hold-only"
  && lib.all (name: homeRow name == null) [
    "nix-output-monitor"
    "forma"
  ]
  &&
    row "gh" == {
      name = "gh";
      native = "github-cli";
      manager = "pacman";
      owner = "profile-dev";
      kind = "default";
      hold = false;
      homes = [ ];
    }
  &&
    row "yq" == {
      name = "yq";
      native = "yq";
      manager = "pacman";
      owner = "machine";
      kind = "machine";
      hold = false;
      homes = [ ];
    }
  # A Home Manager package keeps its Arch name, so a pacman copy is a duplicate.
  &&
    row "nix-output-monitor" == {
      name = "nix-output-monitor";
      native = "nix-output-monitor";
      manager = "home-manager";
      owner = "profile-dev";
      kind = "default";
      hold = false;
      homes = [
        "fixture"
        "second"
      ];
    }
  &&
    row "forma" == {
      name = "forma";
      native = null;
      manager = "home-manager";
      owner = "forma";
      kind = "required";
      hold = false;
      homes = [
        "fixture"
        "second"
      ];
    }
  &&
    row "yt-dlp" == {
      name = "yt-dlp";
      native = "yt-dlp";
      manager = "pacman";
      owner = "base";
      kind = "hold-only";
      hold = true;
      homes = [ ];
    };
assert
  etcFailed { packages.neovim.enable = false; } == [
    "packages.neovim withdraws neovim, which neovim requires"
  ];
assert
  etcFailed { packages.hyprland.enable = false; } == [
    "packages.hyprland withdraws hyprland, which desktop requires"
  ];
assert
  etcFailed {
    packages.zsh = {
      manage = false;
      hold = true;
    };
  } == [ "packages.zsh withdraws zsh, which base requires" ];
assert
  etcFailed { packages.zsh.arch = "zsh-git"; } == [
    "packages.zsh changes the platform name of zsh, which base requires"
  ];
assert
  etcFailed { packages.nano.manage = false; } == [ "packages.nano.manage = false needs hold = true" ];
# Only an inventory installs a Home Manager package; a machine cannot hold it,
# rename it or add it, and can withdraw a default one.
assert lib.all
  (
    entry:
    etcFailed { packages.nix-output-monitor = entry; } == [
      "packages.nix-output-monitor.hold, manage = false and arch do not apply: Home Manager installs nix-output-monitor"
    ]
  )
  [
    { hold = true; }
    { arch = "nom"; }
  ];
assert
  etcFailed { packages.nix-output-monitor.manage = false; } == [
    "packages.nix-output-monitor.hold, manage = false and arch do not apply: Home Manager installs nix-output-monitor"
    "packages.nix-output-monitor.manage = false needs hold = true"
  ];
# Home Manager installs from the nixpkgs path on Arch too.
assert
  etcFailed { packages.nix-output-monitor.nix = "fixture-missing"; } == [
    "packages.nix-output-monitor.nix: nixpkgs has no package fixture-missing, which profile-dev offers"
  ];
assert
  etcFailed { packages.winboat = { }; } == [
    "packages.winboat adds winboat, which Home Manager installs only with its feature"
  ];
assert
  etcFailed {
    packages.nix-output-monitor.enable = false;
    users.users.fixture.profiles.dev.enable = false;
  } == [ ];
assert
  etcFailed {
    packages.gh = { };
    packages.github-cli = { };
  } == [ "packages gh and github-cli resolve to one Arch package, github-cli" ];
assert
  etcFailed { packages.not-a-package.enable = false; } == [
    "packages.not-a-package.enable = false names not-a-package, which no Forma inventory offers"
  ];
assert
  etcFailed {
    boot.grub.kernelParams = [ "fbcon=nodefer" ];
    environment.etc."default/grub".text = "GRUB_CMDLINE_LINUX=\"\"";
  } == [ ''environment.etc."default/grub" names a path that another Forma owner writes'' ];
# profiles/base: a Git default.
assert plainAndDefault (c: c.programs.git.settings.init.defaultBranch) (v: {
  programs.git.settings.init.defaultBranch = v;
}) "trunk";
# lib/home/shell-files.nix: the Powerlevel10k file.
assert plainAndDefault (c: c.home.file.".p10k.zsh".source) (v: {
  home.file.".p10k.zsh".source = v;
}) ./fixtures/configuration.nix;
# lib/home/config-files.nix: a whole text, not a concatenation.
assert plainAndDefault (c: c.xdg.configFile."qt5ct/qt5ct.conf".text) (v: {
  xdg.configFile."qt5ct/qt5ct.conf".text = v;
}) "[Appearance]\n";
# modules/hyprland/home.nix: the configuration source; .zprofile keeps merging.
assert plainAndDefault (c: c.xdg.configFile."hypr".source) (v: {
  xdg.configFile."hypr".source = v;
}) ./fixtures;
assert
  let
    text =
      sessionLock:
      (fixtures.home [
        {
          desktop.sessionLock.enable = sessionLock;
          users.users.fixture.home.home.file.".zprofile".text = "export EDITOR=nvim\n";
        }
      ] "fixture").config.home.file.".zprofile".text;
  in
  # With the session lock, getty@tty1 starts the session.
  lib.hasInfix "uwsm start" (text false)
  && lib.hasInfix "EDITOR=nvim" (text false)
  && text true == "export EDITOR=nvim\n";
# modules/session-lock: the lock follows its package, so a machine that withdrew
# hyprlock still evaluates. An explicit lock needs the package.
assert !(evaluate [ { packages.hyprlock.enable = false; } ]).checked.desktop.sessionLock.active;
assert
  etcFailed {
    packages.hyprlock.enable = false;
    desktop.sessionLock.enable = true;
  } == [ "packages.hyprlock withdraws hyprlock, which session-lock requires" ];
# modules/assistant: a panel without a socket can answer nothing.
assert
  etcFailed { desktop.assistant.socket = null; } == [
    "desktop.assistant.enable needs desktop.assistant.socket, which the module of Premura sets"
  ];
# Speech without a panel would leave a socket that opens the microphone.
assert
  etcFailed {
    desktop.assistant = {
      enable = false;
      voice.input.enable = true;
    };
  } == [ "desktop.assistant.voice.input.enable needs desktop.assistant.enable" ];
# modules/cifra: one provider of the secrets, which only the session lock opens.
assert cifraFailed "fixture" { } == [ ];
assert
  cifraFailed "fixture" { services.gnomeKeyring.enable = lib.mkForce true; } == [
    "services.cifra.enable needs services.gnomeKeyring.enable = false"
  ];
assert
  cifraFailed "fixture" { desktop.sessionLock.enable = false; } == [
    "services.cifra.enable needs desktop.sessionLock.enable, because only the session lock opens its keyring"
  ];
assert cifraFailed "fixture" { desktop.enable = false; } == [ ];
assert
  cifraFailed "guarded" { } == [
    "services.cifra.enable needs a package of Cifra with user units, and ${inputs.cifra.packages.x86_64-linux.guarded.name} has none"
  ];
# modules/neovim/home.nix: the configuration source.
assert plainAndDefault (c: c.xdg.configFile."nvim".source) (v: {
  xdg.configFile."nvim".source = v;
}) ./fixtures;
# modules/git-credentials: the store of each option case, as the home writes it.
assert
  let
    credential =
      module: name: (fixtures.home [ module ] name).config.programs.git.settings.credential or { };
    storeOf = module: (credential module "fixture").credentialStore or null;
    pass.programs.pass.enable = true;
    noKeyring.services.gnomeKeyring.enable = false;
    second.users.users.second = fixtures.login {
      homeDirectory = "/home/second";
      profiles = [ "dev" ];
    };
  in
  storeOf { } == "secretservice"
  && storeOf pass == "secretservice"
  &&
    storeOf {
      imports = [
        pass
        noKeyring
      ];
    } == "gpg"
  && storeOf noKeyring == null
  && storeOf { programs.git.credentialStore = "none"; } == null
  && storeOf { packages.git-credential-manager.enable = false; } == null
  && storeOf { desktop.enable = false; } == null
  &&
    storeOf {
      imports = [
        pass
        { programs.git.credentialStore = "pass"; }
      ];
    } == "gpg"
  # The helpers of the system configuration end at the empty value.
  && lib.head (credential { } "fixture").helper == ""
  # Nothing unlocks the keyring of another account.
  && credential second "second" == { }
  &&
    (credential {
      imports = [
        second
        pass
      ];
    } "second").credentialStore == "gpg"
  &&
    storeOf { users.users.fixture.home.programs.git.settings.credential.credentialStore = "cache"; }
    == "cache";
assert
  etcFailed { programs.git.credentialStore = "pass"; } == [
    "programs.git.credentialStore = \"pass\" needs programs.pass.enable"
  ];
assert
  etcFailed {
    programs.git.credentialStore = "secret-service";
    packages.git-credential-manager.enable = false;
  } == [
    "programs.git.credentialStore = \"secret-service\" needs packages.git-credential-manager"
  ];
assert
  etcFailed {
    programs.git.credentialStore = "secret-service";
    services.gnomeKeyring.enable = false;
  } == [
    "programs.git.credentialStore = \"secret-service\" needs desktop.enable, and services.gnomeKeyring.enable or services.cifra.enable"
  ];
# modules/cifra: only the deployment user has Cifra and its store of Git.
assert
  let
    home =
      name:
      ((cifraFixtures "fixture").home [
        cifraModule
        {
          users.users.second = fixtures.login {
            homeDirectory = "/home/second";
            profiles = [ "dev" ];
          };
        }
      ] name).config;
    namesOf =
      name:
      lib.filter (
        file:
        lib.any (part: lib.hasInfix part file) [
          "cifra"
          "dbus-1"
          "gnome-keyring"
        ]
      ) (lib.attrNames (home name).home.file);
    storeOf = name: (home name).programs.git.settings.credential.credentialStore or null;
  in
  namesOf "fixture" != [ ]
  && storeOf "fixture" == "secretservice"
  && namesOf "second" == [ ]
  && !(lib.any (package: lib.hasPrefix "cifra" (lib.getName package)) (home "second").home.packages)
  && storeOf "second" == null;
# modules/zen-browser: one file holds the policies of Zen's package, of Forma
# and of the machine, because Zen reads only one.
assert
  let
    policies = module: (evaluate [ module ]).checked.programs.zenBrowser.policies;
    machine.programs.zenBrowser.policies = {
      DisableAppUpdate = false;
      ExtensionSettings."extension@example.org".installation_mode = "blocked";
    };
    merged = policies machine;
  in
  !merged.DisableAppUpdate
  && merged ? DefaultSerialGuardSetting
  && lib.length (lib.attrNames merged.ExtensionSettings) == 2
  && !(policies { programs.bitwarden.enable = false; } ? ExtensionSettings);
# modules/fcitx5/home.nix: an input-method variable.
assert plainAndDefault (c: c.home.sessionVariables.QT_IM_MODULE) (v: {
  home.sessionVariables.QT_IM_MODULE = v;
}) "ibus";
# modules/graphical-session/home.nix: a service command.
# Home Manager stores ExecStart as a list.
assert plainAndDefault (c: lib.toList c.systemd.user.services.vesktop.Service.ExecStart) (v: {
  systemd.user.services.vesktop.Service.ExecStart = v;
}) [ "/usr/bin/true" ];
# modules/graphical-session/home.nix: Vesktop keeps its key in the Secret Service
# of this account, when it has one.
assert
  let
    keyringFlags =
      name: module:
      let
        home = ((cifraFixtures "fixture").home [ module ] name).config;
      in
      map (lib.hasInfix "--password-store=gnome-libsecret") [
        (toString home.systemd.user.services.vesktop.Service.ExecStart)
        home.xdg.configFile."vesktop-flags.conf".text
      ];
    both = [
      true
      true
    ];
    neither = [
      false
      false
    ];
  in
  keyringFlags "fixture" { } == both
  && keyringFlags "fixture" cifraModule == both
  && keyringFlags "fixture" { services.gnomeKeyring.enable = false; } == neither
  &&
    keyringFlags "second" {
      users.users.second = fixtures.login {
        homeDirectory = "/home/second";
        profiles = [ "workstation" ];
        modules = [ "graphical-session" ];
      };
    } == neither;
# home.packages: a machine list merges with the Home Manager packages of Forma.
assert
  let
    names = map (p: p.pname or p.name) (homeWith { home.packages = [ pkgs.hello ]; }).home.packages;
  in
  builtins.elem "nix-output-monitor" names && builtins.elem "hello" names;
assert
  etcFailed { systemd.services.llama-swap.serviceConfig.ExecStart = "/usr/bin/true"; } == [
    "systemd.units.\"llama-swap.service\" renders a path that another Forma owner writes"
  ];
assert
  etcFailed { systemd.services.demo.restartFiles = [ "absent.conf" ]; } == [
    "systemd.units.\"demo.service\".restartFiles names absent.conf, which is no environment.etc entry"
  ];
# The AI module owns its units; Caddy only while the proxy is on, and a drop-in
# for it stays allowed.
assert lib.all ({ module, message }: etcFailed module == [ message ]) [
  {
    module.systemd.units."llama-swap.service".package = "pacman-contrib";
    message = "systemd.units.\"llama-swap.service\" is a unit that the AI module manages";
  }
  {
    module.systemd.units."llama-swap.service" = {
      text = "[Service]\n";
      overrideStrategy = "asDropin";
    };
    message = "systemd.units.\"llama-swap.service\" renders a path that another Forma owner writes";
  }
  {
    module.systemd.units."caddy.service".package = "pacman-contrib";
    message = "systemd.units.\"caddy.service\" is a unit that the AI module manages";
  }
  {
    module.systemd.units."caddy.service".text = "[Service]\n";
    message = "systemd.units.\"caddy.service\" renders a path that another Forma owner writes";
  }
];
assert lib.all (module: etcFailed module == [ ]) [
  {
    systemd.units."caddy.service" = {
      text = "[Service]\n";
      overrideStrategy = "asDropin";
    };
  }
  {
    programs.ai.llama.enable = false;
    systemd.units."caddy.service".text = "[Service]\n";
  }
];
assert (settingsOf hotspotOff).hotspot == null;
assert (settingsOf hotspotParentOff).hotspot == null;
# The system settings' cross-field rules apply only while a setting is managed.
assert lib.all ({ module, message }: etcFailed module == [ message ]) [
  {
    module.networking.hotspot.address = "192.0.2.0/24";
    message = "hotspot requires a usable host address";
  }
  {
    module.networking.hotspot.address = "192.0.2.255/24";
    message = "hotspot requires a usable host address";
  }
  {
    module.networking.hotspot.uplink = "wifi0";
    message = "hotspot and uplink must differ";
  }
  {
    module.networking.hotspot.band = "bg";
    message = "hotspot channel does not match band";
  }
  {
    module.i18n = {
      generated = [ "en_US.UTF-8" ];
      lang = "zh_TW.UTF-8";
    };
    message = "LANG must be generated";
  }
  {
    module.i18n.generated = [
      "en_US.UTF-8"
      "en_US.UTF-8"
    ];
    message = "duplicate generated locales";
  }
  {
    module.services.logind = {
      powerKey = null;
      lidSwitch = null;
    };
    message = "power must select an event";
  }
  {
    module.networking.firewall.rules = [
      {
        protocol = "tcp";
        fromPort = 22;
        toPort = 1;
      }
    ];
    message = "invalid firewall port range";
  }
  {
    module.services.ssh.remote.authorizedKeys.nobody = [ "ssh-ed25519 AAAA nobody" ];
    message = "services.ssh.remote.authorizedKeys.\"nobody\" must name a declared login user";
  }
  {
    module.networking.firewall.forwardRules = [ { from = "10.0.0.0/8"; } ];
    message = "a firewall forward rule needs an input or an output interface";
  }
];
# A firewall rule that a feature and the operator both declare is valid.
assert
  etcFailed {
    services.ssh.remote.enable = true;
    networking.firewall.rules = [
      {
        protocol = "tcp";
        fromPort = 22;
      }
    ];
  } == [ ];
# An unmanaged hotspot is not checked.
assert
  etcFailed {
    networking.networkmanager.enable = false;
    networking.hotspot.uplink = "wifi0";
  } == [ ];
assert switchesWork;
# The marker of a patched build names its source, not a store path: a lock
# update alone would otherwise rebuild the package and stop `forma switch`.
assert
  let
    markers =
      inputs:
      map (patched: patched.marker)
        ((import ./lib.nix { inherit inputs lib; }).evaluate [ ]).config.arch.patched;
  in
  markers inputs != [ ]
  && markers inputs == markers (inputs // { nixpkgs-unstable = inputs.nixpkgs; });
assert lib.all evaluates (outputValues (fixtures.flake [ ]));
assert lib.all (value: !evaluates value) (
  outputValues (fixtures.flake [ { packages.not-a-package.enable = false; } ])
);
assert minimalRole.lib.deploymentName == "fixture-minimal";
assert !minimalRole.lib.configuration.desktop.enable;
assert !(minimalRole.homeConfigurations."fixture@fixture".config.home.file ? ".zprofile");
assert !roleBelowHost.config.desktop.enable;
assert builtins.length merged.checked.networking.firewall.rules == 2;
assert override.checked.networking.hostname.name == "overridden";
assert !disabled.checked.services.powerpanel.enable;
assert !overriddenHome.config.programs.git.enable;
assert headlessHome.config.systemd.user.services == { };
assert !(headlessHome.config.home.file ? ".zprofile");
assert !(headlessHome.config.xdg.configFile ? "noctalia/storage.toml");
assert lib.all (name: (settingsOf disabled).${name} == null) [
  "locale"
  "timeZone"
  "timeSync"
  "journal"
  "power"
  "trim"
  "console"
];
assert packages.lizardbyte == [ ];
assert lib.all (name: !(builtins.hasAttr name home.config.systemd.user.services)) [
  "vesktop"
  "vicinae"
  "tailscale-systray"
];
assert !(builtins.hasAttr "noctalia/config.toml" home.config.xdg.configFile);
assert lib.all (homeDirectory: !(valid { users.users.fixture = { inherit homeDirectory; }; })) [
  "/home/"
  "/home/../outside"
  "/home/user/../other"
  "/home/user\n"
  "/home//user"
];
assert valid {
  users.users.second = {
    description = "Second login";
    homeDirectory = "/home/team/second";
    stateVersion = "26.05";
  };
};
assert valid {
  users.users.fixture.development = {
    neovimPath = "/home/fixture/src/neovim";
    hyprlandPath = "/home/fixture/src/hyprland";
  };
};
assert valid {
  users.users.fixture.development.links.".config/ghostty" = "/home/fixture/src/ghostty";
};
# A file declared inside a linked directory would be written into the source.
assert
  !(builtins.tryEval
    (fixtures.home [
      {
        users.users.fixture = {
          development.links.notes = "/home/fixture/src/notes";
          home.home.file."notes/today.md".text = "";
        };
      }
    ] "fixture").activationPackage.drvPath
  ).success;
assert lib.all (module: !(valid module)) [
  { typo = true; }
  { deployment.username = lib.mkForce "missing"; }
  { users.users.fixture.admin = lib.mkForce false; }
  { users.users.fixture.description = 42; }
  { users.users.fixture.modules.unknown.enable = true; }
  { users.users.fixture.development.neovimPath = "relative/path"; }
  { users.users.fixture.development.hyprlandPath = 123; }
  { users.users.fixture.development.unknown = "invalid"; }
  { users.users.fixture.development.links.".config/ghostty" = "relative/path"; }
  { users.users.fixture.development.links."/etc/ghostty" = "/home/fixture/src/x"; }
  { users.users.fixture.development.links."../outside" = "/home/fixture/src/x"; }
  { users.users.fixture.development.links.".config/nvim" = "/home/fixture/src/x"; }
  { users.users.fixture.development.links.".config/nvim/lua" = "/home/fixture/src/x"; }
  { users.users.fixture.development.links.".config" = "/home/fixture/src/x"; }
  { users.users.fixture.development.links.".claude/skills/work" = "/home/fixture/src/x"; }
  {
    users.users.Bad = {
      description = "Invalid name";
      homeDirectory = "/home/bad";
      stateVersion = "26.05";
    };
  }
  { hardware.initramfs.images = [ "/boot/../etc/image" ]; }
  {
    users.users.second = {
      description = "Duplicate home";
      homeDirectory = "/home/fixture";
      stateVersion = "26.05";
    };
  }
  { networking.firewal.enable = true; }
  { services.fstrim.enable = "yes"; }
  { services.powerpanel.runtimeThreshold = -1; }
  { services.powerpanel.lowbattThreshold = 100; }
  { networking.hostname.name = "../bad"; }
  {
    networking.firewall.rules = [
      {
        protocol = "tcp";
        fromPort = 0;
      }
    ];
  }
  { users.users.fixture.profiles.unknown.enable = true; }
];
pkgs.linkFarm "configuration-fixtures" [
  {
    name = "minimal";
    path = minimal.packages.x86_64-linux.deployment;
  }
  {
    name = "minimal-role-home";
    path = minimalRole.homeConfigurations."fixture@fixture".activationPackage;
  }
  {
    name = "fresh-install";
    path = freshInstall.packages.x86_64-linux.deployment;
  }
  {
    name = "headless-home";
    path = headlessHome.activationPackage;
  }
  {
    name = "overridden-home";
    path = overriddenHome.activationPackage;
  }
  {
    name = "disabled-features-home";
    path = home.activationPackage;
  }
]
