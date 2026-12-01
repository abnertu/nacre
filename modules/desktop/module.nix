# The graphical session: its switches, tty1 autologin and the session,
# portal, input-method, terminal, theme and workstation tool packages.
{ config, lib, ... }:
let
  desktop = config.desktop.enable;
  enabledByDefault = description: lib.mkEnableOption description // { default = true; };
in
{
  options.desktop = {
    enable = lib.mkEnableOption "the graphical home composition";
    hyprpolkitagent.enable = enabledByDefault "the Hyprland Polkit authentication agent";
    overview.enable = enabledByDefault "the Quickshell workspace overview";
    tailscaleTray.enable = enabledByDefault "the Tailscale tray icon";
  };
  config = {
    # Autologin on tty1 starts the desktop session. A restart would end it.
    systemd.services."getty@tty1" = lib.mkIf desktop {
      overrideStrategy = "asDropin";
      restartIfChanged = false;
      adopt = lib.mkOverride 1100 true;
      serviceConfig.ExecStart = [
        ""
        "-/sbin/agetty --autologin ${config.deployment.username} --noclear %I $TERM"
      ];
    };
    arch.inventory = {
      desktop = {
        enable = desktop;
        # The session, its portals, input method, terminal and themes engines.
        pacman.required = [
          "fcitx5"
          "fcitx5-chewing"
          "fcitx5-gtk"
          "fcitx5-qt"
          "ghostty"
          "hyprland"
          "hyprpolkitagent"
          "pipewire"
          "pipewire-pulse"
          "qt5ct"
          "qt6-5compat"
          "qt6ct"
          "quickshell"
          "uwsm"
          "wireplumber"
          "xdg-desktop-portal-gtk"
          "xdg-desktop-portal-hyprland"
        ];
        pacman.defaults = [
          "adobe-source-code-pro-fonts"
          "adw-gtk-theme"
          "adwaita-cursors"
          "adwaita-fonts"
          "adwaita-icon-theme"
          "baobab"
          "brightnessctl"
          "cliphist"
          "ddcutil"
          "fcitx5-configtool"
          "ffmpegthumbnailer"
          "grim"
          "gvfs"
          "gvfs-mtp"
          "hypridle"
          "hyprlock"
          "hyprsunset"
          "imagemagick"
          "inter-font"
          "libnotify"
          "loupe"
          "mpv"
          "noto-fonts"
          "noto-fonts-emoji"
          "nwg-displays"
          "nwg-look"
          "otf-font-awesome"
          "papirus-icon-theme"
          "pavucontrol"
          "pipewire-alsa"
          "pipewire-audio"
          "playerctl"
          "slurp"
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
          "wl-clipboard"
          "xarchiver"
          "xdotool"
          "xdg-user-dirs"
          "yad"
        ];
        aur.defaults = [
          "bibata-cursor-theme-bin"
          "mpv-mpris"
          "mpvpaper"
          "noto-fonts-tc-vf"
          "ttf-victor-mono"
          "zen-browser-bin"
        ];
      };
      workstation-tools = {
        enable =
          desktop
          && (config.users.users.${config.deployment.username}.profiles.workstation-tools.enable or false);
        pacman.defaults = [
          "gimp"
          "obs-studio"
          "qalculate-gtk"
          "vlc"
        ];
      };
    };
  };
}
