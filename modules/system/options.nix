# Options of the native settings that the system adapter owns. Each section
# has an enable switch: a disabled section leaves the host setting as it is.
{ lib }:
let
  inherit (lib) mkOption types;
  inherit (types) enum;

  bounded = low: high: types.ints.between low high;
  token = types.strMatching "[a-zA-Z0-9_+-]+";
  port = bounded 1 65535;
  octet = "(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])";
  interfaceName = types.strMatching "[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}";
  localeName = enum [
    "en_US.UTF-8"
    "zh_TW.UTF-8"
  ];
  mebibytes = bounded 1 1048576;
  # A managed setting: its enable switch and fields.
  section =
    description: enable: fields:
    {
      enable = lib.mkEnableOption "management of the ${description}" // {
        default = enable;
      };
    }
    // fields;
in
{
  networking = {
    # Needs a prepared NetworkManager AP, so hosts opt in.
    hotspot = section "NetworkManager access point" false {
      connection = mkOption {
        type = types.strMatching "[a-zA-Z0-9][a-zA-Z0-9 _.-]*";
        description = "Name of the prepared NetworkManager connection.";
      };
      ssid = mkOption {
        type = types.strMatching "[a-zA-Z0-9][a-zA-Z0-9 _.-]{0,31}";
        description = "Network name that the access point broadcasts.";
      };
      interface = mkOption {
        type = interfaceName;
        example = "wlan0";
        description = "Wireless interface that runs the access point.";
      };
      uplink = mkOption {
        type = interfaceName;
        example = "eth0";
        description = "Interface whose connection the access point shares.";
      };
      band = mkOption {
        type = enum [
          "a"
          "bg"
        ];
        default = "a";
        description = "Wi-Fi band: a for 5 GHz, bg for 2.4 GHz.";
      };
      channel = mkOption {
        type = bounded 1 196;
        description = "Wi-Fi channel within the chosen band.";
      };
      address = mkOption {
        type = types.strMatching "${octet}\\.${octet}\\.${octet}\\.${octet}/([1-9]|[12][0-9]|30)";
        example = "10.42.0.1/24";
        description = "IPv4 address and prefix of the access point on its interface.";
      };
      autoconnect = mkOption {
        type = types.bool;
        default = true;
        description = "Whether NetworkManager starts the access point at boot.";
      };
      ipv6 = mkOption {
        type = enum [
          "shared"
          "disabled"
        ];
        default = "shared";
        description = "IPv6 method of the access point: shared with clients, or off.";
      };
    };
    firewall = section "UFW firewall" true {
      provider = mkOption {
        type = enum [ "ufw" ];
        default = "ufw";
        description = "Firewall manager. The only supported one is UFW.";
      };
      incoming = mkOption {
        type = enum [ "deny" ];
        default = "deny";
        description = "Fixed default policy for incoming traffic.";
      };
      outgoing = mkOption {
        type = enum [ "allow" ];
        default = "allow";
        description = "Fixed default policy for outgoing traffic.";
      };
      routed = mkOption {
        type = enum [ "deny" ];
        default = "deny";
        description = "Fixed default policy for forwarded traffic.";
      };
      logging = mkOption {
        type = enum [
          "off"
          "low"
          "medium"
          "high"
          "full"
        ];
        default = "low";
        description = "UFW logging level.";
      };
      rules = mkOption {
        type = types.listOf (
          types.submodule {
            options = {
              protocol = mkOption {
                type = enum [
                  "tcp"
                  "udp"
                ];
                description = "Transport protocol that the rule allows.";
              };
              fromPort = mkOption {
                type = port;
                description = "Allowed port, or the first port of an allowed range.";
              };
              toPort = mkOption {
                type = types.nullOr port;
                default = null;
                description = "Last port of an allowed range. Null allows `fromPort` alone.";
              };
            };
          }
        );
        default = [ ];
        example = [
          {
            protocol = "tcp";
            fromPort = 22;
          }
        ];
        description = "Incoming ports to allow on every interface. Nacre manages only these rules.";
      };
    };
  };

  i18n = section "locales and the system language" true {
    generated = mkOption {
      type = types.nonEmptyListOf localeName;
      default = [ "en_US.UTF-8" ];
      description = "Locales enabled in the managed block of /etc/locale.gen.";
    };
    lang = mkOption {
      type = localeName;
      default = "en_US.UTF-8";
      description = "LANG in /etc/locale.conf.";
    };
  };

  time = {
    enable = lib.mkEnableOption "time zone management" // {
      default = true;
    };
    timeZone = mkOption {
      type = types.strMatching "[A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*";
      default = "UTC";
      description = "Time zone, as a zoneinfo name such as `Europe/Berlin`.";
    };
  };

  console = section "virtual console keymap and font" true {
    keymap = mkOption {
      type = token;
      example = "us";
      default = "us";
      description = "KEYMAP in /etc/vconsole.conf. It must exist under the kbd keymaps.";
    };
    font = mkOption {
      type = types.nullOr token;
      default = null;
      example = "ter-v16n";
      description = "FONT in /etc/vconsole.conf. Null keeps the kernel font.";
    };
  };

  services = {
    timesyncd = section "systemd-timesyncd time synchronization" true {
      provider = mkOption {
        type = enum [ "systemd-timesyncd" ];
        default = "systemd-timesyncd";
        description = "Time synchronization service. The only supported one is systemd-timesyncd.";
      };
      servers = mkOption {
        type = types.listOf (types.strMatching "[A-Za-z0-9][A-Za-z0-9.:-]*");
        default = [ ];
        example = [ "time.cloudflare.com" ];
        description = "NTP servers. An empty list keeps the distribution defaults.";
      };
    };
    journald = section "systemd-journald storage and retention" true {
      storage = mkOption {
        type = enum [
          "auto"
          "persistent"
          "volatile"
        ];
        default = "auto";
        description = "Where the journal keeps logs: on disk, in memory, or on disk when /var/log/journal exists.";
      };
      systemMaxUseMiB = mkOption {
        type = types.nullOr mebibytes;
        default = null;
        description = "Largest disk space, in MiB, that persistent logs may use. Null keeps the journald default.";
      };
      systemKeepFreeMiB = mkOption {
        type = types.nullOr mebibytes;
        default = null;
        description = "Disk space, in MiB, that journald leaves free. Null keeps the journald default.";
      };
      runtimeMaxUseMiB = mkOption {
        type = types.nullOr mebibytes;
        default = null;
        description = "Largest memory, in MiB, that volatile logs may use. Null keeps the journald default.";
      };
      maxRetentionDays = mkOption {
        type = types.nullOr (bounded 1 3650);
        default = null;
        description = "Days after which journald removes old entries. Null keeps them until space runs out.";
      };
    };
    logind = section "systemd-logind power key and lid actions" true {
      powerKey = mkOption {
        type = types.nullOr (enum [
          "ignore"
          "poweroff"
          "suspend"
        ]);
        default = "poweroff";
        description = "Action of the power key. Null keeps the logind default.";
      };
      lidSwitch = mkOption {
        type = types.nullOr (enum [
          "ignore"
          "suspend"
        ]);
        default = "suspend";
        description = "Action of closing the lid. Null keeps the logind default.";
      };
    };
    fstrim.enable = lib.mkEnableOption "the native no-catch-up TRIM timer" // {
      default = true;
    };
  };
}
