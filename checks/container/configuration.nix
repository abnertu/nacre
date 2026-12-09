# Container smoke-test overrides: withdraw what a rootless container lacks.
{ config, lib, ... }:
{
  networking.hotspot.enable = false;
  # The lifecycle test exercises the patched-package mechanism with a patched
  # tree (package.nix); Build Patched Noctalia builds the real package.
  desktop.noctalia.patch = false;
  # The CJK font builds from a large upstream download on each run, which
  # took over 30 minutes; the synthetic AUR base of package.nix stands in.
  packages.noto-fonts-tc-vf.enable = false;
  # The image is newer than any locked date; follow the mirrors instead.
  arch.snapshot = lib.mkForce null;
  hardware.bluetooth.enable = false;
  hardware.initramfs.enable = false;
  # systemd skips both units under ConditionVirtualization=!container.
  services.timesyncd.enable = false;
  services.fstrim.enable = false;
  # A rootless container cannot load modules; the host may lack them.
  boot.kernelModules = lib.mkForce [ ];
  boot.kernel.sysctl = {
    # Not namespaced: a container network namespace has no such key.
    "net.core.default_qdisc" = lib.mkForce null;
    # Exist only while the host has br_netfilter and tcp_bbr loaded.
    "net.bridge.bridge-nf-call-iptables" = lib.mkForce null;
    "net.ipv4.tcp_congestion_control" = lib.mkForce null;
  };
  # A file under /etc that the withdrawal generation removes again.
  environment.etc."nacre-container-test.conf".text = "declared by the container test\n";
  # A binary file, a link, and a link over an operator link that the
  # script creates for the login user and group wheel; withdrawal restores it.
  environment.etc."nacre-container-blob.bin".source = ./blob.bin;
  environment.etc."nacre-container-link".target = "/usr/share/zoneinfo/UTC";
  # A system account from systemd-sysusers, and a file of its group.
  users.groups.nacre-svc = { };
  users.systemUsers.nacre-svc.group = "nacre-svc";
  environment.etc."nacre-container-svc.conf" = {
    text = "owned by a system group\n";
    group = "nacre-svc";
    mode = "0640";
  };
  environment.etc."nacre-container-adopted" = {
    target = "/usr/share/zoneinfo/Asia/Taipei";
    adopt = true;
  };
  # An authored service: real systemd must load, enable and start it.
  systemd.services.nacre-demo = {
    description = "Nacre container demo";
    serviceConfig.ExecStart = "/usr/bin/sleep infinity";
    wantedBy = [ "multi-user.target" ];
  };
  # Local worktrees do not exist inside the container.
  users.users.${config.deployment.username}.development = lib.mkForce {
    neovimPath = null;
    hyprlandPath = null;
  };
}
