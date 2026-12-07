# NetworkManager: its service, main configuration and packages, and the
# hotspot's forwarding and packages.
{ config, lib, ... }:
let
  enable = config.networking.networkmanager.enable;
  hotspot = enable && config.networking.hotspot.enable;
  baseline = (import ../../lib/baseline.nix lib).value;
  ap = config.networking.hotspot;
  # The host address and the subnet of the access point, such as 10.42.0.0/24.
  apHost = builtins.head (lib.splitString "/" ap.address);
  apSubnet =
    let
      prefix = lib.toInt (lib.last (lib.splitString "/" ap.address));
      octets = map lib.toInt (lib.splitString "." apHost);
      value = lib.foldl' (acc: octet: acc * 256 + octet) 0 octets;
      size = lib.foldl' (acc: _: acc * 2) 1 (lib.range 1 (32 - prefix));
      network = value - lib.mod value size;
      octet =
        index:
        toString (lib.mod (network / (lib.foldl' (acc: _: acc * 256) 1 (lib.range 1 (3 - index)))) 256);
    in
    "${lib.concatMapStringsSep "." octet (lib.range 0 3)}/${toString prefix}";
  arch = config.deployment.platform == "arch";
  installed =
    name:
    config.resolvedPackages ? ${name}
    && config.resolvedPackages.${name}.install
    && config.resolvedPackages.${name}.source == "native";
  # A change of the main file or of an enabled drop-in restarts NetworkManager.
  # Enabling or disabling a drop-in changes the list, so it restarts too.
  main = "NetworkManager/conf.d/main.conf";
  dropIns = lib.filter (
    name:
    lib.hasPrefix "NetworkManager/conf.d/" name && name != main && config.environment.etc.${name}.enable
  ) (builtins.attrNames config.environment.etc);
  restartTriggers = map (name: config.environment.etc.${name}.trigger) ([ main ] ++ dropIns);
in
{
  options.networking.networkmanager.enable = lib.mkEnableOption "NetworkManager" // {
    default = true;
  };
  config = {
    environment.etc.${main} = lib.mkIf enable {
      source = baseline ./NetworkManager-main.conf;
      adopt = baseline true;
    };
    # The hotspot shares its uplink.
    boot.kernel.sysctl."net.ipv4.ip_forward" = lib.mkIf hotspot (lib.mkDefault 1);
    # DHCP and DNS for the access point's clients, and forwarding to the uplink.
    # NetworkManager takes the shared IPv6 prefix from the uplink at run time.
    networking.firewall = lib.mkIf hotspot {
      interfaceRules = [
        {
          inherit (ap) interface;
          protocol = "udp";
          fromPort = 67;
        }
      ]
      ++
        map
          (protocol: {
            inherit (ap) interface;
            inherit protocol;
            fromPort = 53;
            from = apSubnet;
            to = apHost;
          })
          [
            "udp"
            "tcp"
          ];
      forwardRules = [
        {
          input = ap.interface;
          output = ap.uplink;
          from = apSubnet;
        }
      ]
      ++ lib.optional (ap.ipv6 == "shared") {
        input = ap.interface;
        output = ap.uplink;
      };
    };
    systemd.services.NetworkManager = lib.mkIf (enable && arch) {
      package = "networkmanager";
      inherit restartTriggers;
    };
    # The configuration files above apply on NixOS too; dnsmasq needs its D-Bus wiring.
    nixos.modules = lib.optional enable (
      { pkgs, ... }:
      {
        networking.networkmanager = {
          enable = true;
          dns = "dnsmasq";
          # NixOS loads only listed VPN plugins; Arch loads each installed one.
          plugins = map (name: pkgs.${name}) (
            lib.filter installed [
              "networkmanager-openconnect"
              "networkmanager-openvpn"
            ]
          );
        };
        systemd.services.NetworkManager = { inherit restartTriggers; };
      }
    );
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory = {
      networkmanager = {
        inherit enable;
        # main.conf selects dnsmasq for DNS.
        required = [
          "networkmanager"
          "dnsmasq"
        ];
        defaults = [
          "network-manager-applet"
          "networkmanager-openconnect"
          "networkmanager-openvpn"
          "nm-connection-editor"
        ];
      };
      hotspot = {
        enable = hotspot;
        required = [ "iw" ];
      };
    };
  };
}
