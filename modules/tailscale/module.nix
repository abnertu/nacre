# Tailscale: the daemon and package, subnet forwarding, its firewall mode and
# trusted interface, and the NetworkManager drop-in that leaves its interface alone.
{ config, lib, ... }:
let
  cfg = config.services.tailscale;
  inherit (cfg) enable;
  baseline = (import ../../lib/baseline.nix lib).value;
  arch = config.deployment.platform == "arch";
in
{
  options.services.tailscale = {
    enable = lib.mkEnableOption "Tailscale" // {
      default = true;
    };
    port = lib.mkOption {
      type = lib.types.ints.between 1 65535;
      default = 41641;
      description = "UDP port that tailscaled listens on for direct connections.";
    };
    openFirewall = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Whether the Nacre firewall allows the Tailscale listener port on every interface.";
    };
  };
  config = {
    environment.etc."NetworkManager/conf.d/99-tailscale.conf" =
      lib.mkIf (config.networking.networkmanager.enable && enable)
        {
          source = baseline ./NetworkManager-tailscale.conf;
          adopt = baseline true;
        };
    # Tailscale routes subnets.
    boot.kernel.sysctl."net.ipv4.ip_forward" = lib.mkIf enable (lib.mkDefault 1);
    # A change of its environment restarts tailscaled, as on NixOS.
    systemd.services.tailscaled = lib.mkIf (enable && arch) {
      package = "tailscale";
      restartTriggers = [ config.environment.etc."default/tailscaled".trigger ];
    };
    # Tailscale accepts its interface in both directions under any firewall.
    networking.firewall.trustedInterfaces = lib.mkIf enable [ "tailscale0" ];
    networking.firewall.serviceRules = lib.mkIf (enable && cfg.openFirewall) [
      {
        protocol = "udp";
        fromPort = cfg.port;
      }
    ];
    # tailscaled writes nftables rules.
    environment.etc."default/tailscaled" = lib.mkIf (enable && arch) {
      text = baseline (
        lib.replaceStrings [ "@port@" ] [ (toString cfg.port) ] (builtins.readFile ./tailscaled.env.in)
      );
      adopt = baseline true;
    };
    nixos.modules = lib.optional enable {
      services.tailscale = {
        enable = true;
        port = baseline cfg.port;
      };
      systemd.services.tailscaled.environment.TS_DEBUG_FIREWALL_MODE = "nftables";
    };
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.tailscale = {
      inherit enable;
      required = [ "tailscale" ];
    };
  };
}
