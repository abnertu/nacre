# The managed native settings: their options, cross-field rules and packages,
# and the derived settings that platforms realize.
{ config, lib, ... }:
let
  # A section's fields while it is managed, otherwise null.
  setting = value: if value.enable then builtins.removeAttrs value [ "enable" ] else null;
  settings = config.system.settings;
  gc = config.nix.gc;
  inherit (settings)
    hotspot
    locale
    power
    ;
  hotspotAddressValid =
    let
      parts = lib.splitString "/" hotspot.address;
      prefix = builtins.fromJSON (builtins.elemAt parts 1);
      address = lib.foldl' (acc: value: acc * 256 + builtins.fromJSON value) 0 (
        lib.splitString "." (builtins.head parts)
      );
      size = lib.foldl' (acc: _: acc * 2) 1 (lib.range 1 (32 - prefix));
      offset = lib.mod address size;
    in
    offset != 0 && offset != size - 1;
in
{
  options = import ./options.nix { inherit lib; } // {
    system.settings = lib.mkOption {
      type = lib.types.attrs;
      readOnly = true;
      internal = true;
      description = "The managed native settings. An unmanaged setting is null.";
    };
    # Here, not in options.nix: the `//` above is shallow, so a `nix` attribute
    # there would lose this one.
    nix.gc = {
      enable = lib.mkEnableOption "a timer that removes old generations and unused store paths";
      dates = lib.mkOption {
        type = lib.types.enum [
          "daily"
          "weekly"
          "monthly"
        ];
        default = "weekly";
        description = "How often the collection runs. A machine that is off at that time collects at the next boot.";
      };
      keepDays = lib.mkOption {
        type = lib.types.nullOr (lib.types.ints.between 1 3650);
        default = 30;
        description = ''
          Age in days after which a system or home generation goes away. The current generation
          stays. Of the older generations, the newest stays too, because it was active at that
          age. After `keepDays` days without a switch, only the current generation stays.
          Null keeps every generation and removes only unused store paths.
        '';
      };
      arguments = lib.mkOption {
        type = lib.types.str;
        readOnly = true;
        internal = true;
        description = "The arguments of `nix-collect-garbage` that the system and home timers pass.";
      };
    };
    nix.deployedSettings = lib.mkOption {
      type = lib.types.attrs;
      readOnly = true;
      internal = true;
      description = "`nix.settings` with `trusted-users` set to root, `@wheel` and the deployment user.";
    };
  };

  config = {
    # Baselines key by key, so a machine that sets one key keeps the others.
    nix.settings = lib.mapAttrs (_: lib.mkDefault) {
      experimental-features = [
        "nix-command"
        "flakes"
      ];
      max-jobs = "auto";
      cores = 0;
      max-substitution-jobs = 64;
      http-connections = 50;
      # Arch's Nix 2.36 with curl 8.24.0 stalls substitution over HTTP/2: the
      # ISO test hung on the 2026-12-10 snapshot and passed with this off.
      http2 = false;
    };
    nix.gc.arguments = lib.optionalString (
      gc.keepDays != null
    ) "--delete-older-than ${toString gc.keepDays}d";
    nix.deployedSettings = config.nix.settings // {
      trusted-users = [
        "root"
        "@wheel"
        config.deployment.username
      ];
    };
    # Arch authors the units; NixOS has its own nix.gc. The home part,
    # ./home.nix, prunes the profiles of the account.
    systemd.services.nix-gc = lib.mkIf (gc.enable && config.deployment.platform == "arch") {
      description = "Remove old Nix generations and unused store paths";
      # A changed unit never interrupts a running collection.
      restartIfChanged = false;
      serviceConfig = {
        Type = "oneshot";
        ExecStart = lib.concatStringsSep " " (
          [ "/usr/bin/nix-collect-garbage" ] ++ lib.optional (gc.arguments != "") gc.arguments
        );
      };
    };
    systemd.timers.nix-gc = lib.mkIf (gc.enable && config.deployment.platform == "arch") {
      description = "Remove old Nix generations and unused store paths";
      timerConfig = {
        OnCalendar = gc.dates;
        Persistent = true;
      };
      wantedBy = [ "timers.target" ];
    };
    nixos.modules = lib.optional gc.enable {
      nix.gc = {
        automatic = true;
        inherit (gc) dates;
        options = gc.arguments;
      };
    };
    # Throughput defaults; features add the keys they need. Override individual keys.
    boot.kernel.sysctl = lib.mapAttrs (_: lib.mkDefault) {
      "net.core.default_qdisc" = "fq";
      "net.ipv4.tcp_congestion_control" = "bbr";
    };
    system.settings = {
      hostname.enable = config.networking.hostname.enable;
      # The system adapter refuses nftables.service while the firewall runs.
      firewall = config.networking.firewall.enable;
      hotspot =
        if config.networking.networkmanager.enable then setting config.networking.hotspot else null;
      locale = setting config.i18n;
      timeZone = if config.time.enable then config.time.timeZone else null;
      console = setting config.console;
      timeSync = setting config.services.timesyncd;
      journal = setting config.services.journald;
      power = setting config.services.logind;
      trim = if config.services.fstrim.enable then { enable = true; } else null;
    };

    # Each rule applies only while its setting is managed.
    assertions =
      lib.optionals (hotspot != null) [
        {
          assertion = hotspotAddressValid;
          message = "hotspot requires a usable host address";
        }
        {
          assertion = hotspot.interface != hotspot.uplink;
          message = "hotspot and uplink must differ";
        }
        {
          assertion = if hotspot.band == "bg" then hotspot.channel <= 14 else hotspot.channel > 14;
          message = "hotspot channel does not match band";
        }
      ]
      ++ lib.optionals (locale != null) [
        {
          assertion = builtins.elem locale.lang locale.generated;
          message = "LANG must be generated";
        }
        {
          assertion = lib.unique locale.generated == locale.generated;
          message = "duplicate generated locales";
        }
      ]
      ++ lib.optionals (power != null) [
        {
          assertion = power.powerKey != null || power.lidSwitch != null;
          message = "power must select an event";
        }
      ];

    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory = {
      base = {
        enable = true;
        required = [
          "base-devel"
          "ca-certificates"
          "ca-certificates-utils"
          "coreutils"
          "curl"
          "iproute2"
          "p11-kit"
          "procps-ng"
          "shadow"
          "systemd"
          "util-linux"
          "zsh"
        ];
        defaults = [
          "hostapd"
          "i2c-tools"
          "inxi"
          "libnewt"
          "libva-utils"
          "linux-headers"
          "mtr"
          "pacman-contrib"
          "realtime-privileges"
          "rt-tests"
          "rtirq"
          "schedtool"
          "tuna"
          "vulkan-tools"
          "yt-dlp"
        ];
      };
      locale = {
        enable = config.i18n.enable;
        required = [ "glibc" ];
      };
      time-zone = {
        enable = config.time.enable;
        required = [ "tzdata" ];
      };
      console = {
        enable = config.console.enable;
        required = [ "kbd" ];
      };
    };
  };
}
