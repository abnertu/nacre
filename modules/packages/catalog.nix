# The package catalog: how each logical package name maps to each platform.
# A name without an entry maps to itself in pacman and in nixpkgs.
# - `arch`: a pacman name, `{ aur = <name> | true; }` or `{ lizardbyte = <name>; }`.
#   `aur = true` selects the AUR package of the logical name.
# - `nix`: an attribute path in nixpkgs, or `false` for a package without its
#   own nixpkgs package: an Arch-only package, or a part that a NixOS module
#   bundles. NixOS skips such a native package unless a feature lists it in
#   `nixos.modulePackages`, and `source = "nix"` fails.
# - `distroOnly`: distribution-only. Only the distribution installs it, and
#   `source = "nix"` fails.
# - `nixOnly`: no distribution package provides it. `source = "native"` fails.
#
# To change the packages of one machine, declare `packages.<name>` in its
# configuration.nix. templates/machine/configuration.nix shows each change.
#
# To change the packages of Nacre:
# - Add a package: list its name in the inventory of its feature.
#   Use `required` when a Nacre unit, session, alias or configuration file starts or loads it.
#   Use `defaults` for all other packages.
# - Add a Nix package to a profile: list its name in the packages.nix of the profile.
#   Profile entries are plain names with source nix. `required` and `defaults`
#   mean the same as in a feature inventory.
# - Add an entry to this catalog in these cases:
#   - The Arch name differs from the logical name.
#   - The package comes from the AUR or LizardByte.
#   - The package is distribution-only or Nix-only. List each GUI application,
#     font, theme and desktop component as distribution-only. A GUI package
#     takes `source = "nix"` only when it needs patches that only a Nix overlay
#     applies reasonably. Leave it out of the catalog then, and give the reason
#     in its feature guide, as WinBoat does.
#   - The package is a Nix default. The catalog lists each Nix default, so the
#     package reference shows its Arch name and a review can check that name.
# - Change the default source of a feature package: write its inventory entry
#   as `{ name = "yt-dlp"; source = "nix"; }`.
# - Change the default source of a profile package to native: move its name to
#   a feature inventory, such as `base` in modules/system/module.nix. Delete its
#   catalog entry when the entry only lists it as a Nix default.
# - Withdraw a package: delete its name from its inventory.
#   Delete its catalog entry when no inventory lists the name.
# - Hold a package: only a machine holds a package.
#   `packages.<name>.hold = true` also installs the package.
#   Add `manage = false` to hold a package without installing it.
let
  distroOnly =
    names:
    builtins.listToAttrs (
      map (name: {
        inherit name;
        value.distroOnly = true;
      }) names
    );
  # Nix defaults whose Arch name is the logical name.
  same =
    names:
    builtins.listToAttrs (
      map (name: {
        inherit name;
        value = { };
      }) names
    );
  aur =
    names:
    builtins.listToAttrs (
      map (name: {
        inherit name;
        value.arch.aur = true;
      }) names
    );
in
# GUI applications, fonts, themes and desktop components.
distroOnly [
  "adwaita-fonts"
  "adwaita-icon-theme"
  "baobab"
  "blueman"
  "fcitx5-chewing"
  "freerdp"
  "ghostty"
  "gimp"
  "gvfs"
  "hypridle"
  "hyprland"
  "hyprlock"
  "hyprpolkitagent"
  "hyprsunset"
  "loupe"
  "noctalia"
  "noto-fonts"
  "nwg-displays"
  "nwg-look"
  "obs-studio"
  "papirus-icon-theme"
  "pavucontrol"
  "pipewire"
  "qalculate-gtk"
  "quickshell"
  "remmina"
  "swappy"
  "tumbler"
  "uwsm"
  "virt-manager"
  "vlc"
  "winetricks"
  "wireplumber"
  "xarchiver"
  "xdg-desktop-portal-gtk"
  "xdg-desktop-portal-hyprland"
  "xdg-user-dirs"
  "yad"
]
# AUR packages under their own names.
// aur [
  "claude-code"
  "powerpanel"
]
// same [
  "bat"
  "bc"
  "chafa"
  "fd"
  "gum"
  "jq"
  "just"
  "lazygit"
  "pnpm"
  "ripgrep"
  "rsync"
  "tldr"
  "unzip"
  "wget"
]
// {
  bibata-cursor-theme = {
    arch.aur = "bibata-cursor-theme-bin";
    nix = "bibata-cursors";
    distroOnly = true;
  };
  claude-desktop = {
    arch.aur = true;
    distroOnly = true;
  };
  codex.arch.aur = "openai-codex-bin";
  gh.arch = "github-cli";
  git-credential-manager.arch.aur = "git-credential-manager-bin";
  mpvpaper = {
    arch.aur = true;
    distroOnly = true;
  };
  nix-output-monitor.nixOnly = true;
  # npm depends on nodejs and adds npm and npx.
  nodejs.arch = "npm";
  # The nixpkgs Noto CJK fonts hold the TC variant.
  noto-fonts-tc-vf = {
    arch.aur = true;
    nix = "noto-fonts-cjk-sans";
    distroOnly = true;
  };
  p7zip.arch = "7zip";
  polychromatic = {
    arch.aur = true;
    distroOnly = true;
  };
  sunshine = {
    arch.lizardbyte = "sunshine";
    distroOnly = true;
  };
  tree-sitter.arch = "tree-sitter-cli";
  ttf-victor-mono = {
    arch.aur = true;
    nix = "victor-mono";
    distroOnly = true;
  };
  vesktop = {
    arch.aur = "vesktop-bin";
    distroOnly = true;
  };
  vicinae = {
    arch.aur = "vicinae-bin";
    distroOnly = true;
  };
  wine = {
    nix = "wineWow64Packages.stable";
    distroOnly = true;
  };
  # nixpkgs has no Zen Browser.
  zen-browser = {
    arch.aur = "zen-browser-bin";
    nix = false;
    distroOnly = true;
  };
  # Desktop packages whose nixpkgs path differs from the logical name.
  adobe-source-code-pro-fonts = {
    nix = "source-code-pro";
    distroOnly = true;
  };
  adw-gtk-theme = {
    nix = "adw-gtk3";
    distroOnly = true;
  };
  adwaita-cursors = {
    nix = "adwaita-icon-theme";
    distroOnly = true;
  };
  inter-font = {
    nix = "inter";
    distroOnly = true;
  };
  noto-fonts-emoji = {
    nix = "noto-fonts-color-emoji";
    distroOnly = true;
  };
  otf-font-awesome = {
    nix = "font-awesome";
    distroOnly = true;
  };
  qt5ct = {
    nix = "libsForQt5.qt5ct";
    distroOnly = true;
  };
  qt6-5compat = {
    nix = "qt6.qt5compat";
    distroOnly = true;
  };
  qt6ct = {
    nix = "qt6Packages.qt6ct";
    distroOnly = true;
  };
  ttf-fantasque-nerd = {
    nix = "nerd-fonts.fantasque-sans-mono";
    distroOnly = true;
  };
  ttf-fira-code = {
    nix = "fira-code";
    distroOnly = true;
  };
  ttf-firacode-nerd = {
    nix = "nerd-fonts.fira-code";
    distroOnly = true;
  };
  ttf-jetbrains-mono = {
    nix = "jetbrains-mono";
    distroOnly = true;
  };
  ttf-jetbrains-mono-nerd = {
    nix = "nerd-fonts.jetbrains-mono";
    distroOnly = true;
  };
  # Desktop packages that NixOS loads only through a module or a wrapper:
  # fcitx5 and its bundled parts (i18n.inputMethod), mpv and its scripts, the
  # PipeWire parts (services.pipewire) and Thunar and its plugins
  # (programs.thunar). modules/desktop/module.nix installs them on NixOS.
  # A fcitx5 addon keeps its nixpkgs path: the desktop module loads each
  # native fcitx5-* package other than these parts as an addon.
  # The gvfs-* backends are part of gvfs, and pipewire-audio of PipeWire, on NixOS.
  fcitx5 = {
    nix = false;
    distroOnly = true;
  };
  fcitx5-configtool = {
    nix = false;
    distroOnly = true;
  };
  fcitx5-gtk = {
    nix = false;
    distroOnly = true;
  };
  fcitx5-qt = {
    nix = false;
    distroOnly = true;
  };
  gvfs-afc = {
    nix = false;
    distroOnly = true;
  };
  gvfs-dnssd = {
    nix = false;
    distroOnly = true;
  };
  gvfs-goa = {
    nix = false;
    distroOnly = true;
  };
  gvfs-gphoto2 = {
    nix = false;
    distroOnly = true;
  };
  gvfs-mtp = {
    nix = false;
    distroOnly = true;
  };
  gvfs-nfs = {
    nix = false;
    distroOnly = true;
  };
  gvfs-onedrive = {
    nix = false;
    distroOnly = true;
  };
  gvfs-smb = {
    nix = false;
    distroOnly = true;
  };
  gvfs-wsdd = {
    nix = false;
    distroOnly = true;
  };
  mpv = {
    nix = false;
    distroOnly = true;
  };
  mpv-mpris = {
    nix = false;
    distroOnly = true;
  };
  pipewire-alsa = {
    nix = false;
    distroOnly = true;
  };
  pipewire-audio = {
    nix = false;
    distroOnly = true;
  };
  pipewire-pulse = {
    nix = false;
    distroOnly = true;
  };
  thunar = {
    nix = false;
    distroOnly = true;
  };
  thunar-archive-plugin = {
    nix = false;
    distroOnly = true;
  };
  thunar-volman = {
    nix = false;
    distroOnly = true;
  };
  # Desktop packages without a nixpkgs package. NixOS skips them.
  ttf-droid = {
    nix = false;
    distroOnly = true;
  };
  # Packages whose nixpkgs name differs from the logical name.
  bluez-utils.nix = "bluez";
  ca-certificates.nix = "cacert";
  edk2-ovmf.nix = "OVMF";
  libnewt.nix = "newt";
  network-manager-applet = {
    nix = "networkmanagerapplet";
    distroOnly = true;
  };
  nm-connection-editor = {
    nix = "networkmanagerapplet";
    distroOnly = true;
  };
  # The AMD variant: the full one builds the unfree CUDA toolkit.
  nvtop.nix = "nvtopPackages.amd";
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
  ttf-dejavu = {
    distroOnly = true;
    nix = "dejavu_fonts";
  };
}
