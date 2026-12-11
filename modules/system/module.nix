# The managed native settings: their options, cross-field rules and packages,
# and the derived settings that platforms realize.
{ config, lib, ... }:
let
  # A section's fields while it is managed, otherwise null.
  setting = value: if value.enable then builtins.removeAttrs value [ "enable" ] else null;
  settings = config.system.settings;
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
    };
    nix.deployedSettings = config.nix.settings // {
      trusted-users = [
        "root"
        "@wheel"
        config.deployment.username
      ];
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
