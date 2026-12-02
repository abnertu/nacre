# NetworkManager: its service, main configuration and packages, and the
# hotspot's forwarding and packages.
{ config, lib, ... }:
let
  enable = config.networking.networkmanager.enable;
  hotspot = enable && config.networking.hotspot.enable;
  baseline = lib.mkOverride 1100;
  arch = config.deployment.platform == "arch";
  installed =
    name:
    config.resolvedPackages ? ${name}
    && config.resolvedPackages.${name}.install
    && config.resolvedPackages.${name}.source == "native";
  # A change of either configuration file restarts NetworkManager.
  restartTriggers = lib.filter (text: text != null) [
    config.environment.etc."NetworkManager/conf.d/main.conf".trigger
    (config.environment.etc."NetworkManager/conf.d/99-tailscale.conf".trigger or null)
  ];
in
{
  options.networking.networkmanager.enable = lib.mkEnableOption "NetworkManager" // {
    default = true;
  };
  config = {
    environment.etc."NetworkManager/conf.d/main.conf" = lib.mkIf enable {
      source = baseline ./NetworkManager-main.conf;
      adopt = baseline true;
    };
    # The hotspot shares its uplink.
    boot.kernel.sysctl."net.ipv4.ip_forward" = lib.mkIf hotspot (lib.mkDefault 1);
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
