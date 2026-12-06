# The graphical session: its switches, tty1 autologin and the session,
# portal, input-method, terminal, theme and workstation tool packages.
{
  config,
  lib,
  inputs,
  ...
}:
let
  desktop = config.desktop.enable;
  nixos = config.deployment.platform == "nixos";
  unstable = inputs.nixpkgs-unstable.legacyPackages.${config.nixpkgs.hostPlatform};
  installed =
    name:
    config.resolvedPackages ? ${name}
    && config.resolvedPackages.${name}.install
    && config.resolvedPackages.${name}.source == "native";
  # On NixOS, each native fcitx5-* package is a fcitx5 addon, except the parts
  # that NixOS's fcitx5 always bundles.
  fcitx5Addons = lib.filter (
    name:
    lib.hasPrefix "fcitx5-" name
    && installed name
    && !config.resolvedPackages.${name}.archOnly
    && !builtins.elem name [
      "fcitx5-configtool"
      "fcitx5-gtk"
      "fcitx5-qt"
    ]
  ) (builtins.attrNames config.resolvedPackages);
  # The gvfs backends that Arch splits into gvfs-* packages, by meson option.
  # gvfs-onedrive depends on gvfs-goa, so an installed child keeps its parent.
  gvfsBackends = [
    "afc"
    "dnssd"
    "goa"
    "gphoto2"
    "mtp"
    "nfs"
    "onedrive"
    "smb"
    "wsdd"
  ];
  hasBackend =
    backend: installed "gvfs-${backend}" || (backend == "goa" && installed "gvfs-onedrive");
  withdrawnBackends = lib.filter (backend: !hasBackend backend) gvfsBackends;
  gvfsLoaded = installed "gvfs" || lib.any hasBackend gvfsBackends;
  # gvfs on NixOS, without services.gvfs: that module always adds libmtp's
  # udev rules. The parts follow the declared gvfs-* packages as pacman does
  # on Arch. checks/gvfs-module-parts.nix fails when nixpkgs' module drifts.
  gvfsModule =
    { pkgs, ... }:
    let
      # gvfsd names its backends' directory, so only a build leaves one out.
      # Arch keeps dav in gvfs-dnssd; gvfs builds it with the http backend.
      gvfs =
        if withdrawnBackends == [ ] then
          pkgs.gnome.gvfs
        else
          pkgs.gnome.gvfs.overrideAttrs (old: {
            mesonFlags = old.mesonFlags ++ map (backend: "-D${backend}=false") withdrawnBackends;
            postInstall =
              (old.postInstall or "")
              + lib.optionalString (!hasBackend "dnssd") ''
                rm "$out/share/gvfs/mounts/dav.mount"
              '';
          });
      # As Arch generates them: no group, so systemd's uaccess grants access.
      gphotoRules = pkgs.runCommand "gphoto2-udev-rules" { } ''
        mkdir -p "$out/lib/udev/rules.d" "$out/lib/udev/hwdb.d"
        ${pkgs.libgphoto2}/lib/libgphoto2/print-camera-list udev-rules version 201 \
          > "$out/lib/udev/rules.d/40-gphoto.rules"
        cp ${pkgs.libgphoto2}/lib/udev/hwdb.d/* "$out/lib/udev/hwdb.d/"
      '';
    in
    {
      environment.systemPackages = [ gvfs ] ++ lib.optional (hasBackend "wsdd") pkgs.wsdd;
      services.dbus.packages = [ gvfs ];
      # The package's rule starts usbmuxd for an Apple device, as on Arch.
      systemd.packages = [ gvfs ] ++ lib.optional (hasBackend "afc") pkgs.usbmuxd;
      services.udev.packages =
        lib.optional (hasBackend "mtp") pkgs.libmtp.out
        ++ lib.optional (hasBackend "afc") pkgs.usbmuxd
        ++ lib.optional (hasBackend "gphoto2") gphotoRules;
      services.udisks2.enable = true;
      environment.sessionVariables.GIO_EXTRA_MODULES = [ "${gvfs}/lib/gio/modules" ];
    };
  enabledByDefault = description: lib.mkEnableOption description // { default = true; };
in
{
  options.desktop = {
    enable = lib.mkEnableOption "the graphical home composition";
    paths = {
      bin = lib.mkOption {
        type = lib.types.str;
        default = if nixos then "/run/current-system/sw/bin" else "/usr/bin";
        readOnly = true;
        internal = true;
        description = "Directory of the system programs that the session units and scripts run.";
      };
      hyprpolkitagent = lib.mkOption {
        type = lib.types.str;
        # NixOS links no libexec directory into the system profile.
        default =
          if nixos then
            "${unstable.hyprpolkitagent}/libexec/hyprpolkitagent"
          else
            "/usr/lib/hyprpolkitagent/hyprpolkitagent";
        readOnly = true;
        internal = true;
        description = "Executable of the Hyprland Polkit authentication agent.";
      };
    };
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
        "-${config.desktop.paths.bin}/agetty --autologin ${config.deployment.username} --noclear %I $TERM"
      ];
    };
    # The packages that the NixOS module below owns and loads. As pacman does
    # on Arch, an installed child also loads its parent.
    nixos.modulePackages = lib.mkIf desktop (
      lib.filter installed (
        [
          "fcitx5"
          "fcitx5-configtool"
          "fcitx5-gtk"
          "fcitx5-qt"
          "pipewire"
          "pipewire-alsa"
          "pipewire-audio"
          "pipewire-pulse"
          "wireplumber"
          "thunar"
          "thunar-archive-plugin"
          "thunar-volman"
          "mpv"
          "mpv-mpris"
          "gvfs"
          "gvfs-afc"
          "gvfs-dnssd"
          "gvfs-goa"
          "gvfs-gphoto2"
          "gvfs-mtp"
          "gvfs-nfs"
          "gvfs-onedrive"
          "gvfs-smb"
          "gvfs-wsdd"
        ]
        ++ fcitx5Addons
      )
    );
    # The bundled configuration targets the desktop stack that Arch ships.
    # nixos-unstable has the same versions; the stable release lags behind.
    # NixOS loads some desktop packages only through its own modules; each
    # follows its resolved package, so a withdrawn package leaves as on Arch.
    nixos.modules =
      lib.optional (desktop && gvfsLoaded) gvfsModule
      ++ lib.optional desktop (
        { pkgs, ... }:
        {
          programs.hyprland = {
            enable = installed "hyprland";
            withUWSM = installed "uwsm";
          };
          xdg.portal = {
            enable = true;
            extraPortals = lib.optional (installed "xdg-desktop-portal-gtk") pkgs.xdg-desktop-portal-gtk;
          };
          services.pipewire = {
            enable = installed "pipewire";
            wireplumber.enable = installed "wireplumber";
            pulse.enable = installed "pipewire-pulse";
            alsa.enable = installed "pipewire-alsa";
          };
          # As the Arch session: no GTK_IM_MODULE, GTK uses the Wayland protocol.
          i18n.inputMethod = {
            enable = installed "fcitx5";
            type = "fcitx5";
            fcitx5 = {
              waylandFrontend = true;
              addons = map (
                name: lib.getAttrFromPath (lib.splitString "." config.resolvedPackages.${name}.nix) unstable
              ) fcitx5Addons;
            };
          };
          # nixpkgs has Noto Sans CJK TC, not the Noto Sans TC family that the
          # bundled Qt settings name.
          fonts.fontconfig.localConf = lib.mkIf (installed "noto-fonts-tc-vf") ''
            <?xml version="1.0"?>
            <!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
            <fontconfig>
              <alias binding="same">
                <family>Noto Sans TC</family>
                <prefer><family>Noto Sans CJK TC</family></prefer>
              </alias>
            </fontconfig>
          '';
          programs.thunar = {
            enable = installed "thunar";
            plugins =
              lib.optional (installed "thunar-archive-plugin") pkgs.thunar-archive-plugin
              ++ lib.optional (installed "thunar-volman") pkgs.thunar-volman;
          };
          services.tumbler.enable = installed "tumbler";
          environment.systemPackages = lib.optional (installed "mpv" || installed "mpv-mpris") (
            if installed "mpv-mpris" then
              pkgs.mpv.override { scripts = [ pkgs.mpvScripts.mpris ]; }
            else
              pkgs.mpv
          );
          nixpkgs.overlays = [
            (_: _: {
              noctalia =
                if config.desktop.noctalia.patch then
                  unstable.noctalia.overrideAttrs (old: {
                    patches = (old.patches or [ ]) ++ [ ../noctalia/remoteapp-taskbar.patch ];
                  })
                else
                  unstable.noctalia;
              inherit (unstable)
                hyprland
                hyprpolkitagent
                quickshell
                uwsm
                vicinae
                xdg-desktop-portal-hyprland
                ;
            })
            # The Qt plugins that the unstable programs load need their Qt
            # version: the qt6ct style and the fcitx5 input context. The fcitx5
            # module resolves its package in this scope; the addons above come
            # from unstable too, so they match its fcitx5 core.
            (_: prev: {
              qt6Packages = prev.qt6Packages.overrideScope (
                _: _: {
                  inherit (unstable.qt6Packages) fcitx5-configtool fcitx5-qt qt6ct;
                  # Stable GTK and Qt 5 programs load the GTK and Qt 5 modules.
                  fcitx5-with-addons = unstable.qt6Packages.fcitx5-with-addons.override {
                    inherit (prev) fcitx5-gtk libsForQt5;
                    withConfigtool = installed "fcitx5-configtool";
                  };
                }
              );
            })
          ];
        }
      );
    # On Arch, the usbmuxd package's sysusers file creates the account.
    users = lib.mkIf (desktop && nixos && hasBackend "afc") {
      systemUsers.usbmux = {
        group = "usbmux";
        description = "usbmux daemon";
      };
      groups.usbmux = { };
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
          "lua"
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
          "freerdp"
          "gvfs"
          "gvfs-afc"
          "gvfs-dnssd"
          "gvfs-goa"
          "gvfs-gphoto2"
          "gvfs-mtp"
          "gvfs-nfs"
          "gvfs-onedrive"
          "gvfs-smb"
          "gvfs-wsdd"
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
          "remmina"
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
