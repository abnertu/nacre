# The package catalog: how each logical package name maps to each platform.
# A name without an entry maps to itself in pacman and in nixpkgs.
# - `arch`: a pacman name, `{ aur = <name> | true; }` or `{ lizardbyte = <name>; }`.
#   `aur = true` selects the AUR package of the logical name.
# - `nix`: an attribute path in nixpkgs, or `false` for an Arch-only package
#   without a NixOS counterpart. NixOS skips such a native package, and
#   `source = "nix"` fails.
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
#   - The package is distribution-only or Nix-only.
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
  "adobe-source-code-pro-fonts"
  "adw-gtk-theme"
  "adwaita-cursors"
  "adwaita-fonts"
  "adwaita-icon-theme"
  "baobab"
  "blueman"
  "fcitx5"
  "fcitx5-chewing"
  "fcitx5-configtool"
  "fcitx5-gtk"
  "fcitx5-qt"
  "ghostty"
  "gimp"
  "gvfs"
  "gvfs-mtp"
  "hypridle"
  "hyprland"
  "hyprlock"
  "hyprpolkitagent"
  "hyprsunset"
  "inter-font"
  "loupe"
  "mpv"
  "noctalia"
  "noto-fonts"
  "noto-fonts-emoji"
  "nwg-displays"
  "nwg-look"
  "obs-studio"
  "otf-font-awesome"
  "papirus-icon-theme"
  "pavucontrol"
  "pipewire"
  "pipewire-alsa"
  "pipewire-audio"
  "pipewire-pulse"
  "qalculate-gtk"
  "qt5ct"
  "qt6-5compat"
  "qt6ct"
  "quickshell"
  "swappy"
  "thunar"
  "thunar-archive-plugin"
  "thunar-volman"
  "ttf-droid"
  "ttf-fantasque-nerd"
  "ttf-fira-code"
  "ttf-firacode-nerd"
  "ttf-jetbrains-mono"
  "ttf-jetbrains-mono-nerd"
  "tumbler"
  "uwsm"
  "virt-manager"
  "vlc"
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
  "ripgrep"
  "rsync"
  "tldr"
  "unzip"
  "wget"
]
// {
  bibata-cursor-theme = {
    arch.aur = "bibata-cursor-theme-bin";
    distroOnly = true;
  };
  claude-desktop = {
    arch.aur = true;
    distroOnly = true;
  };
  codex.arch.aur = "openai-codex-bin";
  gh.arch = "github-cli";
  git-credential-manager.arch.aur = "git-credential-manager-bin";
  mpv-mpris = {
    arch.aur = true;
    distroOnly = true;
  };
  mpvpaper = {
    arch.aur = true;
    distroOnly = true;
  };
  nix-output-monitor.nixOnly = true;
  # npm depends on nodejs and adds npm and npx.
  nodejs.arch = "npm";
  noto-fonts-tc-vf = {
    arch.aur = true;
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
  zen-browser = {
    arch.aur = "zen-browser-bin";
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
  nvtop.nix = "nvtopPackages.full";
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
  ufw.nix = false;
}
