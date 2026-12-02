# Tailscale: the daemon and package, subnet forwarding and the NetworkManager
# drop-in that leaves its interface alone.
{ config, lib, ... }:
let
  enable = config.services.tailscale.enable;
  baseline = lib.mkOverride 1100;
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
    systemd.services.tailscaled = lib.mkIf (enable && config.deployment.platform == "arch") {
      package = "tailscale";
    };
    nixos.modules = lib.optional enable { services.tailscale.enable = true; };
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory.tailscale = {
      inherit enable;
      required = [ "tailscale" ];
    };
  };
}
