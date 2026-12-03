# Tailscale: the daemon and package, subnet forwarding, its firewall mode and
# trusted interface, and the NetworkManager drop-in that leaves its interface alone.
{ config, lib, ... }:
let
  enable = config.services.tailscale.enable;
  baseline = lib.mkOverride 1100;
  arch = config.deployment.platform == "arch";
in
{
  options.services.tailscale.enable = lib.mkEnableOption "Tailscale" // {
    default = true;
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
    # tailscaled writes nftables rules.
    environment.etc."default/tailscaled" = lib.mkIf (enable && arch) {
      source = baseline ./tailscaled.env;
      adopt = baseline true;
    };
    nixos.modules = lib.optional enable {
      services.tailscale.enable = true;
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
