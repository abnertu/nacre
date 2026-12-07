{
  networking.hostname.name = "iso-restore";
  deployment.username = "fixture";
  hardware.initramfs.images = [ "/boot/initramfs-linux.img" ];
  boot.grub.kernelParams = [ "nacre_fixture=restored" ];
  networking.hotspot.enable = false;
  # The Build Patched Noctalia workflow builds the patched package.
  desktop.noctalia.patch = false;
  arch.mirrors = [ "https://geo.mirror.pkgbuild.com/$repo/os/$arch" ];
  programs.sunshine.enable = false;
  environment.etc."nacre-iso-fixture".text = "restored native policy\n";
  packages = {
    linux-lts = { };
    nano = { };
  };
  arch.extensions.iso-fixture = {
    label = "iso-fixture";
    adapter = ./iso-prerequisite.py;
    manifest.required = "/var/lib/nix-config/iso-fixture-ready";
  };

  users.users.fixture = {
    description = "Synthetic workstation";
    homeDirectory = "/home/fixture";
    stateVersion = "26.05";
    admin = true;
    home.xdg.configFile."nacre-iso-fixture".text = "restored home policy\n";
  };
}
