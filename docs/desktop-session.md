# Desktop session

UWSM starts Hyprland. Arch provides native graphical binaries. Home Manager supplies configuration and user services. Each application has one startup owner. Activation starts new units, restarts changed units and stops removed units. Unchanged services continue to run.

Noctalia owns the StatusNotifier watcher. Tray applications wait for it. Vicinae accepts a late watcher. Vesktop keeps compatibility flags in its own service. Sunshine captures through Wayland `wlr`. The development profile uses GPG-backed `pass` for password storage and Git credentials.

## Themes

Application configuration selects theme files that Noctalia rewrites at runtime:

| Application | File under the XDG configuration directory |
| --- | --- |
| Ghostty | `ghostty/themes/noctalia` |
| GTK 3 / 4 | `gtk-3.0/noctalia.css`, `gtk-4.0/noctalia.css` |
| qt5ct / qt6ct, Fusion style | `qt5ct/colors/noctalia.conf`, `qt6ct/colors/noctalia.conf` |
| btop / cava | `btop/themes/noctalia.theme`, `cava/themes/noctalia` |
| Vesktop | `vesktop/themes/noctalia*.css`, `discord-system24.css` |
| Hyprland | `hypr/noctalia.lua`, writable only with a local worktree |

Select templates in reviewed Noctalia preferences. The files appear after the first Noctalia run and follow the wallpaper. The bundled Hyprland configuration uses its committed palette. The default Ghostty, btop and cava configuration already selects these files. A replacement configuration must also select them. Hooks can then reload programs without changes to read-only declarations.

## Application settings

fcitx5 uses read-only declarations under `workstation.fcitx5`. Change input methods and global options in the home configuration, then switch. The fcitx5 GUI cannot save them. Declare only non-default values. Learned phrases stay writable under `~/.local/share/fcitx5`. An existing configuration directory blocks activation. Move it aside deliberately.

Nacre supplies public Noctalia preferences. A reviewed snapshot in the machine flake overrides them. `nacre checkhealth` reports drift. [Capture](noctalia-config.md#capture) records GUI changes for review.

Vesktop writes its own settings. Nacre seeds a writable default for each missing JSON file. Existing settings stay intact during activation. Use Vesktop to change its preferences.

## Noctalia encrypted storage

The Noctalia file storage key lives outside Git and the store, at `~/.local/share/noctalia/file-key-v1/master-key`. Activation generates a missing key. Encrypted data that you restore without its original key is unreadable. Back up the key and the data together, as the [backup guide](backup.md) describes.

## Checking the session

```bash
systemctl --user is-active noctalia.service
busctl --user call org.freedesktop.DBus /org/freedesktop/DBus \
  org.freedesktop.DBus GetConnectionUnixProcessID s org.kde.StatusNotifierWatcher
systemctl --user show noctalia.service -p MainPID
```

The watcher PID must belong to Noctalia. A shell restart must recover the tray while unrelated applications keep running.

## Live development

Home Manager projects Nacre’s bundled Hyprland configuration into `~/.config/hypr`. It projects the pinned `nvim-config` input into `~/.config/nvim`. Projection does not overwrite a Git worktree or a backup directory.

To use another published source, add it as a machine flake input. Then select it. Replace any `nacre/hypr-config` input override with this setting:

```nix
outputs = { nacre, ... }@inputs: nacre.lib.mkFlake {
  modules = [
    ./configuration.nix
    { users.users.alice.sources.hyprland = inputs.my-hypr; }
  ];
};
```

Use `sources.neovim` for Neovim. For edits without a rebuild, choose absolute local paths:

```nix
users.users.alice.development = {
  neovimPath = "/home/alice/src/orbitvim";
  hyprlandPath = "/home/alice/src/hypr";
};
```

Home Manager links directly to each worktree and skips the projection check of that target. To apply edits, reload the editor or compositor. Set the path to `null` to restore source selection and projection checks.

## Hyprland configuration

Nacre validates the bundled configuration with Arch Hyprland 0.57. Find its entry point at [hyprland.lua](../modules/hyprland/config/hyprland.lua).

| Change | Directory under `modules/hyprland/config` |
| --- | --- |
| Bindings and gestures | `lua/hyprconf/input/` |
| Compositor appearance and rules | `lua/hyprconf/compositor/` |
| Startup, environment and monitors | `lua/hyprconf/session/` |
| Desktop helper commands | `lua/hyprconf/commands/` |
| Animation and monitor presets | `profiles/` |

Set wallpaper, bars and widgets in [Noctalia preferences](noctalia-config.md).
