# The logical packages of each virtualization component. Each package is
# required. modules/packages/catalog.nix maps them.
{
  kvm = [
    "qemu-desktop"
    "edk2-ovmf"
  ];
  gui = [
    "dnsmasq"
    "nftables"
    "virt-manager"
    "libvirt"
  ];
  podman = [
    "podman"
    "netavark"
    "aardvark-dns"
    "passt"
    "fuse-overlayfs"
    "shadow"
  ];
}
