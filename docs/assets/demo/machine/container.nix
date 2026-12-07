# The demo machine: the minimal role without the features that a rootless
# container without its own kernel cannot serve. The plan then fits one screen.
{ lib, ... }:
{
  hardware.bluetooth.enable = false;
  hardware.initramfs.enable = false;
  # No virtual console, power key, lid or power profile exists.
  console.enable = false;
  services.logind.enable = false;
  services.powerProfilesDaemon.enable = false;
  # systemd skips both units under ConditionVirtualization=!container.
  services.timesyncd.enable = false;
  services.fstrim.enable = false;
  # Podman owns the network of the container.
  networking.networkmanager.enable = false;
  networking.hotspot.enable = false;
  services.tailscale.enable = false;
  # A rootless container cannot load modules, so no netfilter ruleset loads.
  networking.firewall.enable = false;
  boot.kernelModules = lib.mkForce [ ];
  boot.kernel.sysctl = {
    "net.core.default_qdisc" = lib.mkForce null;
    "net.bridge.bridge-nf-call-iptables" = lib.mkForce null;
    "net.ipv4.tcp_congestion_control" = lib.mkForce null;
  };
  # No KVM device and no GPU exist.
  virtualization.enable = false;
  programs.ai.enable = false;
}
