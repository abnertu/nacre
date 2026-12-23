# Desktop

Autologin on tty1 runs the zsh login profile, which starts Hyprland through UWSM. The platform provides native graphical binaries: Arch packages or the NixOS system. See [NixOS](nixos.md) for the NixOS differences. Home Manager supplies configuration and user services. Each application has one startup owner. Activation starts new units, restarts changed units and stops removed units. Unchanged services continue to run.

Noctalia owns the StatusNotifier watcher. Tray applications wait for it. Vicinae accepts a late watcher. Vesktop keeps compatibility flags in its own service. Sunshine captures through Wayland `wlr`. The overview configuration deploys with the `graphical-session` switch while `desktop.overview.enable` is true. The development profile uses GPG-backed `pass` for password storage and Git credentials.

## Themes

Application configuration selects theme files that Noctalia rewrites at runtime:

| Application | File under the XDG configuration directory |
| --- | --- |
| Ghostty | `ghostty/themes/noctalia` |
| GTK 3 / 4 | `gtk-3.0/noctalia.css`, `gtk-4.0/noctalia.css` |
| qt5ct / qt6ct, Fusion style | `qt5ct/colors/noctalia.conf`, `qt6ct/colors/noctalia.conf` |
| btop / cava | `btop/themes/noctalia.theme`, `cava/themes/noctalia` |
| Vesktop | `vesktop/themes/noctalia*.css`, `discord-system24.css` |
| Hyprland | `hypr/noctalia.lua` |

Select templates in reviewed [Noctalia preferences](#noctalia-preferences). The files appear after the first Noctalia run and follow the wallpaper. Hyprland uses its bundled palette until Noctalia generates one. After the file first appears, run `hyprctl reload`. Reload manually if an atomic file replacement is not detected. The default Ghostty, btop and cava configuration already selects these files. A replacement configuration must also select them.

## Application settings

fcitx5 uses read-only declarations under `workstation.fcitx5`. Change input methods and global options in the home configuration, then switch. The fcitx5 GUI cannot save them. Declare only non-default values. Learned phrases stay writable under `~/.local/share/fcitx5`. An existing configuration directory blocks activation. Move it aside deliberately.

Vesktop writes its own settings. Nacre seeds a writable default for each missing JSON file. Existing settings stay intact during activation. Use Vesktop to change its preferences.

Set `programs.sunshine.desktopOnly = true;` to offer only Desktop to Moonlight.
Sunshine keeps its native configuration, credentials, and paired devices.
Remove this setting to return to Sunshine's own application list.

## Windows applications

Set `programs.wine.enable = true;` in the machine configuration to include Wine and Winetricks.
On Arch, run `nacre upgrade system` to install them.
On NixOS, run `nacre switch` to install them.

### WinBoat

Enable the desktop, KVM, and Podman before you set `programs.winboat.enable = true;`.
On Arch, run `nacre upgrade system` if you also enabled the desktop, KVM, or Podman.
Otherwise, run `nacre switch`.
Home Manager installs WinBoat into every home, on Arch and on NixOS, because a Nix overlay patches it.
Open WinBoat from the application menu.
Select Podman in the [WinBoat setup](https://www.winboat.app/).
Keep USB passthrough disabled with Podman.
Choose a new directory for Windows data.
Install Windows through WinBoat.
Setup uses the Windows equivalent of the host time zone when a mapping exists.
WinBoat updates the guest server once after a Nacre WinBoat update.
The guest server makes Windows read its virtual clock as UTC.
It also gives each RemoteApp session the host time zone.
The setting takes effect at the next Windows start.
After that update, stop and start WinBoat once to correct an existing guest's clock.
After a new installation, stop and start WinBoat once as well.
Install each undeclared Windows app inside the virtual machine.
Start installed apps from WinBoat.
WinBoat uses its bundled FreeRDP client to show Windows apps in Hyprland.
The client redirects host cameras to Windows through RDP, because Podman has no USB passthrough.
Windows sees each host camera as a remote camera.
WinBoat comes from Nix, as an exception to the native rule for GUI packages. Nacre patches WinBoat and its FreeRDP client through a Nix overlay.
Use Hyprland's window controls to move floating RemoteApp windows.
Drag floating RemoteApp windows between workspaces in Overview.
Use the host input method in standalone RemoteApp windows.
Input continues after the host input method restarts.
Include `unicode:on` in custom `/kbd` arguments to use the host input method.
Each RemoteApp window has the class `winboat.remoteapp.<App>`.
The taskbar can give a RemoteApp the name and icon of an installed application with the same name, such as `microsoft-edge` for `Microsoft Edge`.
Without such an application, the taskbar shows the class as the name and a generic icon.
A desktop entry with that exact `StartupWMClass` sets the name and icon of the RemoteApp.
The entry must be visible, without `NoDisplay`.
If apps fail to open after initial setup, restart Windows from its desktop.
WinBoat manages its Windows data outside Nacre.
Nacre declares only the [guest apps and registry values](#winboat-guest-apps) of a new installation.

To reinstall the Windows guest:

1. Reinstall Windows through WinBoat.
2. Declared apps install themselves. Examine `C:\OEM\nix-config\result.json`.
3. Install each undeclared app inside the virtual machine again.
4. Sign in to each app.
5. At the first Windows desktop, compare the Windows clock with the host clock.
6. If the clocks differ, stop and start WinBoat once.

#### WinBoat guest apps

Set `programs.winboat.enable = true;`.
Declare apps and registry values in `programs.winboat.guest`.
A new Windows installation applies them at its first desktop, before WinBoat reports the installation as complete:

```nix
programs.winboat.guest = {
  apps.example-app = {
    url = "https://example.org/ExampleSetup.exe";
    verify.signer = "Example Corporation";
    arguments = [ "/S" ];
    installed = "%LOCALAPPDATA%\\Example\\Data\\settings.ini";
  };
  registry."HKCU\\Software\\Example".StartMinimized = {
    type = "dword";
    value = 1;
  };
};
```

The provisioner installs the apps in name order, then sets the registry values.
It skips an app whose `installed` path exists.
It downloads each installer over HTTPS. A redirect to a plain HTTP URL fails the app.
It runs the installer only after the file passes `verify`.
Use `sha256` for a URL that holds a version.
Use `signer` for a URL without a version: the file must have a valid Authenticode signature with this signer name.
Each app has time limits: 600 seconds for the download, 1200 seconds for the installer and 120 seconds for the `installed` path.
Each installer runs in its own Windows job.
When an installer fails, the provisioner ends each process of its job before the next app starts.
This applies to a time limit, a failed exit status, a started restart and a missing `installed` path.
The processes of a successful installer keep running, such as the app that it starts.
If a process of a failed job does not end, the later apps do not start.
An app whose `installed` path exists is `present`, also after such a failure.
The registry values apply also when apps fail.
Sign-in to each app stays manual.

Set `installed` to a path that only a complete installation creates.
The launcher of an app can exist after an incomplete installation.
The installer gets the command line of an interactive start: the quoted program path, the declared arguments and one trailing space.
Windows runs each session of the installed user elevated, so an installer always has administrator rights.

Pass the no-restart switch of each installer in `arguments`.
A restart that an installer starts ends the installation before the guest server installs.
Exit status 1641 is a failure for this reason.
Exit status 3010 is a success that needs a restart. Restart Windows from its desktop after the installation.

A `multiString` value cannot hold an empty string, because Windows ends the value there.
Arguments and registry values are public in the Nix store and in the guest.
Keep credentials out of them.

Provisioning runs only during an installation that you start in WinBoat.
An existing guest never changes.
A new entry waits for the next installation.
A removed entry stays installed until you remove it in Windows or reinstall Windows.

The result is in `C:\OEM\nix-config\result.json`, with one status for each entry: `installed`, `present`, `applied` or `failed`.
A failed entry has one of these reasons:

| Reason | Cause |
| --- | --- |
| `download-failed` | The download failed. |
| `download-timeout` | The download exceeded its time limit. |
| `insecure-redirect` | A redirect went to a plain HTTP URL. |
| `hash-mismatch` | The file does not match `sha256`. |
| `signature-invalid` | The file has no valid Authenticode signature. |
| `signer-mismatch` | The signer name is not `signer`. |
| `installer-start-failed` | Windows did not start the installer. |
| `installer-timeout` | The installer exceeded its time limit. |
| `installer-exit` | The installer exited with a failed status, in `exitCode`. |
| `restart-started` | The installer exited with 1641. |
| `installed-missing` | The `installed` path did not appear. |
| `not-started` | An earlier failure stopped the app before it started. |
| `unexpected-error` | An unexpected error occurred. The log holds the message. |
| `registry-failed` | Windows did not set the registry value. |

`processesRemain: true` marks an app whose job processes did not end.
`cleanup: "left"` marks an app whose download stayed, because a running process holds it.
The log names its path. Delete it after that process ends.
`restartNeeded: true` marks exit status 3010.
`C:\OEM\nix-config\provision.log` holds the log.
The exit status is not 0 when an entry failed or when `result.json` could not be saved.
To repeat the entries that are not present, run this in an administrator PowerShell in Windows:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\OEM\nix-config\provision.ps1 -ManifestPath C:\OEM\nix-config\manifest.json -ResultDirectory C:\OEM\nix-config
```

## Noctalia preferences

Nacre projects public Noctalia defaults into the managed home. The `noctalia-config` home module owns this file. A reviewed snapshot in the machine flake overrides the defaults.

Keep reviewed changes in `homes/<user>/noctalia/config.toml` in the machine flake. The usual machine checkout is `~/.config/nacre`. Machine values override matching default keys. Tables merge recursively. Lists replace the default list. Keep credentials and personal data outside the flake.

To begin, track an empty snapshot:

```bash
mkdir -p homes/alice/noctalia && touch homes/alice/noctalia/config.toml
git add homes/alice/noctalia/config.toml
```

Select it in `configuration.nix`:

```nix
users.users.alice.home.workstation.noctalia.preferencesFile = ./homes/alice/noctalia/config.toml;
```

With `preferencesFile = null`, the home uses the bundled defaults. Disable `users.users.alice.modules.noctalia-config.enable` to leave preferences unmanaged. If a writable `config.toml` already exists at the destination, move it aside before you activate the generation.

Select only reviewed preferences. Noctalia storage, includes, hooks and credential fields do not belong in a snapshot. Keep custom policy separate. Configure [theme templates](#themes) for generated colors.

### Capture Noctalia preferences

```bash
nacre noctalia capture --dry-run
nacre noctalia capture
```

Capture does these steps:

1. Exports effective preferences.
2. Filters the sections that Nacre can capture.
3. Keeps values that differ from Nacre's defaults.
4. Validates the merged preferences.
5. Replaces the selected, tracked snapshot atomically if it changed.

Validation warnings stop capture. Capture does not stage, commit or push. Before you commit, examine labels and paths for personal information.

`noctalia-config capture --check` compares live preferences with the merged declaration. It reports changed sections without values. Exit 3 means drift. `nacre checkhealth` runs this comparison for managed preferences, including homes that use defaults alone.

### Deploy Noctalia preferences

```bash
nacre noctalia deploy --dry-run
nacre noctalia deploy
```

Deploy builds and activates the selected home. Then it verifies declared Noctalia values. On Arch, this command does not converge Arch state. Nacre supplies the machine checkout as `--repo` and forwards input overrides.

On NixOS, the home is part of the system generation. Deploy builds the system and switches to it, as `nixos-rebuild switch` does:

- The switch asks for sudo.
- The switch also deploys every other pending change of the checkout. Run `nacre plan` first to list them.
- A failed switch restores the GUI overrides. A system generation that the switch already set stays.
- A successful switch becomes the last switch in `nacre status` and `nacre checkhealth`. This also applies when the verification after it fails.

Conflicting GUI overrides stop deployment. To replace owned overrides deliberately, stop the shell first:

```bash
systemctl --user stop noctalia.service
nacre noctalia deploy --replace-overrides
systemctl --user start noctalia.service
```

Replacement clears only conflicting declared keys. GUI values beside those keys stay. Replacement writes private recovery state before it changes overrides.

### Recover Noctalia preferences

An interrupted replacement leaves receipts and backups under `~/.local/state/nix-config/noctalia-config/`. Keep them. Stop Noctalia, then run:

```bash
nacre noctalia deploy --recover
```

Recovery restores content only if the current state matches the recorded transition. Resolve concurrent edits manually.

## Patched Noctalia

Noctalia 5.8.0 lists every Hyprland client in its taskbar and workspaces.
Nacre applies five patches to its Hyprland backend:

- A taskbar click focuses a window that Hyprland 0.57 names by its stableId instead of its address. Without this patch, a click on such an entry does nothing.
- A client that Hyprland reports as `hidden` adds no taskbar entry and does not occupy its workspace.
- A title change of a window shows in the taskbar without a focus change.
- A floating XWayland client without a foreign toplevel adds no taskbar entry and does not occupy its workspace. This skips X11 menus, input method popups, notification popups and resize edges.
- Without the toplevel mapping, or after a mapping request failed, a floating XWayland client without a title adds no taskbar entry and does not occupy its workspace.
- With a foreign toplevel, an untitled floating XWayland window is a window as each other. A click on its entry focuses it.

Limits:

- Without the toplevel mapping, or after a mapping request failed, an untitled floating XWayland window, such as an untitled dialog, gets no workspace count. Its taskbar entry then comes only from its foreign toplevel. A bar with an output filter drops that entry.
- A managed floating XWayland window shows in the taskbar and counts for its workspace after Hyprland answers the mapping request. This is a short delay.
- Until the first mapping answer after a start, no floating XWayland client shows or counts.
- An unmanaged X11 main window, such as an override-redirect fullscreen game or an unmanaged Wine window, gets no taskbar entry and no workspace count.
- A hidden client, such as a swallowed window, gets no workspace count. A bar with an output filter drops its taskbar entry. Hyprland cannot focus a hidden client, so a click on its entry does nothing.
- Hyprland sends no event when `hidden` changes. The change shows at the next focus change.

`desktop.noctalia.patch` is on by default. Set it to `false` to use the unpatched package.

On Arch, `nacre upgrade system` builds the patched package with `makepkg` after the repository transaction. It runs the upstream tests first.
The build follows the repository package, such as `noctalia 5.8.0-1.1` for `5.8.0-1`.
Then pacman installs it, and the shell restarts.
A failed build or test installs nothing.
A build that does not start puts the repository package back, and the upgrade stops.
The repository upgrade holds `noctalia` while the option is on.
A routine `nacre switch` stops with exit 3 while the declared build is not installed. `nacre plan` lists the build.
When you turn the option off, the next `nacre upgrade system` installs the repository package again.
Without the desktop, it removes the package if Nacre installed it and no other package needs it. Otherwise it restores the repository package. `nacre uninstall` does the same.
To keep a build installed but unmanaged, set `desktop.noctalia.patch = false`. Then run `nacre forget patchedpackage:noctalia` before the next `nacre upgrade system`.
`nacre checkhealth` warns when the installed build differs from the declaration. It also warns when the repository release moved on. Then adopt a Nacre that follows the new release, or turn the option off.
It also warns when the repository holds an older release than the build follows, as after an archive date that lags. Then run `nacre upgrade system` again when the repository has that release.
A build that no longer starts after a library upgrade is rebuilt by the next `nacre upgrade system`.

Nacre pins the Noctalia source of the version that the patches target.
On NixOS, the Noctalia package of the overlay builds the patched source with the nixpkgs recipe.
Evaluation fails when `nixpkgs-unstable` has a newer Noctalia than the patches target.

## Noctalia encrypted storage

The Noctalia file storage key lives outside Git and the store, at `~/.local/share/noctalia/file-key-v1/master-key`. Activation generates a missing key. Encrypted data that you restore without its original key is unreadable. Back up the key and the data together, as [Backup](install.md#backup) describes.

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

To use another published source, add it as a machine flake input. Set `sources.hyprland` to that input.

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
  hyprlandPath = "/home/alice/src/nacre/modules/hyprland/config";
};
```

Home Manager links the Neovim worktree directly. For Hyprland, it links top-level source entries into a regular config directory. Point `hyprlandPath` at a checkout with Nacre's bundled layout. For Nacre development, use the checkout's `modules/hyprland/config` directory. Edit `hyprland.lua` in the checkout. The deployed entry point loads it through `hyprland-source.lua`.

Keep `noctalia.lua` and `noctalia.conf` in the runtime directory. Home Manager excludes these two names from published sources.

`skillsPath` links the `abnertu` agent skills to a local checkout. The [AI guide](ai.md#develop-the-abnertu-skills-in-place) describes it.

`links` links other home files to local paths. Each key is a path relative to the home directory:

```nix
users.users.alice.development.links = {
  ".p10k.zsh" = "/home/alice/src/nacre/files/home/.p10k.zsh";
  ".config/ghostty" = "/home/alice/src/dotfiles/ghostty";
};
```

A link replaces the declared source of its target, or adds the target. Use it for files that Nacre or the machine flake declares, and for new files. Evaluation rejects these links:

- A key that overlaps `.config/nvim`, `.config/hypr`, `.claude/skills` or `.agents/skills`. Use the feature's own path for these.
- A directory that holds another declared home file.
- A file that the machine declares with `home.file` under an XDG directory, such as `home.file.".config/x"`. Declare it with `xdg.configFile` instead.

Activation stops when the source of a link is missing. `nacre checkhealth` counts the active development links and warns about each missing source.

Hyprland watches Lua modules loaded by its configuration. Use `hyprctl reload` if your editor replaces a file without triggering a reload. Set the development path to `null` to restore the published or bundled source.

## Hyprland configuration

Nacre validates the bundled configuration with Hyprland 0.57 on Arch and NixOS. Find its entry point at [hyprland.lua](../modules/hyprland/config/hyprland.lua).

| Change | Directory under `modules/hyprland/config` |
| --- | --- |
| Bindings and gestures | `lua/hyprconf/input/` |
| Compositor appearance and rules | `lua/hyprconf/compositor/` |
| Startup, environment and monitors | `lua/hyprconf/session/` |
| Desktop helper commands | `lua/hyprconf/commands/` |
| Helper settings and menu entries | `lua/hyprconf/settings/` |
| Animation and monitor presets | `profiles/` |

Set wallpaper, bars and widgets in [Noctalia preferences](#noctalia-preferences).
