# systemd user services of the Hyprland session; UWSM starts the session and
# these units start its applications.
{
  config,
  lib,
  pkgs,
  inputs,
  formaConfig,
  ...
}:
let
  baseline = (import ../../lib/baseline.nix lib).tree;
  # Each default at priority 1100: a machine's plain definition replaces it.
  when = condition: body: lib.mkIf condition (baseline body);
  systemBin = formaConfig.desktop.paths.bin;
  openrazerUnit = formaConfig.hardware.openrazer.unit;
  bin = name: "${systemBin}/${name}";
  hyprpolkitagentExecutable = formaConfig.desktop.paths.hyprpolkitagent;
  # Vesktop 1.6.7 on this Hyprland/Electron combination fails to remap a hidden
  # native Wayland window. Keep the workaround app-local, including CLI launches.
  vesktopPlatformFlag = "--ozone-platform=x11";
  # On Hyprland, Electron takes the Secret Service only with this option. Only
  # the session of the deployment user unlocks one.
  vesktopFlags = [
    vesktopPlatformFlag
  ]
  ++ lib.optional (
    (formaConfig.services.gnomeKeyring.active || formaConfig.services.cifra.active)
    && config.home.username == formaConfig.deployment.username
  ) "--password-store=gnome-libsecret";
  graphicalUnit = {
    After = [ "graphical-session.target" ];
    PartOf = [ "graphical-session.target" ];
    ConditionEnvironment = [ "WAYLAND_DISPLAY" ];
  };
  trayConsumerUnit = graphicalUnit // {
    After = [
      "graphical-session.target"
      "noctalia.service"
    ];
    Wants = [ "noctalia.service" ];
  };
  waitForStatusNotifierWatcher = lib.escapeShellArgs [
    (bin "bash")
    "${./wait-for-tray.sh}"
    (bin "busctl")
    (bin "sleep")
    "10"
  ];
  # Vicinae can run without a tray; timeout deliberately permits degraded startup.
  restartableService = {
    Restart = "on-failure";
    RestartSec = "2s";
    TimeoutStopSec = "5s";
  };
  speech = formaConfig.desktop.assistant.enable && formaConfig.desktop.assistant.voice.input.enable;
in
{
  imports = [ ../noctalia/session.nix ];

  systemd.user = {
    # Start new units, restart changed ones and stop removed ones; unchanged
    # units keep running.
    startServices = baseline "sd-switch";

    sockets.assistant-speech = when speech {
      Unit = {
        Description = "Socket of the speech of the assistant";
        PartOf = [ "graphical-session.target" ];
      };
      Socket = {
        ListenStream = "%t/nix-config/assistant-speech.sock";
        SocketMode = "0600";
        RemoveOnStop = true;
      };
      Install.WantedBy = [ "graphical-session.target" ];
    };

    services = {
      hyprpolkitagent = when formaConfig.desktop.hyprpolkitagent.enable {
        Unit = graphicalUnit // {
          Description = "Hyprland Polkit authentication agent";
        };
        Service = restartableService // {
          ExecStart = hyprpolkitagentExecutable;
          Slice = "session.slice";
        };
        Install.WantedBy = [ "graphical-session.target" ];
      };

      vicinae = when formaConfig.programs.vicinae.enable {
        Unit = trayConsumerUnit // {
          Description = "Vicinae launcher daemon";
          Documentation = [ "https://docs.vicinae.com" ];
          Requires = [ "dbus.socket" ];
          # Vicinae claims the watcher name when the shell disappears. Stop it
          # first (inverse After order), and restart it after the shell returns.
          BindsTo = [ "noctalia.service" ];
          PartOf = graphicalUnit.PartOf ++ [ "noctalia.service" ];
        };
        Service = {
          Type = "simple";
          Environment = [ "VICINAE_OVERRIDES=%h/.config/vicinae/nix-managed.json" ];
          ExecStartPre = waitForStatusNotifierWatcher;
          TimeoutStartSec = "15s";
          ExecStart = "${bin "vicinae"} server --replace";
          ExecReload = "${bin "kill"} -HUP $MAINPID";
          KillMode = "process";
          Restart = "always";
          RestartSec = "60s";
        };
        Install.WantedBy = [ "graphical-session.target" ];
      };

      quickshell-overview = when formaConfig.desktop.overview.enable {
        Unit = graphicalUnit // {
          Description = "Quickshell workspace overview";
          # Quickshell reads its configuration at its start only.
          X-Restart-Triggers = [ "${config.xdg.configFile.quickshell.source}" ];
          # Quickshell 0.3.2 can exit when a window closes during a capture. So
          # the unit returns at once, and only a broken configuration, which
          # fails 20 times within 15 seconds, leaves it failed.
          StartLimitIntervalSec = 60;
          StartLimitBurst = 20;
        };
        Service = restartableService // {
          # Quickshell never sees a theme file whose directory appears later.
          ExecStartPre = "${bin "mkdir"} -p %S/nix-config";
          ExecStart = "${bin "quickshell"} -c overview";
          RestartSec = "500ms";
          Slice = "session-graphical.slice";
        };
        Install.WantedBy = [ "graphical-session.target" ];
      };

      quickshell-assistant = when formaConfig.desktop.assistant.enable {
        # A unit of its own: the overview can exit during a capture, which would
        # cancel the open question.
        Unit = graphicalUnit // {
          Description = "Quickshell panel of the assistant";
          X-Restart-Triggers = [ "${config.xdg.configFile."quickshell/assistant".source}" ];
        };
        Service = restartableService // {
          # The panel holds 110 MiB with this renderer and 210 MiB with the
          # default one, which also takes graphics memory from the local model.
          #
          # Qt turns on the stem darkening of FreeType for CFF fonts, such as Noto
          # Sans CJK. This renderer shows it, so normal text looked bold. Qt also
          # overrides `no-stem-darkening`, so each amount of the curve is 0 here.
          Environment = [
            "QT_QUICK_BACKEND=software"
            "FREETYPE_PROPERTIES=cff:darkening-parameters=500,0,1000,0,1667,0,2333,0"
          ];
          ExecStartPre = "${bin "mkdir"} -p %S/nix-config";
          ExecStart = "${bin "quickshell"} -c assistant";
          # The state for the bar button. systemd removes it with the process.
          RuntimeDirectory = "nix-config-assistant";
          # The panel needs about 110 MiB. A fault in it must not take the memory
          # of the session.
          MemoryMax = "512M";
          Slice = "session-graphical.slice";
        };
        Install.WantedBy = [ "graphical-session.target" ];
      };

      # The socket starts it at the press of the key, and it ends by itself.
      assistant-speech = when speech {
        Unit = {
          Description = "Speech of the assistant";
          PartOf = [ "assistant-speech.socket" ];
        };
        Service = {
          ExecStart = import ../assistant/speech.nix {
            pkgs = inputs.nixpkgs-unstable.legacyPackages.${pkgs.stdenv.hostPlatform.system};
            bin = systemBin;
          };
          Slice = "session-graphical.slice";
          TimeoutStopSec = "5s";
          # systemd ignores SIGPIPE by default. Then `pw-record` goes on with an
          # open microphone when its reader is gone.
          IgnoreSIGPIPE = false;
          # Speech stays on the machine and in the memory: no network, no place
          # for a file, no swap and no core dump. PrivateTmp alone leaves four
          # directories open for writing.
          RestrictAddressFamilies = "AF_UNIX";
          ProtectSystem = "strict";
          ProtectHome = "read-only";
          PrivateTmp = true;
          # A path that does not exist, as in a container, is no error.
          ReadOnlyPaths = "-/tmp -/var/tmp -/dev/shm -/dev/mqueue";
          MemoryMax = "3G";
          MemorySwapMax = 0;
          LimitCORE = 0;
        };
      };

      polychromatic-tray = when formaConfig.hardware.openrazer.active {
        Unit = trayConsumerUnit // {
          Description = "Polychromatic tray applet";
          After = trayConsumerUnit.After ++ [ openrazerUnit ];
          Wants = trayConsumerUnit.Wants ++ [ openrazerUnit ];
        };
        Service = restartableService // {
          ExecStart = bin "polychromatic-tray-applet";
          Slice = "app-graphical.slice";
        };
        Install.WantedBy = [ "graphical-session.target" ];
      };

      tailscale-systray =
        when (formaConfig.services.tailscale.enable && formaConfig.desktop.tailscaleTray.enable)
          {
            Unit = trayConsumerUnit // {
              Description = "Tailscale systray";
            };
            Service = restartableService // {
              ExecStart = "${bin "tailscale"} systray";
              Slice = "app-graphical.slice";
            };
            Install.WantedBy = [ "graphical-session.target" ];
          };

      vesktop = when formaConfig.programs.vesktop.enable {
        Unit = trayConsumerUnit // {
          Description = "Vesktop communication client";
        };
        Service = restartableService // {
          ExecStartPre = "${bin "sleep"} 3";
          ExecStart = "${bin "vesktop"} --start-minimized ${toString vesktopFlags}";
          RestartSec = "5s";
          Slice = "app-graphical.slice";
          TimeoutStopSec = "10s";
        };
        Install.WantedBy = [ "graphical-session.target" ];
      };
    };
  };

  xdg.configFile = {
    # The Arch launcher reads this after electron-flags.conf. Do not force all
    # Electron applications onto XWayland or replace the native executable.
    "vesktop-flags.conf" = when formaConfig.programs.vesktop.enable {
      text = lib.concatLines vesktopFlags;
    };
    "vicinae/nix-managed.json" = when formaConfig.programs.vicinae.enable {
      text = builtins.toJSON {
        providers.applications.entrypoints = {
          "com.mitchellh.ghostty".preferences.defaultAction = "launch";
          vesktop.preferences.defaultAction = "launch";
        };
      };
    };
    "systemd/user/${openrazerUnit}.d/delay.conf" = when formaConfig.hardware.openrazer.active {
      text = ''
        [Service]
        ExecStartPre=${bin "sleep"} 20
      '';
    };
  };
}
