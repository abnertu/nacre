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
    # Package inventory of logical names. modules/packages/catalog.nix maps them
    # and tells you how to change them. `required` lists the packages that a Nacre
    # unit, session, alias or configuration file starts or loads.
    packageInventory = {
      desktop = {
        enable = desktop;
        # The session, its portals, input method, terminal, theme engines and themes,
        # and the tools that the bundled Hyprland bindings start.
        required = [
          "fcitx5"
          "fcitx5-chewing"
          "fcitx5-gtk"
          "fcitx5-qt"
          "ghostty"
          "grim"
          "hyprland"
          "hyprpolkitagent"
          "libnotify"
          "pipewire"
          "pipewire-pulse"
          "qt5ct"
          "qt6-5compat"
          "qt6ct"
          "quickshell"
          "slurp"
          "swappy"
          "thunar"
          "uwsm"
          "wireplumber"
          "wl-clipboard"
          "xdg-desktop-portal-gtk"
          "xdg-desktop-portal-hyprland"
          "yad"
        ];
        defaults = [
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
          "gvfs"
          "gvfs-mtp"
          "hypridle"
          "hyprlock"
          "hyprsunset"
          "imagemagick"
          "inter-font"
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
          "thunar-archive-plugin"
          "thunar-volman"
          "ttf-droid"
          "ttf-fantasque-nerd"
          "ttf-fira-code"
          "ttf-firacode-nerd"
          "ttf-jetbrains-mono"
          "ttf-jetbrains-mono-nerd"
          "tumbler"
          "xarchiver"
          "xdotool"
          "xdg-user-dirs"
          "bibata-cursor-theme"
          "mpv-mpris"
          "mpvpaper"
          "noto-fonts-tc-vf"
          "ttf-victor-mono"
          "zen-browser"
        ];
      };
      workstation-tools = {
        enable =
          desktop
          && (config.users.users.${config.deployment.username}.profiles.workstation-tools.enable or false);
        defaults = [
          "gimp"
          "obs-studio"
          "qalculate-gtk"
          "vlc"
        ];
      };
    };
  };
}
