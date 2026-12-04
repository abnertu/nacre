# Options of the firewall: Nacre's own nftables table on both platforms.
{ lib }:
let
  inherit (lib) mkOption types;
  inherit (types) enum;
  port = types.ints.between 1 65535;
  octet = "(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])";
  ipv4 = "${octet}\\.${octet}\\.${octet}\\.${octet}";
  ipv6 = "[0-9a-fA-F:]*:[0-9a-fA-F:.]*";
  # An address with an optional prefix; its family selects the IPv4 or IPv6 match.
  network = types.strMatching "(${ipv4}(/([0-9]|[12][0-9]|3[0-2]))?|${ipv6}(/([0-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))?)";
  # An interface name, or a prefix that ends in `*`.
  interfacePattern = types.strMatching "[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}|[a-zA-Z0-9][a-zA-Z0-9_.-]{0,13}\\*";
  # The port fields of a rule; `scope` names the rule kind in descriptions.
  ports = scope: {
    protocol = mkOption {
      type = enum [
        "tcp"
        "udp"
      ];
      description = "Transport protocol that the ${scope} allows.";
    };
    fromPort = mkOption {
      type = port;
      description = "Port that the ${scope} allows, or the first port of its range.";
    };
    toPort = mkOption {
      type = types.nullOr port;
      default = null;
      description = "Last port of the ${scope}'s range. Null allows `fromPort` alone.";
    };
  };
  portRules = types.listOf (types.submodule { options = ports "rule"; });
in
{
  enable = lib.mkEnableOption "the nftables firewall" // {
    default = true;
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
      "refused"
    ];
    default = "refused";
    description = ''
      `refused` logs refused new connections to the kernel log, at most 5 each minute.
      The prefixes are `[nacre in] ` and `[nacre fwd] `.
    '';
  };
  rules = mkOption {
    type = portRules;
    default = [ ];
    example = [
      {
        protocol = "tcp";
        fromPort = 8080;
      }
    ];
    description = "Incoming ports to allow on every interface, over IPv4 and IPv6. A duplicate rule loads once.";
  };
  # Merge service rules after option priorities select the machine rules.
  serviceRules = mkOption {
    type = portRules;
    default = [ ];
    internal = true;
    description = "Incoming ports declared by service modules, in addition to machine rules.";
  };
  trustedInterfaces = mkOption {
    type = types.listOf interfacePattern;
    default = [ ];
    example = [ "tailscale0" ];
    description = ''
      Interfaces whose input, and forwarding from and to them, the firewall accepts.
      A name that ends in `*` matches each interface with that prefix.
    '';
  };
  interfaceRules = mkOption {
    type = types.listOf (
      types.submodule {
        options = ports "interface rule" // {
          interface = mkOption {
            type = interfacePattern;
            description = "Interface that the traffic comes in on. A name that ends in `*` matches a prefix.";
          };
          from = mkOption {
            type = types.nullOr network;
            default = null;
            description = "Source subnet of the interface rule. Null allows each source.";
          };
          to = mkOption {
            type = types.nullOr network;
            default = null;
            description = "Destination address. Null allows each destination.";
          };
        };
      }
    );
    default = [ ];
    example = [
      {
        interface = "wlan0";
        protocol = "udp";
        fromPort = 67;
      }
    ];
    description = "Incoming ports to allow on one interface.";
  };
  forwardRules = mkOption {
    type = types.listOf (
      types.submodule {
        options = {
          input = mkOption {
            type = types.nullOr interfacePattern;
            default = null;
            description = "Interface that the forwarded traffic comes in on. Null allows each one.";
          };
          output = mkOption {
            type = types.nullOr interfacePattern;
            default = null;
            description = "Interface that the forwarded traffic goes out on. Null allows each one.";
          };
          from = mkOption {
            type = types.nullOr network;
            default = null;
            description = "Source subnet of the forwarded traffic. Null allows each source.";
          };
        };
      }
    );
    default = [ ];
    example = [
      {
        input = "wlan0";
        output = "eth0";
        from = "10.42.0.0/24";
      }
    ];
    description = ''
      Forwarded traffic to allow. A rule names an input or an output interface, or both.
      A name that ends in `*` matches a prefix.
    '';
  };
}
