# Home composition checks: projected files, session units and the boundaries
# of Forma's home projections.
{
  pkgs,
  home,
  inputs,
  adapterPython,
  pythonTest,
}:
let
  inherit (pkgs) lib;
  fixtures = import ../../checks/lib.nix { inherit inputs lib; };
  desktopPolicy = (fixtures.evaluate [ ]).config.arch;
  headlessPolicy = (fixtures.evaluate [ { desktop.enable = false; } ]).config.arch;
  packageNames = policy: policy.pacman ++ policy.aur ++ policy.lizardbyte;
  nativeDesktopPackages = map (lib.removeSuffix "-bin") (
    lib.subtractLists (packageNames headlessPolicy) (packageNames desktopPolicy)
  );
  nativeGraphicalUnits = builtins.attrNames (
    lib.filterAttrs (
      _: service: builtins.elem "graphical-session.target" (lib.toList (service.Unit.PartOf or [ ]))
    ) home.config.systemd.user.services
  );
  # A minimal session home; the full variant adds OpenRazer, Noctalia storage and
  # the plugins of Noctalia.
  fixture =
    full:
    let
      username = if full then "tester" else "second";
    in
    fixtures.home [
      {
        hardware.openrazer.enable = full;
        desktop.taskbar.enable = full;
        desktop.assistant = {
          enable = full;
          socket = if full then "/run/fixture/acp.sock" else null;
          voice.input.enable = full;
        };
        users.users.${username} = fixtures.login {
          homeDirectory = if full then "/home/tester" else "/home/team/second";
          modules = [ "graphical-session" ] ++ lib.optional full "noctalia-storage";
        };
      }
    ] username;
  # The unit of Noctalia in four homes: two that differ elsewhere, one with
  # another plugin, and one without the plugin.
  noctaliaUnits =
    map
      (
        {
          home ? { },
          taskbar ? true,
        }:
        (fixtures.home [
          {
            desktop.taskbar.enable = taskbar;
            users.users.tester =
              fixtures.login {
                homeDirectory = "/home/tester";
                modules = [ "graphical-session" ];
              }
              // {
                inherit home;
              };
          }
        ] "tester").config.xdg.configFile."systemd/user/noctalia.service".source
      )
      [
        { }
        { home.home.file.other.text = ""; }
        { home.xdg.dataFile."noctalia/plugins/taskbar".source = ./tests; }
        { taskbar = false; }
      ];
  sessionTest =
    name: full:
    pythonTest name {
      file = ./tests/test_session.py;
      packages = [
        pkgs.bash
        pkgs.coreutils
      ];
      inputs = {
        units = "${(fixture full).activationPackage}/home-files/.config/systemd/user";
        storage = full;
        openrazer = full;
        plugins = full;
        noctalia = map toString noctaliaUnits;
      };
    };
  loginHome = fixtures.home [
    {
      users.users.login = fixtures.login {
        homeDirectory = "/home/login";
        modules = [ "hyprland" ];
      };
    }
  ] "login";
  loginProfile = pkgs.writeText "fixture-zprofile" loginHome.config.home.file.".zprofile".text;
  winboatHome = fixtures.home [
    {
      programs.winboat.enable = true;
      users.users.fixture.modules.hyprland.enable = false;
    }
  ] "fixture";
in
{
  overview = import ../../modules/overview/checks.nix { inherit pkgs; };
  inherit (import ../../modules/session-lock/checks.nix { inherit pkgs pythonTest; }) session-start;
  inherit
    (import ../../modules/taskbar/checks.nix {
      inherit pkgs pythonTest;
      inherit (inputs.nixpkgs-unstable.legacyPackages.${pkgs.stdenv.hostPlatform.system}) noctalia;
    })
    taskbar
    taskbar-scene
    taskbar-strip
    ;
  inherit
    (import ../../modules/assistant/checks.nix {
      inherit pkgs pythonTest;
      inherit (inputs.nixpkgs-unstable.legacyPackages.${pkgs.stdenv.hostPlatform.system})
        noctalia
        python3
        quickshell
        ;
    })
    assistant
    assistant-button
    assistant-panel
    assistant-plugin
    assistant-speech
    ;
  herdr-focus = import ../../modules/herdr/checks.nix { inherit pkgs pythonTest; };
  noctalia-config = import ../../modules/noctalia/preferences/checks.nix {
    inherit pkgs adapterPython pythonTest;
  };
  noctalia-policy = pythonTest "noctalia-policy-tests" {
    file = ../../modules/noctalia/preferences/tests/test_policy.py;
    python = adapterPython;
    inputs.policy = ../../modules/noctalia/preferences/policy.py;
  };
  noctalia-preferences = import ../../modules/noctalia/preferences/projection-check.nix {
    inherit pkgs fixtures pythonTest;
  };
  graphical-session-ordering = sessionTest "graphical-session-ordering" true;
  minimal-session-ordering = sessionTest "minimal-session-ordering" false;
  home-projection = pythonTest "home-projection-check" {
    file = ./tests/test_projection.py;
    packages = [
      pkgs.bash
      pkgs.coreutils
      pkgs.zsh
    ];
    inputs = {
      script = ./check-projection.sh;
      inherit loginProfile;
    };
  };
  home-development-mode =
    let
      devHome = fixtures.home [
        {
          users.users.tester = fixtures.login {
            homeDirectory = "/home/tester";
            profiles = [ "dev" ];
            modules = [ "hyprland" ];
            sources.hyprland = pkgs.writeTextDir "hyprland.lua" "-- replacement fixture";
            development = {
              neovimPath = "/home/tester/src/neovim";
              hyprlandPath = "/home/tester/src/hyprland";
              skillsPath = "/home/tester/src/skills";
              # A home file and an XDG directory that baselines declare.
              links = {
                ".p10k.zsh" = "/home/tester/src/dotfiles/p10k.zsh";
                ".config/btop" = "/home/tester/src/dotfiles/btop";
              };
            };
          };
        }
      ] "tester";
    in
    assert devHome.config.xdg.configFile.nvim.source != inputs.nvim-config;
    pkgs.runCommand "home-development-mode" { generation = devHome.activationPackage; } ''
      config="$generation/home-files/.config/hypr"
        test -d "$config"
        test ! -L "$config"
        test "$(readlink "$config/hyprland-source.lua")" = /home/tester/src/hyprland/hyprland.lua
      skills="$generation/home-files"
      for directory in .claude/skills .agents/skills; do
        test "$(readlink -m "$skills/$directory/work")" = /home/tester/src/skills/skills/work
        [[ $(readlink -m "$skills/$directory/tdd") == /nix/store/* ]]
      done
      files="$generation/home-files"
      test "$(readlink -m "$files/.p10k.zsh")" = /home/tester/src/dotfiles/p10k.zsh
      test -L "$files/.config/btop"
      test "$(readlink -m "$files/.config/btop")" = /home/tester/src/dotfiles/btop
      [[ $(readlink -m "$files/.config/fastfetch") == /nix/store/* ]]
      touch "$out"
    '';
  home-config-sources =
    let
      hypr = pkgs.writeTextDir "hyprland.lua" "-- replacement fixture";
      nvim = pkgs.writeTextDir "init.lua" "-- replacement fixture";
      sourcedHome = fixtures.home [
        {
          users.users.tester = fixtures.login {
            homeDirectory = "/home/tester";
            profiles = [ "dev" ];
            modules = [ "hyprland" ];
            sources = {
              hyprland = hypr;
              neovim = nvim;
            };
          };
        }
      ] "tester";
    in
    pkgs.runCommand "home-config-sources" { generation = sourcedHome.activationPackage; } ''
      cmp "$generation/home-files/.config/hypr/hyprland.lua" "${hypr}/hyprland.lua"
      cmp "$generation/home-files/.config/nvim/init.lua" "${nvim}/init.lua"
      touch "$out"
    '';
  # A container keeps the mount paths of its creation. A store path among them
  # breaks it when the garbage collection removes the generation that made it.
  winboat-answer-script =
    pkgs.runCommand "winboat-answer-script" { generation = winboatHome.activationPackage; }
      ''
        app=$generation/home-path/share/winboat/resources/app.asar
        mount=$(grep -aoE "[^\"'\`]+:/run/answer\.sh:ro" "$app" | sort -u)
        source=''${mount%:/run/answer.sh:ro}
        case $source in
        "\''${HOME}/"*) ;;
        *)
          echo "the container mounts $source, which is not in the home" >&2
          exit 1
          ;;
        esac
        script=$generation/home-files/''${source#"\''${HOME}/"}
        [ -f "$script" ] && [ -x "$script" ] || {
          echo "the home has no executable $source" >&2
          exit 1
        }
        touch "$out"
      '';
  # The directory that the WinBoat guest writes its report into is private, also
  # when the guest made it first. The directory above it keeps its mode.
  winboat-report-directory =
    let
      activate = pkgs.writeShellScript "create-winboat-report-directory" ''
        set -eu
        run() { "$@"; }
        ${winboatHome.config.home.activation.createWinboatReportDirectory.data}
      '';
    in
    pkgs.runCommand "winboat-report-directory" { } ''
      report=.local/state/nix-config/winboat
      mkdir -p new "guest/$report"
      chmod 777 "guest/$report" "guest/''${report%/*}"
      for home in new guest; do
        (umask 0000 && HOME=$PWD/$home ${activate})
        mode=$(stat -c %a "$home/$report")
        [ "$mode" = 700 ] || { echo "$home: mode $mode" >&2; exit 1; }
      done
      # A link there would give its target the private mode.
      mkdir -p "link/''${report%/*}" target
      ln -s "$PWD/target" "link/$report"
      if HOME=$PWD/link ${activate}; then
        echo "the activation followed a symlink" >&2
        exit 1
      fi
      mode=$(stat -c %a target)
      [ "$mode" = 755 ] || { echo "the target of the link has mode $mode" >&2; exit 1; }

      mode=$(stat -c %a "guest/''${report%/*}")
      [ "$mode" = 777 ] || { echo "the parent has mode $mode" >&2; exit 1; }
      touch "$out"
    '';
  arch-graphical-session = pythonTest "arch-graphical-session-check" {
    file = ./tests/check_session.py;
    inputs = {
      units = nativeGraphicalUnits;
      packages = nativeDesktopPackages;
      unitDirectory = "${home.activationPackage}/home-files/.config/systemd/user";
      profile = home.config.home.path;
    };
  };
}
