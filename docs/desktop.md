# Desktop

tty1 logs the deployment user in and starts Hyprland through UWSM. The session starts [locked](#session-lock). The platform provides native graphical binaries: Arch packages or the NixOS system. See [NixOS](nixos.md) for the NixOS differences. Home Manager supplies configuration and user services. Each application has one startup owner. Activation starts new units, restarts changed units and stops removed units. Unchanged services continue to run.

Noctalia owns the StatusNotifier watcher. Tray applications wait for it. Vicinae accepts a late watcher. Vesktop has its flags for compatibility and for the [keyring](#keyring) in its service and in `~/.config/vesktop-flags.conf`. Only the Arch launcher reads that file. Sunshine captures through Wayland `wlr`. The overview configuration deploys with the `graphical-session` switch while `desktop.overview.enable` is true.

## Session lock

The desktop session starts locked. hyprlock asks for the password of the deployment user. Until then, no key binding works and the desktop stays hidden. Sunshine and SSH run already, so you can restart the machine from a distance:

1. Restart the machine.
2. Connect with Moonlight.
3. Type the password on the lock screen.

A new session asks for the password again, also after a compositor crash. An account without a password starts unlocked. The lock needs a local account; for an account from LDAP or sssd, set `desktop.sessionLock.enable = false;`.

A wrong password never locks the account. The lock does not protect against a person who edits the boot entry or starts another system.

```nix
desktop.sessionLock = {
  idleTimeout = 600;
  appearance = {
    colors.accent = "9ece6a";
    clockFormat = "%-I:%M %p";
    show.system = false;
  };
};
```

- `enable` is `true` by default. Set it to `false` to start an open session. Then restart the session, because the running one still refers to the removed lock. Do the same after `forma uninstall`.
- `idleTimeout` also locks after that number of seconds without input. The default is `null`, which never locks an idle session.
- `appearance.followTheme` takes the colors from the current Noctalia theme. A theme change shows at the next lock. The warning color, which also marks Caps Lock, stays the same.
- `appearance` sets the colors, the wallpaper, the clock and the status lines. A color that you set wins over the theme. The text uses `desktop.fonts.interface`.
- `appearance.show.remote` shows a connected Moonlight client. If you changed the port in Sunshine, set `programs.sunshine.port` to the same number.
- `configFile` replaces the whole look with your own hyprlock configuration. Use absolute paths in it. Forma still sets the PAM service.

The [option reference](reference/options.md) lists each option.

If hyprlock fails, the session stays locked and hyprlock starts again each second. `journalctl -t session-lock` shows the reason. Repair the lock over SSH. The next try uses the repair, so no restart is necessary.

If hyprlock cannot run at all, start one session without the lock over SSH:

```bash
mkdir -p ~/.local/state/nix-config
touch ~/.local/state/nix-config/session-lock-skip
uwsm stop
```

`uwsm stop` ends the running session. The next session starts unlocked and shows a notice. The session after it is locked again.

While the compositor itself cannot start, tty1 tries again each 2 seconds and shows no shell. Log in on tty2 or over SSH.

## Workspace overview

SUPER + A opens and closes the overview of all workspaces and their windows. `desktop.overview.layout` chooses between two layouts:

- `grid`, the default, shows each workspace in a cell.
- `list` shows the workspaces one above the other, and the picked one large beside them.

![The grid: five workspaces with their windows, a free one, and the key hints](assets/overview.png)

Arrows move a pick, and the workspace on the screen stays. In both layouts:

| Act | Result |
| --- | --- |
| Enter | Goes to the picked window or workspace |
| Escape | Clears the search text, then closes the overview |
| Letters | Pick the first window whose class or title holds the text |
| Tab, Shift + Tab | Walk the windows by last use. Windows that ask for attention come first |
| Shift + a number key | Moves the picked window to that workspace |
| Click | Goes to the window or the workspace. A click beside them closes the overview |
| Middle click | Closes the window |
| Drag | Moves the window to another workspace |
| Wheel over a cell or the large workspace | Shows the next columns of a scrolling workspace |

The other keys depend on the layout:

| Keys | `grid` | `list` |
| --- | --- | --- |
| Arrows | Pick the next workspace | Up and Down pick a workspace, Left and Right a window |
| Alt + Left, Right | Pick a column | |
| Shift + arrows | Move the picked window to the next workspace | Up and Down move it |

A red dot marks a window that asks for attention, and its workspace. The opening of a window alone gives no dot. A frame marks the part of a scrolling workspace that is on the screen. A number at each side counts the columns that are not shown.

The colors follow Noctalia, also in the [assistant](#assistant). Noctalia writes them to `~/.local/state/nix-config/overview-theme.json` at each change of the theme. The overview also takes the corner radius, the border width and the scale of the interface from Noctalia.

Limits:

- After a change of only the radius, the border or the scale, the overview waits for the next change of the theme. A restart of `quickshell-overview.service` also applies it.
- A restart of the unit loses the attention marks.
- A dropped window goes to the right end of a scrolling workspace.
- The overview opens on the monitor with the focus. It shows the workspaces of all monitors.
- A window that is off the screen can show its icon or its class instead of a picture.
- A floating XWayland window without a foreign toplevel does not show. This skips X11 menus and the resize edges of RemoteApp windows.

To open the overview from a script:

```bash
hyprctl dispatch 'hl.dsp.global("nix-config:overview")'
```

## Assistant

SUPER + C opens and closes a panel for questions to [Premura](https://github.com/abnertu/premura). Premura answers in the panel and can use its tools. The panel is off by default.

![The panel: a question, the tool that ran, and the reply](assets/assistant.png)

```nix
desktop.assistant.enable = true;
```

`desktop.assistant.socket` names the Unix socket of Premura. The Premura module for Forma sets it when its transport `local` is on. Without a socket, the configuration does not evaluate.

`desktop.assistant.language` sets the language of the panel and of the tooltip in the bar: `"en"` or `"zh-TW"`. Texts that Premura sends, such as replies, names of tools and its errors, stay as they are. This guide names the English texts.

| Key | Result |
| --- | --- |
| Enter | Sends the question. During a turn, the text stays in the field |
| Shift + Enter | Makes a new line |
| Escape | Cancels the open turn. Without one, or after the cancel, closes the panel |
| Tab, Shift + Tab | Walk the text field and the buttons |
| Enter or Space on a button | Presses the button |
| Page Up, Page Down | Scroll the conversation |
| Page Up, Page Down, Home, End, arrows | Scroll the arguments while a request for approval is open |

- While Premura works, a moving sign stands below the last message. Beside it are the status and the time: `Thinks`, the tool that runs, or `Cancels`.
- A turn goes on while the panel is closed. Open the panel to read the reply.
- Some tools need your approval. The panel then shows the name of the tool and all of its arguments. `Allow once` runs the tool one time. `Reject` ends the turn. The buttons do nothing for the first 0.7 seconds, so a click for something else decides nothing. When the arguments do not fit, `Allow once` needs a look at their end first. Without an answer, the turn ends at the time limit of Premura, and the tool does not run.
- The panel shows characters that are hidden, that look like a space, or that turn the order of the text around, as codes such as `\u202e` in an approval.
- When Premura asks a question, your next text is the answer. `Drop it` ends that question.
- A reply shows no image and no HTML. A link opens with a click, and only for `http` and `https`. The last line of the panel shows the address while the pointer is on the link.
- After a lost connection, the panel shows an error for the open turn and does not send the question again. Completed actions stay. The next question connects again and starts a new conversation.

### Speech

With speech on, hold SUPER + V, speak, and release the key. Your words show in the panel and go to Premura as a question. Speech is off by default.

```nix
desktop.assistant.voice.input.enable = true;
```

No speech model is part of Forma yet. Until then, the key opens the panel and shows `Speech has no model yet`, and the microphone stays closed.

- The press opens the microphone, and the release closes it. The panel shows `Microphone on` in that time.
- Without a release, the microphone closes after 28 seconds. If the speech program hangs, it closes after 31 seconds.
- A lock of the session closes the microphone and drops your words. Words that you released before the lock still go to Premura. While the session is locked, the microphone stays closed. Hyprland tells the program of each lock. Without that answer, the microphone stays closed too.
- A closed panel opens at the press. It stays open after the release.
- Hold the key for more than 0.3 seconds. A shorter press sends nothing.
- Escape drops your words. So does a panel that closes while you speak.
- Your words go into the text field, and Enter sends them, in these cases: the field holds a text, the input method composes one, the panel is closed, a turn is open, or you did not end the recording yourself.
- During a turn, or while a request waits for your approval, the key opens no microphone. A request that comes while you speak closes it. Speech never approves a request.

A cloud moves with your voice, and slowly while the assistant thinks. It takes the place of the moving sign in that turn. The graphics card draws it in a second process, which ends with the cloud. That process needs about 150 MiB of memory and 22 MiB of graphics memory. To draw a simpler cloud on the processor, set `desktop.assistant.voice.gpu = false;`.

The speech program runs on this machine, on the processor:

- `assistant-speech.socket` starts it at the press. It ends five minutes after the last use and then holds no memory.
- It has no network, and it can write no file. The sound stays in its memory, outside swap and core dumps. Its log holds times and error codes, but not your words.
- Premura stores your words as it stores a typed question.
- It writes Chinese in Traditional characters.
- It takes about 750 MiB in the Nix store, without a model.
- Each program of your account can connect to the socket and record, as it can with `pw-record`.

Noctalia shows each open microphone in its privacy widget, also for other programs. Forma does not place the widget. Add it in the settings of Noctalia, or in the [snapshot](#noctalia-preferences), and put `privacy` in a list of the bar:

```toml
[widget.privacy]
type = "privacy"
hide_inactive = true
```

`journalctl --user -u assistant-speech.service` shows the errors of speech. To remove speech, set the option to `false`. SUPER + V then does nothing.

### Bar button

To open the panel from the bar, add the widget `forma/assistant:button` in the settings of Noctalia, or in the [snapshot](#noctalia-preferences). Forma does not place it.

```toml
[widget.assistant]
type = "forma/assistant:button"
```

The button shows a dot, in the primary color of the theme, while a request for approval waits behind a closed panel. Open the panel to answer. The sparkles of the button move while Premura works behind a closed panel. The button returns to normal when the panel opens, or when the turn ends. If the panel crashes, this takes up to three seconds. Forma sends no notification for a request or for a reply.

To remove the panel, first take this widget out of the snapshot, because `forma noctalia deploy` refuses a widget without its plugin. Then set `desktop.assistant.enable = false;`. SUPER + C then does nothing.

### Limits

- Premura identifies the account, not the panel. Each program of your account can connect to the socket, ask questions and approve tools.
- The panel cuts a reply at 50000 characters and says so.
- The panel keeps the last 200 messages. A restart of `quickshell-assistant.service` or of Premura starts a new conversation.
- The panel uses the software renderer of Qt Quick, which needs no graphics memory.
- If you changed the plugins in the settings of Noctalia before, its own list of enabled plugins wins. Then run `noctalia msg plugins enable forma/assistant` once.

The panel speaks a subset of version 1 of the [Agent Client Protocol](https://agentclientprotocol.com/) in JSON lines on the socket: `initialize`, `session/new`, `session/prompt`, `session/update`, `session/request_permission`, `session/cancel` and `$/cancel_request`. It offers no file access and no terminal. Two keys in `_meta` are extensions: `premura/timeoutSeconds` is the time limit of an approval, and `premura/awaitsInput` marks a question to you.

`journalctl --user -u quickshell-assistant.service` shows the errors of the panel.

## Taskbar and workspaces

Forma installs a Noctalia plugin with two widgets for the bar: `forma/taskbar:taskbar` and `forma/taskbar:workspaces`. Both show only windows that you can reach. They leave out hidden windows, X11 menus, notification popups and the resize edges of RemoteApp windows. Forma does not place the widgets, because the bar layout is yours.

Run `forma switch` first. `forma noctalia deploy` and `forma noctalia capture` refuse a widget whose plugin is not installed.

Add the widgets to the bar in the settings of Noctalia, or in the [snapshot](#noctalia-preferences):

```toml
[widget.windows]
type = "forma/taskbar:taskbar"

[widget.spaces]
type = "forma/taskbar:workspaces"

[plugin_settings."forma/taskbar"]
pinned = ["zen", "com.mitchellh.ghostty", "thunar"]
```

Then put `windows` and `spaces` into a list of the bar. A capture takes the widgets and the pins into the snapshot. It takes the settings of no other plugin.

| Act | Result |
| --- | --- |
| Click on a window | Goes to the window |
| Click on a pin without a window | Starts the application |
| Middle click on a window | Closes the window |
| Right click on a window | Opens a menu: float, fullscreen, move to workspace 1 to 5, close |
| Wheel over the taskbar | Goes to the next window |
| Click on a workspace, or the wheel over the workspaces | Goes to the workspace |

A window that asks for attention shows in the error color, and its workspace too.

`pinned` takes the ids of desktop entries. A window belongs to a pin when its class is the same as the id. Each window has an entry of its own, also when its application is pinned. A pinned application shows neither its pin nor its window while the window is on another monitor, or on another workspace with `active_workspace_only`.

Many windows make the titles shorter, and then the titles go away. After that, a number such as `+12` stands for the windows without room. The focused window always shows.

Limits:

- The widgets need Hyprland and a horizontal bar.
- An unmanaged X11 main window, such as an override-redirect fullscreen game, does not show.
- Hyprland sends no event when a window becomes hidden. The change shows at the next event.
- A deployment that changes the plugin restarts Noctalia.
- If the widgets stay empty, `journalctl --user -u noctalia.service -g 'scene helper'` shows the reason.
- If you changed the plugins in the settings of Noctalia before, its own list of enabled plugins wins. Then run `noctalia msg plugins enable forma/taskbar` once.

To remove the plugin, first take its widgets and its settings out of the snapshot, because `forma noctalia deploy` refuses a widget without its plugin. Then set `desktop.taskbar.enable = false;`.

## Keyring

gnome-keyring keeps the secrets of the applications and the Git credentials. The password that opens the session lock also opens the keyring. The first unlock creates it. When you change your password with `passwd`, the keyring takes the new password too.

- After a restart of the machine, no program can read a secret until you unlock the session. Git over HTTPS has no credentials in that time.
- A new session without a restart of the machine keeps the keyring open.
- After the first deployment, restart the machine and unlock the session before you sign in anywhere. A program that asks earlier offers to create a keyring. Close that dialog, because a keyring with another password stays locked.
- A program that asks for a secret before the unlock leaves a dialog open. Vesktop waits for the unlock. Add other autostart programs to `desktop.sessionLock.waitingUnits`:

  ```nix
  desktop.sessionLock.waitingUnits = [ "app-nm\\x2dapplet@autostart.service" ];
  ```

- Without the session lock, nothing opens the keyring. The first program that needs a secret then asks for the password at each start.
- Remmina, pgAdmin and the NetworkManager applet can save passwords in the keyring.
- To use another Secret Service, such as KeePassXC, set `services.gnomeKeyring.enable = false;`.

`forma checkhealth` reports a locked keyring and another Secret Service. If the keyring has an old password, install Seahorse and change the password of the `Login` keyring to your login password. If you do not know the old password, its secrets are lost. Then move `~/.local/share/keyrings` away and restart the session.

### Cifra

[Cifra](https://github.com/abnertu/cifra) can serve the secrets in place of gnome-keyring:

```nix
services.cifra.enable = true;
services.gnomeKeyring.enable = false;
```

The present release of Cifra refuses the session of a user, so this configuration does not evaluate yet.

- The provider changes with the next start of the machine. Restart the machine after you change the provider.
- Cifra needs the [session lock](#session-lock), because only the password of the lock opens its keyring.
- Only the deployment user gets Cifra. For another user, `passwd` works, and prints a message about the keyring that this user can ignore.
- Cifra starts with an empty keyring. Its guide tells how to [import and export secrets](https://github.com/abnertu/cifra/blob/main/docs/move-passwords.md).
- The package `gnome-keyring` can stay installed on Arch. Forma keeps its daemon from starting.

`cifra status` shows the state of the keyring, and `forma checkhealth` reports a state that needs you. If the status shows `stale password`, run `cifra repair-password`.

### Patched gnome-keyring

gnome-keyring can abort when a program calls it for the first time. The keyring then stays locked until you lock and unlock the session. Until upstream fixes this, Forma has a patch, which is off by default:

```nix
services.gnomeKeyring.patch = true;
```

On Arch, `forma upgrade system` compiles the package, as it does for [the patched Noctalia](#patched-noctalia). These points differ:

- The running keyring stays open, and the patched one starts with the next session. Log out and in, or restart the machine.
- The package follows Arch through the daily update of Forma. To get a new release, run `forma upgrade self`, then `forma upgrade system`.
- A direct `pacman -Syu` can install a newer package of Arch over it. `forma switch` then stops. Run `forma upgrade self` and `forma upgrade system`, or turn the option off.

### Git credentials

[`programs.git.credentialStore`](reference/options.md#programsgitcredentialstore) selects where Git Credential Manager keeps the credentials of Git over HTTPS. The reference states its default.

| Value | Store |
| --- | --- |
| `secret-service` | The [keyring](#keyring) of the deployment user |
| `pass` | Pass, encrypted with GPG |
| `none` | Forma writes no credential setting |

The option applies to accounts with the `dev` profile. Other accounts than the deployment user use Pass or nothing, because nothing opens their keyring. Your own Git settings win. A helper in `~/.gitconfig` runs in addition; set the option to `none` to use only that helper.

A new store starts empty, so sign in once for each host. Set `programs.pass.enable = true;` to install Pass. Forma never changes `~/.password-store` or `~/.gnupg`.

## Zen Browser and Bitwarden

Zen Browser installs the Bitwarden extension at its next start, for each account and profile. Forma writes a policy for this and never reads the vault. A Bitwarden extension that you installed yourself stays.

- To leave Bitwarden to yourself, set `programs.bitwarden.enable = false;`. An installed extension stays until you remove it in the browser.
- To add policies, set `programs.zenBrowser.policies`. `about:policies` in the browser shows the active policies.
- Forma owns `/etc/zen/policies/policies.json`. If you have this file, move its policies to the option.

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

Vesktop writes its own settings. Forma seeds a writable default for each missing JSON file. Existing settings stay intact during activation. Use Vesktop to change its preferences.

Set `programs.sunshine.desktopOnly = true;` to offer only Desktop to Moonlight.
Sunshine keeps its native configuration, credentials, and paired devices.
Remove this setting to return to Sunshine's own application list.

## Fonts

Two options set the fonts of the interface:

```nix
desktop.fonts.interface = "Inter";
desktop.fonts.chinese = "Noto Sans TC";
```

These values are the defaults while `inter-font` and `noto-fonts-tc-vf` are installed. For another font, install its package. Then set the option to the name of the font family. Set an option to `null` to write no rule.

- Programs and web pages that ask for `sans-serif`, or for a font that is not installed, use the interface font.
- Chinese text uses the Chinese font. In text that a program tags as Traditional Chinese, Latin letters use it too.
- Text that a program tags as Simplified Chinese, Japanese or Korean keeps its font.
- Qt programs use the interface font, or the Chinese font while `interface` is `null`.
- GTK programs keep Adwaita Sans, which is based on Inter. Ghostty and Noctalia have their own font settings.
- A font that `~/.config/fontconfig/fonts.conf` prefers comes first.

On Arch, the rules are `55-nix-config-interface.conf` and `64-nix-config-chinese.conf` in `/etc/fonts/conf.d/`. To replace a rule, set `text` of its `environment.etc` entry to another fontconfig file.

A running program changes its font after a restart.

## Windows applications

Set `programs.wine.enable = true;` in the machine configuration to include Wine and Winetricks.
On Arch, run `forma upgrade system` to install them.
On NixOS, run `forma switch` to install them.

### WinBoat

Enable the desktop, KVM, and Podman before you set `programs.winboat.enable = true;`.
On Arch, run `forma upgrade system` if you also enabled the desktop, KVM, or Podman.
Otherwise, run `forma switch`.
Home Manager installs WinBoat into every home, on Arch and on NixOS, because a Nix overlay patches it.
Open WinBoat from the application menu.
Select Podman in the [WinBoat setup](https://www.winboat.app/).
Keep USB passthrough disabled with Podman.
Choose a new directory for Windows data.
Install Windows through WinBoat.
Setup uses the Windows equivalent of the host time zone when a mapping exists.
WinBoat updates the guest server once after a Forma WinBoat update.
The guest server makes Windows read its virtual clock as UTC.
It also gives each RemoteApp session the host time zone.
The setting takes effect at the next Windows start.
After that update, stop and start WinBoat once to correct an existing guest's clock.
A new installation takes the time from the host itself.
Install each undeclared Windows app inside the virtual machine.
Start installed apps from WinBoat.
WinBoat uses its bundled FreeRDP client to show Windows apps in Hyprland.
Windows has one session, so each further app opens in the client of the first app. The open windows stay on their workspaces.
These launches start a new client, which ends the earlier one. Windows that stay open then move to the current workspace:

- `Windows Desktop`, and the first app after it.
- The first app after a restart of WinBoat or a change of its FreeRDP settings.
- An app whose program path and arguments together exceed about 1000 bytes.
- An app that the client does not accept within 5 seconds, or within 60 seconds of the start of the client.

If an app does not appear although Windows runs, start `Windows Desktop`, which forces a new connection.
While an app is open, Windows then asks whether to disconnect another user. `Yes` disconnects the open apps.
The next app then starts a new client.
The client redirects host cameras to Windows through RDP, because Podman has no USB passthrough.
Windows sees each host camera as a remote camera.
WinBoat comes from Nix, as an exception to the native rule for GUI packages. Forma patches WinBoat and its FreeRDP client through a Nix overlay.
Use Hyprland's window controls to move floating RemoteApp windows.
Drag floating RemoteApp windows between workspaces in the [workspace overview](#workspace-overview).
A move to another workspace also moves the resize edges of a RemoteApp window.
On a special or hidden workspace, a change of its position or size sends the edges to the shown normal workspace until the next move.
Use the host input method in standalone RemoteApp windows.
Input continues after the host input method restarts.
Include `unicode:on` in custom `/kbd` arguments to use the host input method.
Each RemoteApp window has the class `winboat.remoteapp.<App>`.
`<App>` is the app that started the client. The windows of each later app in that client have the same class.
The taskbar can give a RemoteApp the name and icon of an installed application with the same name, such as `microsoft-edge` for `Microsoft Edge`.
Without such an application, the taskbar shows the class as the name and a generic icon.
A desktop entry with that exact `StartupWMClass` sets the name and icon of the RemoteApp.
The entry must be visible, without `NoDisplay`.
If apps fail to open after initial setup, restart Windows from its desktop.
The container mounts its setup script from `~/.local/share/nix-config/winboat/answer.sh`, which Forma manages.
Without `programs.winboat.enable`, Forma removes this file, and the container cannot start.
WinBoat manages its Windows data outside Forma.
Forma declares only the [guest apps and registry values](#winboat-guest-apps) of a new installation.

To reinstall the Windows guest:

1. Reinstall Windows through WinBoat.
2. Declared apps install themselves. Examine `C:\OEM\nix-config\result.json`.
3. Install each undeclared app inside the virtual machine again.
4. Sign in to each app.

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

The provisioner first sets the Windows clock from the host, with a time limit of 60 seconds.
Then it installs the apps in name order and sets the registry values.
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
Each argument with a space gets quotes, except the directory argument of NSIS.
To set the directory of an NSIS installer, declare `/D=` and the path as the last argument, without quotes:

```nix
arguments = [
  "/S"
  "/D=C:\\Program Files\\Example"
];
```

The command line then ends with the path. The build fails when another argument follows `/D=`.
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

The `warnings` list holds problems that fail no entry:

| Warning | Cause |
| --- | --- |
| `time-sync-failed` | Windows did not set its clock, or the clock still differs from the host by 5 seconds or more. |
| `time-sync-timeout` | The clock was not set within the time limit. |
| `host-report-failed` | Windows did not copy the result to the host. |

After a clock warning, compare the Windows clock with the host clock.
If the clocks differ, stop and start WinBoat once.

`processesRemain: true` marks an app whose job processes did not end.
`cleanup: "left"` marks an app whose download stayed, because a running process holds it.
The log names its path. Delete it after that process ends.
`restartNeeded: true` marks exit status 3010.
`C:\OEM\nix-config\provision.log` holds the log.

When Windows can open the shared home directory, the provisioner copies the result to the host.
The copy is `~/.local/state/nix-config/winboat/result.json`.
Forma gives the directory mode 0700, so other host accounts cannot open it.
The provisioner removes the copy when it starts, and writes a new copy when it ends.
The copy then stays, also after you remove the guest.
`forma checkhealth` shows the date of the copy and reports these problems from it:

- An app or a registry value with the status `failed`.
- A manifest that the provisioner refused.
- A clock warning.
- A copy that `forma checkhealth` refused, because its form is unexpected. Each program in the guest can write the copy.
- A copy in a directory that other accounts can write. Run `forma switch` to correct the mode.

It names only the apps and registry values that the installed WinBoat declares. It counts the others.
It also names each app and registry value that you declared after the installation, which is no problem.
Without WinBoat, it does not read the copy.
To clear a report, repeat the failed entries, reinstall Windows or delete the copy.

The exit status is not 0 when an entry failed or when `result.json` could not be saved.
To repeat the entries that are not present, run this in an administrator PowerShell in Windows:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\OEM\nix-config\provision.ps1 -ManifestPath C:\OEM\nix-config\manifest.json -ResultDirectory C:\OEM\nix-config
```

## Noctalia preferences

Forma projects public Noctalia defaults into the managed home. The `noctalia-config` home module owns this file. A reviewed snapshot in the machine flake overrides the defaults.

Keep reviewed changes in `homes/<user>/noctalia/config.toml` in the machine flake. The usual machine checkout is `~/.config/forma`. Machine values override matching default keys. Tables merge recursively. Lists replace the default list. Keep credentials and personal data outside the flake.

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
forma noctalia capture --dry-run
forma noctalia capture
```

Capture does these steps:

1. Exports effective preferences.
2. Filters the sections that Forma can capture.
3. Keeps values that differ from Forma's defaults.
4. Validates the merged preferences.
5. Replaces the selected, tracked snapshot atomically if it changed.

Validation warnings stop capture. Capture does not stage, commit or push. Before you commit, examine labels and paths for personal information.

`noctalia-config capture --check` compares live preferences with the merged declaration. It reports changed sections without values. Exit 3 means drift. Capture and the comparison leave out the two paths of the theme template of the session lock, because Forma declares them. Its colors follow the wallpaper without a warning. Each other change of the theme still counts, such as another palette or a disabled template. `forma checkhealth` runs this comparison for managed preferences, including homes that use defaults alone.

### Deploy Noctalia preferences

```bash
forma noctalia deploy --dry-run
forma noctalia deploy
```

Deploy builds and activates the selected home. Then it verifies declared Noctalia values. On Arch, this command changes no Arch state. Forma supplies the machine checkout as `--repo` and forwards input overrides.

On NixOS, the home is part of the system generation. Deploy builds the system and switches to it, as `nixos-rebuild switch` does:

- The switch asks for sudo.
- The switch also deploys every other pending change of the checkout. Run `forma plan` first to list them.
- A failed switch restores the GUI overrides. A system generation that the switch already set stays.
- A successful switch becomes the last switch in `forma status` and `forma checkhealth`. This also applies when the verification after it fails.

Conflicting GUI overrides stop deployment. To replace owned overrides deliberately, stop the shell first:

```bash
systemctl --user stop noctalia.service
forma noctalia deploy --replace-overrides
systemctl --user start noctalia.service
```

Replacement clears only conflicting declared keys. GUI values beside those keys stay. Replacement writes private recovery state before it changes overrides.

### Recover Noctalia preferences

An interrupted replacement leaves receipts and backups under `~/.local/state/nix-config/noctalia-config/`. Keep them. Stop Noctalia, then run:

```bash
forma noctalia deploy --recover
```

Recovery restores content only if the current state matches the recorded transition. Resolve concurrent edits manually.

## Patched Noctalia

Upstream Noctalia lists every Hyprland client in its taskbar and workspaces.
The Noctalia of Forma behaves as follows:

- A taskbar click focuses a window that Hyprland names by its stableId instead of its address.
- A client that Hyprland reports as `hidden` adds no taskbar entry and does not occupy its workspace.
- A title change of a window shows in the taskbar without a focus change.
- A floating XWayland client without a foreign toplevel adds no taskbar entry and does not occupy its workspace. This skips X11 menus, input method popups, notification popups and resize edges.
- A floating XWayland client without a title can lack the toplevel mapping, or its mapping request can fail. Then it adds no taskbar entry and does not occupy its workspace.
- With a foreign toplevel, an untitled floating XWayland window is a window as each other. A click on its entry focuses it.

Limits:

- Without the toplevel mapping, or after a mapping request failed, an untitled floating XWayland window, such as an untitled dialog, gets no workspace count. Its taskbar entry then comes only from its foreign toplevel. A bar with an output filter drops that entry.
- A managed floating XWayland window shows in the taskbar and counts for its workspace after Hyprland answers the mapping request. This is a short delay.
- Until the first mapping answer after a start, no floating XWayland client shows or counts.
- An unmanaged X11 main window, such as an override-redirect fullscreen game or an unmanaged Wine window, gets no taskbar entry and no workspace count.
- A hidden client, such as a swallowed window, gets no workspace count. A bar with an output filter drops its taskbar entry. Hyprland cannot focus a hidden client, so a click on its entry does nothing.
- Hyprland sends no event when `hidden` changes. The change shows at the next focus change.

`desktop.noctalia.patch` is on by default. Set it to `false` to use the unpatched package.

On Arch, `forma upgrade system` builds the patched package with `makepkg` after the repository transaction. It runs the upstream tests first.
In the release test of v0.30.0, a first deployment with this build took 1593 s on a virtual machine with four CPUs.
The build follows the repository package: it adds a revision, such as `5.8.0-1.1` for `5.8.0-1`.
Then pacman installs it, and the shell restarts.
A failed build or test installs nothing.
A build that does not start puts the repository package back, and the upgrade stops.
The repository upgrade holds `noctalia` while the option is on.
A routine `forma switch` stops with exit 3 while the declared build is not installed. `forma plan` lists the build.
When you turn the option off, the next `forma upgrade system` installs the repository package again.
Without the desktop, it removes the package if Forma installed it and no other package needs it. Otherwise it restores the repository package. `forma uninstall` does the same.
To keep a build installed but unmanaged, set `desktop.noctalia.patch = false`. Then run `forma forget patchedpackage:noctalia` before the next `forma upgrade system`.
`forma checkhealth` warns when the installed build differs from the declaration. It also warns when the repository release moved on. Then adopt a Forma that follows the new release, or turn the option off.
It also warns when the repository holds an older release than the build follows, as after an archive date that lags. Then run `forma upgrade system` again when the repository has that release.
A build that no longer starts after a library upgrade is rebuilt by the next `forma upgrade system`.

Forma pins the Noctalia source of the version that the patches target.
On NixOS, the Noctalia package of the overlay builds the patched source with the nixpkgs recipe.
The pin can be older than the Noctalia of `nixpkgs-unstable`, until the patches fit the newer release.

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

Home Manager projects Forma’s bundled Hyprland configuration into `~/.config/hypr`. It projects the pinned `nvim-config` input into `~/.config/nvim`. Projection does not overwrite a Git worktree or a backup directory.

To use another published source, add it as a machine flake input. Set `sources.hyprland` to that input.

```nix
outputs = { forma, ... }@inputs: forma.lib.mkFlake {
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
  hyprlandPath = "/home/alice/src/forma/modules/hyprland/config";
};
```

Home Manager links the Neovim worktree directly. For Hyprland, it links top-level source entries into a regular config directory. Point `hyprlandPath` at a checkout with Forma's bundled layout. For Forma development, use the checkout's `modules/hyprland/config` directory. Edit `hyprland.lua` in the checkout. The deployed entry point loads it through `hyprland-source.lua`.

Keep `noctalia.lua` and `noctalia.conf` in the runtime directory. Home Manager excludes these two names from published sources.

`skillsPath` links the `abnertu` agent skills to a local checkout. The [AI guide](ai.md#develop-the-abnertu-skills-in-place) describes it.

`links` links other home files to local paths. Each key is a path relative to the home directory:

```nix
users.users.alice.development.links = {
  ".p10k.zsh" = "/home/alice/src/forma/files/home/.p10k.zsh";
  ".config/ghostty" = "/home/alice/src/dotfiles/ghostty";
};
```

A link replaces the declared source of its target, or adds the target. Use it for files that Forma or the machine flake declares, and for new files. Evaluation rejects these links:

- A key that overlaps `.config/nvim`, `.config/hypr`, `.claude/skills` or `.agents/skills`. Use the feature's own path for these.
- A directory that holds another declared home file.
- A file that the machine declares with `home.file` under an XDG directory, such as `home.file.".config/x"`. Declare it with `xdg.configFile` instead.

Activation stops when the source of a link is missing. `forma checkhealth` counts the active development links and warns about each missing source.

Hyprland watches Lua modules loaded by its configuration. Use `hyprctl reload` if your editor replaces a file without triggering a reload. Set the development path to `null` to restore the published or bundled source.

## Hyprland configuration

Forma validates the bundled configuration with Hyprland 0.57 on Arch and NixOS. Find its entry point at [hyprland.lua](../modules/hyprland/config/hyprland.lua).

| Change | Directory under `modules/hyprland/config` |
| --- | --- |
| Bindings and gestures | `lua/hyprconf/input/` |
| Compositor appearance and rules | `lua/hyprconf/compositor/` |
| Startup, environment and monitors | `lua/hyprconf/session/` |
| Desktop helper commands | `lua/hyprconf/commands/` |
| Helper settings and menu entries | `lua/hyprconf/settings/` |
| Animation and monitor presets | `profiles/` |

Set wallpaper, bars and widgets in [Noctalia preferences](#noctalia-preferences).
