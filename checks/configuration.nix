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
  # What `nacre install` writes for a new machine, without this host's defaults.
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
  overrideModule =
    { lib, ... }:
    {
      networking.hostname.name = "overridden";
      time.timeZone = "UTC";
      networking.firewall.rules = lib.mkForce [ ];
      users.users.fixture.home = {
        programs.git.enable = false;
        home.packages = [ pkgs.hello ];
      };
    };
  override = evaluate [ overrideModule ];
  headlessHome = fixtures.home [ { desktop.enable = false; } ] "fixture";
  winboatHome = fixtures.home [
    {
      programs.winboat.enable = true;
      users.users.fixture.modules.hyprland.enable = false;
    }
  ] "fixture";
  winboatWithPackage = fixtures.home [
    {
      programs.winboat.enable = true;
      packages.winboat.source = "nix";
    }
  ] "fixture";
  independentWinboat = evaluate [ { packages.winboat.arch.aur = true; } ];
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
    lib.getAttrFromPath path base.config
    && !(lib.getAttrFromPath path result.config)
    && builtins.seq result.checked true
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
  # The system settings that platforms realize.
  settingsOf = evaluated: evaluated.checked.system.settings;
  hotspotOff = evaluate [ { networking.hotspot.enable = false; } ];
  hotspotParentOff = evaluate [
    {
      networking.hotspot.enable = true;
      networking.networkmanager.enable = false;
    }
  ];
  hotspotOverride = evaluate [
    {
      networking.hotspot = {
        enable = true;
        channel = 149;
      };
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
      sysctl = lib.filterAttrs (_: value: value != null) checked.boot.kernel.sysctl;
    in
    {
      keys = lib.filter (key: builtins.elem key forwarding) (builtins.attrNames sysctl);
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
    ]
    ++ map (configuration: builtins.seq configuration true) (
      builtins.attrValues machine.lib.configurations
    );
  evaluates = value: (builtins.tryEval (builtins.deepSeq value true)).success;
  # A machine home module overrides the defaults of Nacre's home modules.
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
assert
  builtins.length (
    lib.filter (package: lib.getName package == "winboat") winboatHome.config.home.packages
  ) == 1;
assert
  builtins.length (
    lib.filter (package: lib.getName package == "winboat") winboatWithPackage.config.home.packages
  ) == 1;
assert independentWinboat.config.resolvedPackages.winboat.source == "native";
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
    "environment.etc.\"passwd\" names a path that another Nacre owner writes"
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
assert
  kernelOf { virtualization.enable = true; } == {
    keys = forwarding;
    modules = [
      "bridge"
      "br_netfilter"
      "veth"
    ];
  };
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
# modules/packages: machine entries add, withdraw, switch and hold packages.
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
            gh = {
              source = "native";
              hold = true;
            };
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
# A hold-only entry holds a package that Nacre does not install.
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
# Machine entries switch packages between the distribution and every home.
assert
  let
    machine = fixtures.flake [
      {
        packages = {
          ripgrep.source = "native";
          jq.source = "native";
          yq.source = "nix";
          yt-dlp.source = "nix";
          gh.source = "native";
        };
      }
    ];
    inherit (machine.lib.configuration) arch;
    names = map lib.getName machine.homeConfigurations."fixture@fixture".config.home.packages;
  in
  builtins.elem "ripgrep" arch.pacman
  && builtins.elem "jq" arch.pacman
  && !builtins.elem "yt-dlp" arch.pacman
  && lib.all (name: !builtins.elem name names) [
    "ripgrep"
    "jq"
    "gh"
  ]
  && builtins.elem "yq" names
  && builtins.elem "yt-dlp" names;
# Profile packages reach only the homes that select the profile; machine Nix
# entries reach every home.
assert
  let
    machine = fixtures.flake [
      {
        desktop.enable = false;
        packages.yq.source = "nix";
        users.users.second = fixtures.login {
          homeDirectory = "/home/second";
          profiles = [ "base" ];
        };
      }
    ];
    homeOf = name: machine.homeConfigurations."${name}@fixture".config;
    names = name: map lib.getName (homeOf name).home.packages;
    overridden =
      (fixtures.home [
        { users.users.fixture.home.programs.zsh.shellAliases.v = "vim"; }
      ] "fixture").config.programs.zsh.shellAliases.v;
  in
  lib.all (name: builtins.elem name (names "fixture")) [
    "gh"
    "neovim"
    "yq"
  ]
  && lib.all (name: !builtins.elem name (names "second")) [
    "gh"
    "neovim"
  ]
  && builtins.elem "yq" (names "second")
  && !builtins.elem "cava" (names "fixture" ++ names "second")
  && (homeOf "fixture").programs.zsh.shellAliases.v == "nvim"
  && !((homeOf "second").programs.zsh.shellAliases ? v)
  && overridden == "vim";
# lib.packageManifest: each row's kind, owner and homes, Nacre's own home
# packages, a withdrawn package that stays held, and the packages that a home
# installs outside Nacre's entries.
assert
  let
    manifest =
      (fixtures.flake [
        {
          desktop.enable = false;
          packages.yq.source = "nix";
          packages.yt-dlp = {
            enable = false;
            hold = true;
          };
          # A registry pname that differs from its logical name, and a
          # withdrawn, held package that the home installs on its own.
          packages.fixture-tool = {
            source = "nix";
            nix = "python3Packages.httpie";
          };
          packages.bat = {
            source = "native";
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
      source = "nix";
      native = null;
      manager = "nix";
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
  && homeRow "password-store" == homeEntry "password-store" [ "fixture" ]
  && homeRow "zsh" == homeEntry "zsh" both
  && (row "zsh").kind == "required"
  && homeRow "bat" == homeEntry "bat" [ "fixture" ]
  && (row "bat").kind == "hold-only"
  && lib.all (name: homeRow name == null) [
    "httpie"
    "gh"
    "nacre"
  ]
  &&
    row "gh" == {
      name = "gh";
      source = "nix";
      native = "github-cli";
      manager = "nix";
      owner = "profile-dev";
      kind = "default";
      hold = false;
      homes = [ "fixture" ];
    }
  &&
    row "yq" == {
      name = "yq";
      source = "nix";
      native = "yq";
      manager = "nix";
      owner = "machine";
      kind = "machine";
      hold = false;
      homes = [
        "fixture"
        "second"
      ];
    }
  &&
    row "nacre" == {
      name = "nacre";
      source = "nix";
      native = null;
      manager = "nix";
      owner = "nacre";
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
      source = "native";
      native = "yt-dlp";
      manager = "pacman";
      owner = "base";
      kind = "hold-only";
      hold = true;
      homes = [ ];
    };
assert
  etcFailed { packages.lsd.source = "native"; } == [
    "packages.lsd.source changes the source of lsd, which profile-base requires"
  ];
assert
  etcFailed { packages.neovim.enable = false; } == [
    "packages.neovim withdraws neovim, which neovim requires"
  ];
assert
  etcFailed { packages.nix-output-monitor.source = "native"; } == [
    "packages.nix-output-monitor.source cannot be native: no distribution package provides nix-output-monitor"
  ];
assert
  etcFailed {
    packages = {
      fixture-missing.source = "nix";
      fixture-set = {
        source = "nix";
        nix = "lib";
      };
      fixture-alias = {
        source = "nix";
        nix = "AusweisApp2";
      };
    };
  } == [
    "packages.fixture-alias.nix: nixpkgs has no package AusweisApp2"
    "packages.fixture-missing.nix: nixpkgs has no package fixture-missing"
    "packages.fixture-set.nix: nixpkgs has no package lib"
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
  etcFailed { packages.zsh.source = "nix"; } == [
    "packages.zsh.source changes the source of zsh, which base requires"
  ];
assert
  etcFailed { packages.zsh.arch = "zsh-git"; } == [
    "packages.zsh changes the platform name of zsh, which base requires"
  ];
assert
  etcFailed { packages.nano.manage = false; } == [ "packages.nano.manage = false needs hold = true" ];
assert
  etcFailed {
    packages.nano = {
      manage = false;
      hold = true;
      source = "nix";
    };
  } == [
    "packages.nano.hold applies only to native packages; the flake lock pins Nix packages"
    "packages.nano.manage = false needs a native source"
  ];
assert
  etcFailed {
    packages.gh = { };
    packages.github-cli = { };
  } == [ "packages gh and github-cli resolve to one Arch package, github-cli" ];
assert
  etcFailed { packages.gimp.source = "nix"; } == [
    "packages.gimp.source cannot be nix: only the distribution installs gimp"
  ];
assert
  etcFailed { packages.not-a-package.enable = false; } == [
    "packages.not-a-package.enable = false names not-a-package, which no Nacre inventory offers"
  ];
assert
  etcFailed {
    packages.jq = {
      source = "nix";
      hold = true;
    };
  } == [ "packages.jq.hold applies only to native packages; the flake lock pins Nix packages" ];
assert
  etcFailed {
    packageInventory = {
      fixture-a = {
        enable = true;
        defaults = [ "fixture-tool" ];
      };
      fixture-b = {
        enable = false;
        defaults = [
          {
            name = "fixture-tool";
            source = "nix";
          }
        ];
      };
    };
  } == [ "inventories fixture-a, fixture-b give fixture-tool different sources" ];
assert
  etcFailed {
    boot.grub.kernelParams = [ "fbcon=nodefer" ];
    environment.etc."default/grub".text = "GRUB_CMDLINE_LINUX=\"\"";
  } == [ ''environment.etc."default/grub" names a path that another Nacre owner writes'' ];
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
      (homeWith { home.file.".zprofile".text = "export EDITOR=nvim\n"; }).home.file.".zprofile".text;
  in
  lib.hasInfix "uwsm start" text && lib.hasInfix "EDITOR=nvim" text;
# modules/neovim/home.nix: the configuration source.
assert plainAndDefault (c: c.xdg.configFile."nvim".source) (v: {
  xdg.configFile."nvim".source = v;
}) ./fixtures;
# profiles/dev: the password store.
assert plainAndDefault (c: c.programs.password-store.enable) (v: {
  programs.password-store.enable = v;
}) false;
# modules/fcitx5/home.nix: an input-method variable.
assert plainAndDefault (c: c.home.sessionVariables.QT_IM_MODULE) (v: {
  home.sessionVariables.QT_IM_MODULE = v;
}) "ibus";
# modules/graphical-session/home.nix: a service command.
# Home Manager stores ExecStart as a list.
assert plainAndDefault (c: lib.toList c.systemd.user.services.vesktop.Service.ExecStart) (v: {
  systemd.user.services.vesktop.Service.ExecStart = v;
}) [ "/usr/bin/true" ];
# profiles/workstation: packages keep merging.
assert
  let
    names = map (p: p.pname or p.name) (homeWith { home.packages = [ pkgs.hello ]; }).home.packages;
  in
  builtins.elem "cava" names && builtins.elem "hello" names;
assert
  etcFailed { systemd.services.llama-swap.serviceConfig.ExecStart = "/usr/bin/true"; } == [
    "systemd.units.\"llama-swap.service\" renders a path that another Nacre owner writes"
  ];
assert (settingsOf hotspotOverride).hotspot.channel == 149;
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
    module.networking.firewall.provider = "ufw";
    message = "networking.firewall.provider is removed: Nacre loads its own nftables ruleset in place of UFW; see docs/firewall.md";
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
assert lib.all evaluates (outputValues (fixtures.flake [ ]));
assert lib.all (value: !evaluates value) (
  outputValues (fixtures.flake [ { packages.not-a-package.enable = false; } ])
);
assert minimalRole.lib.deploymentName == "fixture-minimal";
assert !minimalRole.lib.configuration.desktop.enable;
assert !(minimalRole.homeConfigurations."fixture@fixture".config.home.file ? ".zprofile");
assert !roleBelowHost.config.desktop.enable;
assert builtins.length merged.checked.networking.firewall.rules == 2;
assert
  override.checked.networking.hostname.name == "overridden"
  && (settingsOf override).timeZone == "UTC";
assert override.checked.networking.firewall.rules == [ ];
assert !disabled.checked.services.powerpanel.enable;
assert !overriddenHome.config.programs.git.enable;
assert builtins.elem pkgs.hello overriddenHome.config.home.packages;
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
assert lib.all (module: !(valid module)) [
  { typo = true; }
  { deployment.username = lib.mkForce "missing"; }
  { users.users.fixture.admin = lib.mkForce false; }
  { users.users.fixture.description = 42; }
  { users.users.fixture.modules.unknown.enable = true; }
  { users.users.fixture.development.neovimPath = "relative/path"; }
  { users.users.fixture.development.hyprlandPath = 123; }
  { users.users.fixture.development.unknown = "invalid"; }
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
