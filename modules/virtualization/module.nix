# Virtualization: KVM, virt-manager and Podman packages and groups.
{ config, lib, ... }:
let
  cfg = config.virtualization;
  packages = import ./packages.nix;
  kvm = cfg.enable && cfg.kvm.enable;
  gui = kvm && cfg.kvm.gui.enable;
  bridgeSysctl = "net.bridge.bridge-nf-call-iptables";
in
{
  options.virtualization = import ./options.nix { inherit lib; };
  # Package inventory of logical names. modules/packages/catalog.nix maps them
  # and tells you how to change them. `required` lists the packages that a Nacre
  # unit, session, alias or configuration file starts or loads.
  config.packageInventory = {
    kvm = {
      enable = kvm;
      required = packages.kvm;
    };
    virt-manager = {
      enable = gui;
      required = packages.gui;
    };
    podman = {
      enable = cfg.enable && cfg.podman.enable;
      required = packages.podman;
    };
  };
  config.deployment.groups = lib.optional kvm "kvm";
  config.systemd.units."libvirtd.socket" = lib.mkIf (gui && config.deployment.platform == "arch") {
    package = "libvirt";
  };
  config.nixos.modules =
    lib.optional gui {
      virtualisation.libvirtd.enable = true;
      # The libvirt driver of Cloud Hypervisor. Nacre declares only QEMU, and
      # nixpkgs refuses to evaluate this package while it is marked insecure.
      systemd.services.virtchd.enable = false;
      programs.virt-manager.enable = true;
    }
    ++ lib.optional (cfg.enable && cfg.podman.enable) { virtualisation.podman.enable = true; };
  # DHCP and DNS from the Podman and libvirt bridges, and forwarding from and to them.
  config.networking.firewall = lib.mkIf cfg.enable (
    let
      bridges = [
        "podman*"
        "virbr*"
      ];
      service = protocol: port: interface: {
        inherit interface protocol;
        fromPort = port;
      };
    in
    {
      interfaceRules = lib.concatMap (interface: [
        (service "udp" 67 interface)
        (service "udp" 547 interface)
        (service "udp" 53 interface)
        (service "tcp" 53 interface)
      ]) bridges;
      forwardRules = lib.concatMap (interface: [
        { input = interface; }
        { output = interface; }
      ]) bridges;
    }
  );
  # Container and guest networking: bridges, veth pairs and forwarding.
  config.boot = lib.mkIf cfg.enable {
    kernelModules = lib.mkDefault [
      "bridge"
      "br_netfilter"
      "veth"
    ];
    kernel.sysctl = lib.mapAttrs (_: lib.mkDefault) {
      "net.ipv4.ip_forward" = 1;
      "net.ipv6.conf.all.forwarding" = 1;
      ${bridgeSysctl} = 1;
    };
    kernel.sysctlModules.${bridgeSysctl} = "br_netfilter";
  };
}
