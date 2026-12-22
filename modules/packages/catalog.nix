# The package catalog: how each logical package name maps to each platform.
# A name without an entry maps to itself in pacman and in nixpkgs.
# - `arch`: a pacman name, `{ aur = <name> | true; }` or `{ lizardbyte = <name>; }`.
#   `aur = true` selects the AUR package of the logical name.
# - `nix`: an attribute path in nixpkgs, or `false` for a package without its
#   own nixpkgs package: an Arch-only package, or a part that a NixOS module
#   bundles. NixOS skips such a package unless a feature lists it in
#   `nixos.modulePackages`.
# - `home`: Home Manager installs the package into every home on both
#   platforms. Mark a package only when the platform cannot install it: Arch
#   has no package, or the package needs patches that only a Nix overlay
#   applies reasonably. Give the reason at the entry. Only an inventory
#   installs such a package.
#
# The platform installs every other package: pacman, LizardByte or the AUR on
# Arch, the system on NixOS.
#
# To change the packages of one machine, declare `packages.<name>` in its
# configuration.nix. templates/machine/configuration.nix shows each change.
#
# To change the packages of Nacre:
# - Add a package: list its name in the inventory of its feature, or in the
#   packages.nix of its profile.
#   Use `required` when a Nacre unit, session, alias or configuration file starts or loads it.
#   Use `defaults` for all other packages.
# - Add an entry to this catalog in these cases:
#   - The Arch name or the nixpkgs path differs from the logical name.
#   - The package comes from the AUR or LizardByte.
#   - Home Manager installs the package.
# - Withdraw a package: delete its name from its inventory.
#   Delete its catalog entry when no inventory lists the name.
# - Hold a package: only a machine holds a package.
#   `packages.<name>.hold = true` also installs the package.
#   Add `manage = false` to hold a package without installing it.
let
  aur =
    names:
    builtins.listToAttrs (
      map (name: {
        inherit name;
        value.arch.aur = true;
      }) names
    );
in
# AUR packages under their own names.
aur [
  "claude-code"
  "powerpanel"
]
// {
  bibata-cursor-theme = {
    arch.aur = "bibata-cursor-theme-bin";
    nix = "bibata-cursors";
  };
  claude-desktop.arch.aur = true;
  codex.arch.aur = "openai-codex-bin";
  gh.arch = "github-cli";
  git-credential-manager.arch.aur = "git-credential-manager-bin";
  mpvpaper.arch.aur = true;
  # Arch has no package. modules/herdr/overlay.nix supplies the Nix package.
  herdr.home = true;
  # Arch has no package.
  nix-output-monitor.home = true;
  # The Nix overlay patches WinBoat and its FreeRDP client.
  winboat.home = true;
  # npm depends on nodejs and adds npm and npx.
  nodejs.arch = "npm";
  # The nixpkgs Noto CJK fonts hold the TC variant.
  noto-fonts-tc-vf = {
    arch.aur = true;
    nix = "noto-fonts-cjk-sans";
  };
  p7zip.arch = "7zip";
  polychromatic.arch.aur = true;
  sunshine.arch.lizardbyte = "sunshine";
  tree-sitter.arch = "tree-sitter-cli";
  ttf-victor-mono = {
    arch.aur = true;
    nix = "victor-mono";
  };
  vesktop.arch.aur = "vesktop-bin";
  vicinae.arch.aur = "vicinae-bin";
  wine.nix = "wineWow64Packages.stable";
  # nixpkgs has no Zen Browser.
  zen-browser = {
    arch.aur = "zen-browser-bin";
    nix = false;
  };
  # Desktop packages whose nixpkgs path differs from the logical name.
  adobe-source-code-pro-fonts.nix = "source-code-pro";
  adw-gtk-theme.nix = "adw-gtk3";
  adwaita-cursors.nix = "adwaita-icon-theme";
  inter-font.nix = "inter";
  noto-fonts-emoji.nix = "noto-fonts-color-emoji";
  otf-font-awesome.nix = "font-awesome";
  qt5ct.nix = "libsForQt5.qt5ct";
  qt6-5compat.nix = "qt6.qt5compat";
  qt6ct.nix = "qt6Packages.qt6ct";
  ttf-fantasque-nerd.nix = "nerd-fonts.fantasque-sans-mono";
  ttf-fira-code.nix = "fira-code";
  ttf-firacode-nerd.nix = "nerd-fonts.fira-code";
  ttf-jetbrains-mono.nix = "jetbrains-mono";
  ttf-jetbrains-mono-nerd.nix = "nerd-fonts.jetbrains-mono";
  # Desktop packages that NixOS loads only through a module or a wrapper:
  # fcitx5 and its bundled parts (i18n.inputMethod), mpv and its scripts, the
  # PipeWire parts (services.pipewire) and Thunar and its plugins
  # (programs.thunar). modules/desktop/module.nix installs them on NixOS.
  # A fcitx5 addon keeps its nixpkgs path: the desktop module loads each
  # native fcitx5-* package other than these parts as an addon.
  # The gvfs-* backends are part of gvfs, and pipewire-audio of PipeWire, on NixOS.
  fcitx5.nix = false;
  fcitx5-configtool.nix = false;
  fcitx5-gtk.nix = false;
  fcitx5-qt.nix = false;
  gvfs-afc.nix = false;
  gvfs-dnssd.nix = false;
  gvfs-goa.nix = false;
  gvfs-gphoto2.nix = false;
  gvfs-mtp.nix = false;
  gvfs-nfs.nix = false;
  gvfs-onedrive.nix = false;
  gvfs-smb.nix = false;
  gvfs-wsdd.nix = false;
  mpv.nix = false;
  mpv-mpris.nix = false;
  pipewire-alsa.nix = false;
  pipewire-audio.nix = false;
  pipewire-pulse.nix = false;
  thunar.nix = false;
  thunar-archive-plugin.nix = false;
  thunar-volman.nix = false;
  # Desktop packages without a nixpkgs package. NixOS skips them.
  ttf-droid.nix = false;
  # Packages whose nixpkgs name differs from the logical name.
  bluez-utils.nix = "bluez";
  ca-certificates.nix = "cacert";
  edk2-ovmf.nix = "OVMF";
  libnewt.nix = "newt";
  network-manager-applet.nix = "networkmanagerapplet";
  nm-connection-editor.nix = "networkmanagerapplet";
  # The AMD variant: the full one builds the unfree CUDA toolkit.
  nvtop.nix = "nvtopPackages.amd";
  python.nix = "python3";
  procps-ng.nix = "procps";
  qemu-desktop.nix = "qemu";
  # Arch-only packages: Arch tooling, Arch package groups, and packages that
  # NixOS loads through its own options (microcode, Mesa drivers).
  amd-ucode.nix = false;
  intel-ucode.nix = false;
  lib32-vulkan-radeon.nix = false;
  vulkan-radeon.nix = false;
  base-devel.nix = false;
  ca-certificates-utils.nix = false;
  linux-headers.nix = false;
  pacman-contrib.nix = false;
  realtime-privileges.nix = false;
  rtirq.nix = false;
  # Build tools of the patched Noctalia package.
  nlohmann-json.nix = "nlohmann_json";
  ttf-dejavu.nix = "dejavu_fonts";
}
