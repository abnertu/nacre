# Option reference

Generated from the option declarations by `just docs`. Do not edit it.
Set these options in the machine's `configuration.nix`.

## `arch`

### `arch.aurLock`

The lock file of the AUR packages, which `forma upgrade aur` writes: the AUR commit
that `forma upgrade system` builds for each package. A path that does not exist reads
as an empty lock. An AUR package without an entry is not installed or upgraded.

- Type: `null or absolute path`
- Default: `null`
- Example: `./aur.lock`

### `arch.extensions`

Optional privileged adapters from features or machine flakes.
arch-switch runs the preflight, plan and converge phases of ready adapters.
Only adapters that set `purge` run a purge phase.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `arch.extensions.<name>.adapter`

Python adapter run as `adapter MANIFEST PHASE`. It exits 20 while not prepared.

- Type: `absolute path`
- Default: none

### `arch.extensions.<name>.label`

Name shown in progress and skip messages.

- Type: `string`
- Default: none

### `arch.extensions.<name>.manifest`

Manifest passed to the adapter as JSON.

- Type: `attribute set of anything`
- Default: `{ }`

### `arch.extensions.<name>.notReady`

Skip reason while the adapter reports not ready.

- Type: `string`
- Default: `"preparation has not completed"`

### `arch.extensions.<name>.purge`

Whether the adapter has a purge phase. `forma uninstall` runs it before it withdraws the built-in resources.
The next deployment after the extension goes away also runs it. A failure stops the run.

- Type: `boolean`
- Default: `false`

### `arch.extensions.<name>.requires`

Built-in optional modules that must be ready first.

- Type: `list of value "ai" (singular enum)`
- Default: `[ ]`

### `arch.extensions.<name>.reservedPaths`

Paths under /etc that the adapter writes itself, relative to /etc.
A trailing slash reserves a directory. environment.etc cannot name them.

- Type: `list of string`
- Default: `[ ]`

### `arch.mirrors`

Arch mirrors, in order of preference. With `arch.snapshot`, they serve package files
as `CacheServer` and the archive of that date serves the databases.
Without it, they become the `Server` list. Empty leaves the mirrorlist alone
unless `arch.snapshot` is set.

- Type: `list of https mirror URL with $repo and $arch`
- Default: `[ ]`
- Example:

  ```nix
  [
    "https://mirror.example.org/archlinux/$repo/os/$arch"
  ]
  ```

### `arch.paccache.enable`

Whether the `paccache.timer` of `pacman-contrib` runs. Each week it removes package
files from `/var/cache/pacman/pkg`; `arch.paccache.keep` versions of each package stay.
It makes `pacman-contrib` a required package. NixOS ignores it.

- Type: `boolean`
- Default: `true`

### `arch.paccache.keep`

How many versions of each package `paccache.timer` keeps. Forma then manages
`/etc/conf.d/pacman-contrib`. Null leaves that file alone, and three versions stay.
NixOS ignores it.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`
- Example: `1`

### `arch.snapshot`

Arch Linux Archive date whose repository packages `forma upgrade system` installs,
downgrades included. `forma upgrade system` moves it first, to the newest day before today that the archive holds.
Null follows the configured mirrors. `arch.aurLock` locks AUR packages; LizardByte
packages are never locked.

- Type: `null or string matching the pattern [0-9]{4}-[0-9]{2}-[0-9]{2}`
- Default: `null`
- Example: `"2026-12-01"`

## `boot`

### `boot.grub.kernelParams`

Arguments added to the normal Linux entries of an installed Arch GRUB menu.

- Type: `list of string matching the pattern [A-Za-z0-9_][A-Za-z0-9_.-]*(=[A-Za-z0-9_.,:/+@%=-]+)?`
- Default: `[ ]`
- Example:

  ```nix
  [
    "fbcon=nodefer"
  ]
  ```

### `boot.grub.password.hashFile`

Root-only file with the hash that `grub-mkpasswd-pbkdf2` prints. GRUB then asks for the
password before it edits an entry, opens its command line or starts a recovery entry.
Normal entries boot without a password. Null declares no password.

- Type: `null or absolute path outside /nix/store of letters, digits and ._@+-`
- Default: `null`
- Example: `"/etc/nix-config-secrets/grub-password"`

### `boot.grub.password.user`

The user name that GRUB asks for. It is no system account.

- Type: `string matching the pattern [a-z][a-z0-9_-]*`
- Default: `"root"`

### `boot.kernel.sysctl`

Kernel parameters applied at boot and at runtime. Null withdraws a default.

- Type: `attribute set of (null or string or signed integer)`
- Default: `{ }`
- Example:

  ```nix
  {
    "vm.swappiness" = 10;
  }
  ```

### `boot.kernel.sysctlModules`

The kernel module that supplies each declared sysctl key.

- Type: `attribute set of string matching the pattern [a-zA-Z0-9_-]+`
- Default: `{ }`
- Example:

  ```nix
  {
    "net.bridge.bridge-nf-call-iptables" = "br_netfilter";
  }
  ```

### `boot.kernelModules`

Kernel modules loaded at boot and, when absent, at runtime.

- Type: `list of string matching the pattern [a-zA-Z0-9_-]+`
- Default: `[ ]`

## `console`

### `console.enable`

Whether to enable management of the virtual console keymap and font.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `console.font`

FONT in /etc/vconsole.conf. Null keeps the kernel font.

- Type: `null or string matching the pattern [a-zA-Z0-9_+-]+`
- Default: `null`
- Example: `"ter-v16n"`

### `console.keymap`

KEYMAP in /etc/vconsole.conf. It must exist under the kbd keymaps.

- Type: `string matching the pattern [a-zA-Z0-9_+-]+`
- Default: `"us"`
- Example: `"us"`

## `deployment`

### `deployment.groups`

Groups that the deployment user joins for features.

- Type: `list of string matching the pattern [a-z][a-z0-9_-]*`
- Default: `[ ]`

### `deployment.platform`

Platform that applies the configuration on the host.

- Type: `one of "arch", "nixos"`
- Default: `"arch"`

### `deployment.username`

Administrator account that runs the deployment. On Arch it must exist before deployment.

- Type: `string matching the pattern [a-z][a-z0-9_-]*`
- Default: none

## `desktop`

### `desktop.assistant.enable`

Whether to enable the panel of the assistant that SUPER + C opens, and its Noctalia bar widget.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `desktop.assistant.language`

Language of the panel and of the tooltip of its bar widget. Replies, names of tools and errors of the assistant itself stay as it sends them.

- Type: `one of "en", "zh-TW"`
- Default: `"en"`
- Example: `"zh-TW"`

### `desktop.assistant.socket`

Unix socket of the assistant, which speaks a subset of ACP v1. The module of Premura sets it. The panel needs a value.

- Type: `null or string matching the pattern /.+`
- Default: `null`
- Example: `"/run/premura/acp.sock"`

### `desktop.assistant.voice.gpu`

Whether the graphics card draws the cloud that moves while the assistant listens and thinks, in a second process that lives only as long as the cloud shows. Without it, the panel draws a simpler cloud on the processor.

- Type: `boolean`
- Default: `true`

### `desktop.assistant.voice.input.enable`

Whether to enable speech for the assistant: hold SUPER + V, speak, and release it to send the text.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `desktop.enable`

Whether to enable the graphical home composition.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `desktop.fonts.chinese`

Font family for Chinese text. fontconfig prefers it behind the Latin fonts. Install its package. `null` writes no rule.

- Type: `null or string matching the pattern [A-Za-z0-9][A-Za-z0-9 ._-]*`
- Default: `"Noto Sans TC" while noto-fonts-tc-vf is installed, else null`
- Example: `"Noto Sans SC"`

### `desktop.fonts.interface`

Font family for Latin interface text. fontconfig prefers it for sans-serif, and Qt programs use it. Install its package. `null` writes no rule.

- Type: `null or string matching the pattern [A-Za-z0-9][A-Za-z0-9 ._-]*`
- Default: `"Inter" while inter-font is installed, else null`
- Example: `"Noto Sans"`

### `desktop.hyprpolkitagent.enable`

Whether to enable the Hyprland Polkit authentication agent.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.noctalia.patch`

Whether to enable the Forma patches of the Noctalia taskbar and workspaces.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.overview.enable`

Whether to enable the workspace overview that SUPER + A opens.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.overview.layout`

`grid` shows all workspaces at once. `list` shows them one above the other, with the picked one large beside them.

- Type: `one of "grid", "list"`
- Default: `"grid"`
- Example: `"list"`

### `desktop.sessionLock.appearance.clockFormat`

Format of the clock, as for `date`.

- Type: `string matching the pattern [^'"#$\\<&[:cntrl:]]+`
- Default: `"%H:%M"`
- Example: `"%-I:%M %p"`

### `desktop.sessionLock.appearance.colors.accent`

Color of the field outline, the caret and the Moonlight dot, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"7aa2f7"`

### `desktop.sessionLock.appearance.colors.accent2`

Outline color while the password is checked, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"bb9af7"`

### `desktop.sessionLock.appearance.colors.background`

Color behind all elements, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"1a1b26"`

### `desktop.sessionLock.appearance.colors.error`

Color for a wrong password and a missing network, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"f7768e"`

### `desktop.sessionLock.appearance.colors.surface`

Fill color of the password field, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"24283b"`

### `desktop.sessionLock.appearance.colors.text`

Text color, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"c0caf5"`

### `desktop.sessionLock.appearance.colors.warning`

Color for Caps Lock and failed services, as `rrggbb`.

- Type: `string matching the pattern [0-9a-fA-F]{6}`
- Default: `"e0af68"`

### `desktop.sessionLock.appearance.followTheme`

Whether the lock screen takes its colors from the current Noctalia theme. A color that you set under `colors` wins, and `colors.warning` never follows the theme. Without a theme, all colors come from `colors`.

- Type: `boolean`
- Default: `true`

### `desktop.sessionLock.appearance.show.notices`

Whether to enable the notices about a missing network and failed services.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.sessionLock.appearance.show.remote`

Whether to enable the notice about a connected Moonlight client.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.sessionLock.appearance.show.session`

Whether to enable the line with the desktop and its session manager.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.sessionLock.appearance.show.system`

Whether to enable the line with the uptime and the kernel version.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.sessionLock.appearance.wallpaper`

Image behind the lock screen. `null` shows the background color.

- Type: `null or absolute path`
- Default: `null`
- Example: `./lock.png`

### `desktop.sessionLock.configFile`

hyprlock configuration that replaces the generated look. Forma still sets the PAM service. The options under `appearance` then have no effect.

- Type: `null or absolute path`
- Default: `null`
- Example: `./hyprlock.conf`

### `desktop.sessionLock.enable`

Whether the desktop session of the deployment user starts locked. An account without a password starts unlocked.

- Type: `boolean`
- Default: `true while packages.hyprlock is not withdrawn`

### `desktop.sessionLock.idleTimeout`

Seconds without input until the session locks. `null` never locks an idle session.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`
- Example: `600`

### `desktop.sessionLock.waitingUnits`

User services that start after the first unlock of a session. A program that asks for a secret before that leaves a dialog open. Vesktop always waits.

- Type: `list of string matching the pattern [^/[:space:]]+\.service`
- Default: `[ ]`
- Example:

  ```nix
  [
    "app-nm\\x2dapplet@autostart.service"
  ]
  ```

### `desktop.tailscaleTray.enable`

Whether to enable the Tailscale tray icon.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `desktop.taskbar.enable`

Whether to enable the Noctalia plugin with the taskbar and workspaces widgets.

- Type: `boolean`
- Default: `true`
- Example: `true`

## `environment`

### `environment.etc`

Files and symlinks under /etc. Each name is a path relative to /etc.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `environment.etc.<name>.adopt`

Whether Forma replaces an existing file that differs and that it does not record.
Forma saves the original and restores it when the entry goes away.

- Type: `boolean`
- Default: `false`

### `environment.etc.<name>.enable`

Whether Forma writes this file. A disabled entry is withdrawn like a removed one.

- Type: `boolean`
- Default: `true`

### `environment.etc.<name>.group`

Owning group. The file owner is root.

- Type: `string matching the pattern [a-z_][a-z0-9_-]*`
- Default: `"root"`

### `environment.etc.<name>.mode`

Octal file mode.

- Type: `string matching the pattern 0[0-7]{3}`
- Default: `"0644"`

### `environment.etc.<name>.source`

Store file whose bytes Forma copies, in place of `text`. It may be binary.

- Type: `null or absolute path or string`
- Default: `null`

### `environment.etc.<name>.target`

Absolute path outside the store that this entry links to, in place of `text`.

- Type: `null or string`
- Default: `null`
- Example: `"/usr/share/zoneinfo/UTC"`

### `environment.etc.<name>.text`

File content. Never put secrets here: the text lands in the Nix store and the manifest.

- Type: `null or string`
- Default: `null`

## `hardware`

### `hardware.bluetooth.enable`

Whether to enable Bluetooth.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `hardware.cpu.microcode`

CPU vendor for the native microcode package. Null leaves microcode unmanaged.

- Type: `null or one of "amd", "intel"`
- Default: `null`

### `hardware.graphics`

Declared graphics hardware. `amd` enables the ROCm and Vulkan paths and adds `nvtop`, which supports only AMD on NixOS.

- Type: `one of "amd", "generic"`
- Default: `"generic"`

### `hardware.initramfs.enable`

Whether to enable managed initramfs module addition.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `hardware.initramfs.images`

Expected native /boot initramfs images. Arch needs at least one.

- Type: `list of string matching the pattern /boot/[^/]+(/[^/]+)*`
- Default: `[ ]`

### `hardware.initramfs.modules`

Modules that the host must load early, added to the initramfs.

- Type: `list of string matching the pattern [a-zA-Z0-9_-]+`
- Default: `[ ]`

### `hardware.openrazer.enable`

Whether to enable OpenRazer.

- Type: `boolean`
- Default: `false`
- Example: `true`

## `i18n`

### `i18n.enable`

Whether to enable management of the locales and the system language.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `i18n.generated`

Locales enabled in the managed block of /etc/locale.gen. Each is a supported UTF-8 locale: a name that glibc's SUPPORTED list gives with the charset UTF-8.

- Type: `non-empty (list of string matching the pattern C\.UTF-8|[a-z]{2,3}(_[A-Z]{2})?(\.UTF-8)?(@[a-z0-9]+)?)`
- Default:

  ```nix
  [
    "en_US.UTF-8"
  ]
  ```

### `i18n.lang`

LANG in /etc/locale.conf. A supported UTF-8 locale from `generated`.

- Type: `string matching the pattern C\.UTF-8|[a-z]{2,3}(_[A-Z]{2})?(\.UTF-8)?(@[a-z0-9]+)?`
- Default: `"en_US.UTF-8"`

## `networking`

### `networking.firewall.enable`

Whether to enable the nftables firewall.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `networking.firewall.forwardRules`

Forwarded traffic to allow. A rule names an input or an output interface, or both.
A name that ends in `*` matches a prefix.

- Type: `list of (submodule)`
- Default: `[ ]`
- Example:

  ```nix
  [
    {
      from = "10.42.0.0/24";
      input = "wlan0";
      output = "eth0";
    }
  ]
  ```

### `networking.firewall.forwardRules.*.from`

Source subnet of the forwarded traffic. Null allows each source.

- Type: `null or string matching the pattern ((0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])(/([0-9]|[12][0-9]|3[0-2]))?|[0-9a-fA-F:]*:[0-9a-fA-F:.]*(/([0-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))?)`
- Default: `null`

### `networking.firewall.forwardRules.*.input`

Interface that the forwarded traffic comes in on. Null allows each one.

- Type: `null or string matching the pattern [a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}|[a-zA-Z0-9][a-zA-Z0-9_.-]{0,13}\*`
- Default: `null`

### `networking.firewall.forwardRules.*.output`

Interface that the forwarded traffic goes out on. Null allows each one.

- Type: `null or string matching the pattern [a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}|[a-zA-Z0-9][a-zA-Z0-9_.-]{0,13}\*`
- Default: `null`

### `networking.firewall.interfaceRules`

Incoming ports to allow on one interface.

- Type: `list of (submodule)`
- Default: `[ ]`
- Example:

  ```nix
  [
    {
      fromPort = 67;
      interface = "wlan0";
      protocol = "udp";
    }
  ]
  ```

### `networking.firewall.interfaceRules.*.from`

Source subnet of the interface rule. Null allows each source.

- Type: `null or string matching the pattern ((0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])(/([0-9]|[12][0-9]|3[0-2]))?|[0-9a-fA-F:]*:[0-9a-fA-F:.]*(/([0-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))?)`
- Default: `null`

### `networking.firewall.interfaceRules.*.fromPort`

Port that the interface rule allows, or the first port of its range.

- Type: `integer between 1 and 65535 (both inclusive)`
- Default: none

### `networking.firewall.interfaceRules.*.interface`

Interface that the traffic comes in on. A name that ends in `*` matches a prefix.

- Type: `string matching the pattern [a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}|[a-zA-Z0-9][a-zA-Z0-9_.-]{0,13}\*`
- Default: none

### `networking.firewall.interfaceRules.*.protocol`

Transport protocol that the interface rule allows.

- Type: `one of "tcp", "udp"`
- Default: none

### `networking.firewall.interfaceRules.*.to`

Destination address. Null allows each destination.

- Type: `null or string matching the pattern ((0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])(/([0-9]|[12][0-9]|3[0-2]))?|[0-9a-fA-F:]*:[0-9a-fA-F:.]*(/([0-9]|[1-9][0-9]|1[01][0-9]|12[0-8]))?)`
- Default: `null`

### `networking.firewall.interfaceRules.*.toPort`

Last port of the interface rule's range. Null allows `fromPort` alone.

- Type: `null or integer between 1 and 65535 (both inclusive)`
- Default: `null`

### `networking.firewall.logging`

`refused` logs refused new connections to the kernel log, at most 5 each minute.
The prefixes are `[nix-config in] ` and `[nix-config fwd] `.

- Type: `one of "off", "refused"`
- Default: `"refused"`

### `networking.firewall.rules`

Incoming ports to allow on every interface, over IPv4 and IPv6. A duplicate rule loads once.

- Type: `list of (submodule)`
- Default: `[ ]`
- Example:

  ```nix
  [
    {
      fromPort = 8080;
      protocol = "tcp";
    }
  ]
  ```

### `networking.firewall.rules.*.fromPort`

Port that the rule allows, or the first port of its range.

- Type: `integer between 1 and 65535 (both inclusive)`
- Default: none

### `networking.firewall.rules.*.protocol`

Transport protocol that the rule allows.

- Type: `one of "tcp", "udp"`
- Default: none

### `networking.firewall.rules.*.toPort`

Last port of the rule's range. Null allows `fromPort` alone.

- Type: `null or integer between 1 and 65535 (both inclusive)`
- Default: `null`

### `networking.firewall.trustedInterfaces`

Interfaces whose input, and forwarding from and to them, the firewall accepts.
A name that ends in `*` matches each interface with that prefix.

- Type: `list of string matching the pattern [a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}|[a-zA-Z0-9][a-zA-Z0-9_.-]{0,13}\*`
- Default: `[ ]`
- Example:

  ```nix
  [
    "tailscale0"
  ]
  ```

### `networking.hostname.enable`

Whether to enable native hostname management.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `networking.hostname.name`

Host identity and deployment output prefix.

- Type: `string matching the pattern [a-z][a-z0-9_-]*`
- Default: none

### `networking.hotspot.address`

IPv4 address and prefix of the access point on its interface.

- Type: `string matching the pattern (0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])\.(0|[1-9][0-9]?|1[0-9][0-9]|2[0-4][0-9]|25[0-5])/([1-9]|[12][0-9]|30)`
- Default: none
- Example: `"10.42.0.1/24"`

### `networking.hotspot.autoconnect`

Whether NetworkManager starts the access point at boot.

- Type: `boolean`
- Default: `true`

### `networking.hotspot.band`

Wi-Fi band: a for 5 GHz, bg for 2.4 GHz.

- Type: `one of "a", "bg"`
- Default: `"a"`

### `networking.hotspot.channel`

Wi-Fi channel within the chosen band.

- Type: `integer between 1 and 196 (both inclusive)`
- Default: none

### `networking.hotspot.connection`

Name of the prepared NetworkManager connection.

- Type: `string matching the pattern [a-zA-Z0-9][a-zA-Z0-9 _.-]*`
- Default: none

### `networking.hotspot.enable`

Whether to enable management of the NetworkManager access point.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `networking.hotspot.interface`

Wireless interface that runs the access point.

- Type: `string matching the pattern [a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}`
- Default: none
- Example: `"wlan0"`

### `networking.hotspot.ipv6`

IPv6 method of the access point: shared with clients, or off.

- Type: `one of "shared", "disabled"`
- Default: `"shared"`

### `networking.hotspot.ssid`

Network name that the access point broadcasts.

- Type: `string matching the pattern [a-zA-Z0-9][a-zA-Z0-9 _.-]{0,31}`
- Default: none

### `networking.hotspot.uplink`

Interface whose connection the access point shares.

- Type: `string matching the pattern [a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}`
- Default: none
- Example: `"eth0"`

### `networking.networkmanager.enable`

Whether to enable NetworkManager.

- Type: `boolean`
- Default: `true`
- Example: `true`

## `nix`

### `nix.gc.dates`

How often the collection runs. A machine that is off at that time collects at the next boot.

- Type: `one of "daily", "weekly", "monthly"`
- Default: `"weekly"`

### `nix.gc.enable`

Whether to enable a timer that removes old generations and unused store paths.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `nix.gc.keepDays`

Age in days after which a system or home generation goes away. The current generation
stays. Of the older generations, the newest stays too, because it was active at that
age. After `keepDays` days without a switch, only the current generation stays.
Null keeps every generation and removes only unused store paths.

- Type: `null or integer between 1 and 3650 (both inclusive)`
- Default: `30`

### `nix.settings`

Settings of the managed block in /etc/nix/nix.conf. Each key overrides its baseline alone:
`experimental-features` (`nix-command`, `flakes`), `max-jobs = "auto"`, `cores = 0`,
`max-substitution-jobs = 64`, `http-connections = 50` and `http2 = false`. Forma sets `trusted-users` to
root, `@wheel` and the deployment user.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

## `nixpkgs`

### `nixpkgs.hostPlatform`

Platform that Nix builds for, such as `x86_64-linux`.

- Type: `value "x86_64-linux" (singular enum)`
- Default: `"x86_64-linux"`

## `packages`

### `packages`

Packages by logical name. An entry adds a package or changes a Forma default.
The platform installs each package: pacman, LizardByte or the AUR on Arch, the system on NixOS.

- Type: `attribute set of (submodule)`
- Default: `{ }`
- Example:

  ```nix
  {
    linux = {
      hold = true;
      manage = false;
    };
    meld = { };
    yt-dlp = {
      enable = false;
    };
  }
  ```

### `packages.<name>.arch`

The Arch package: a pacman name or `{ aur = <name> | true; }`. It replaces the catalog's mapping. Null uses the catalog's mapping, else the logical name.

- Type: `null or string matching the pattern [a-z0-9@._+-]+ or attribute-tagged union with choices: aur`
- Default: `null`
- Example:

  ```nix
  {
    aur = "onlyoffice-bin";
  }
  ```

### `packages.<name>.enable`

Whether to install the package. False withdraws a default package.

- Type: `boolean`
- Default: `true`

### `packages.<name>.hold`

Whether `forma upgrade system` leaves the installed package at its version, as with pacman's --ignore.

- Type: `boolean`
- Default: `false`

### `packages.<name>.manage`

Whether Forma installs the package. False keeps only `hold`.

- Type: `boolean`
- Default: `true`

### `packages.<name>.nix`

The nixpkgs attribute path, which NixOS installs. It replaces the catalog's mapping. Null uses the catalog's mapping, else the logical name.

- Type: `null or string`
- Default: `null`
- Example: `"python3Packages.ipython"`

## `programs`

### `programs.ai.claude.enable`

Whether to enable Claude Code.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.claudeDesktop.enable`

Whether to enable Claude Desktop.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.codex.enable`

Whether to enable Codex.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.codex.localProfile.enable`

Whether Forma manages a Codex profile for the selected local llama.cpp model.

- Type: `boolean`
- Default: `true`

### `programs.ai.enable`

Whether to enable the AI tools.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.llama.artifacts`

Models of this machine, in addition to the inventory of Forma. Preparation stores the files in
`/var/lib/llama/models/<name>/`. Select a model with `llama.model.name` or `llama.models.<name>`,
which also hold its runtime settings.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `programs.ai.llama.artifacts.<name>.chatTemplateFile`

Chat template that replaces the template of the model file.

- Type: `null or absolute path`
- Default: `null`

### `programs.ai.llama.artifacts.<name>.file`

File that llama.cpp loads. For a split model, this is the first part.

- Type: `impossible (empty enum)`
- Default: `the first name of files`

### `programs.ai.llama.artifacts.<name>.files`

Every GGUF file of the model: its path in the repository and its SHA-256 checksum.

- Type: `attribute set of string matching the pattern [0-9a-f]{64}`
- Default: `{ }`
- Example:

  ```nix
  { "Qwen3.5-4B-Q4_K_M.gguf" = "00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4"; }

  ```

### `programs.ai.llama.artifacts.<name>.id`

Model ID that the API serves.

- Type: `string matching the pattern [A-Za-z0-9][A-Za-z0-9._:-]*`
- Default: `name`

### `programs.ai.llama.artifacts.<name>.preserveThinkingSupported`

Whether the chat template can keep the reasoning of earlier turns.

- Type: `boolean`
- Default: `false`

### `programs.ai.llama.artifacts.<name>.repository`

Hugging Face repository of the files.

- Type: `string matching the pattern [A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*`
- Default: none
- Example: `"unsloth/Qwen3.5-4B-GGUF"`

### `programs.ai.llama.artifacts.<name>.revision`

Full commit of the repository.

- Type: `string matching the pattern [0-9a-f]{40}`
- Default: none

### `programs.ai.llama.concurrentModels`

Whether selected models stay resident together, up to maxLoadedModels, instead of swapping on demand.

- Type: `boolean`
- Default: `false`

### `programs.ai.llama.enable`

Whether to enable llama.cpp on a local GPU.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.ai.llama.hostCacheMiB`

Host memory, in MiB, that each backend can use to keep the processed prompts of other conversations. 0 turns the cache off.

- Type: `unsigned integer, meaning >=0`
- Default: `0`
- Example: `4096`

### `programs.ai.llama.idleUnloadSeconds`

Idle time after which the router stops a model backend and frees its memory. The next request loads the model again. 0 keeps the backend.

- Type: `unsigned integer, meaning >=0`
- Default: `0`
- Example: `900`

### `programs.ai.llama.maxLoadedModels`

Largest number of model backends resident at once. It must be 1 unless `concurrentModels` is set.

- Type: `positive integer, meaning >0`
- Default: `1`

### `programs.ai.llama.memoryBudgetMiB`

Device memory, in MiB, for the selected models. Each selected model must declare `vramEstimateMiB`.
Concurrent models count the sum of their estimates. Swapping models count the largest estimate.
Evaluation checks the budget. It is not a runtime limit.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.batchSize`

Logical batch size for prompt processing. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.cacheTypeK`

KV cache type of the keys. Null inherits the inventory value of the model.

- Type: `null or one of "f16", "q8_0", "q4_0"`
- Default: `null`

### `programs.ai.llama.model.cacheTypeV`

KV cache type of the values. Null inherits the inventory value of the model.

- Type: `null or one of "f16", "q8_0", "q4_0"`
- Default: `null`

### `programs.ai.llama.model.contextSize`

Context length in tokens. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.cpuMoeLayers`

Mixture-of-experts layers kept on the CPU. Null inherits the inventory value of the model.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.model.device`

llama.cpp device, such as Vulkan0 or ROCm0. Null inherits the inventory value of the model.

- Type: `null or string matching the pattern (ROCm|Vulkan)[0-9]+`
- Default: `null`

### `programs.ai.llama.model.enableThinking`

Whether the model starts new reasoning. Null inherits the inventory value of the model.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.model.fit`

Whether llama.cpp fits offload and context to free memory. False keeps the fixed values.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.model.fitTarget`

Free memory, in MiB, that fitting leaves on the device. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.gpuLayers`

Layers offloaded to the GPU. Null inherits the inventory value of the model.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.model.microBatchSize`

Physical micro-batch size. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.minP`

Minimum token probability relative to the best token. Null inherits the inventory value of the model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.model.mtpDraftTokens`

Tokens to draft at each step with the multi-token prediction layers of the model file. 0 turns drafting off. Null inherits the inventory value of the model.

- Type: `null or (unsigned integer, meaning >=0)`
- Default: `null`

### `programs.ai.llama.model.name`

The default model, which the `llama.model` fields configure. It is an inventory model or an entry in `llama.artifacts`.
Without an inherited value, llama.cpp uses its own default.
A set `llama.model.device` also applies to the other selected models.

- Type: `string`
- Default: `defaultModel`

### `programs.ai.llama.model.parallel`

Concurrent request slots of the backend. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.presencePenalty`

Penalty for tokens already present. Null inherits the inventory value of the model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.model.preserveThinking`

Whether earlier-turn reasoning stays in the prompt, where the template supports it. Null inherits the inventory value of the model.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.model.reasoningEffort`

Reasoning effort sent to the chat template. Null inherits the inventory value of the model.

- Type: `null or one of "minimal", "low", "medium", "high", "xhigh"`
- Default: `null`

### `programs.ai.llama.model.repetitionPenalty`

Penalty for repeated tokens. Null inherits the inventory value of the model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.model.temperature`

Sampling temperature. Null inherits the inventory value of the model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.model.threads`

CPU threads for generation. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.threadsBatch`

CPU threads for prompt processing. Null inherits the inventory value of the model.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.model.topK`

Top-k sampling limit. Null inherits the inventory value of the model.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.model.topP`

Nucleus sampling probability. Null inherits the inventory value of the model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.models`

Per-model settings, keyed by the name of an inventory model or of an entry in `llama.artifacts`. A field overrides `llama.model` for the default model.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `programs.ai.llama.models.<name>.batchSize`

Logical batch size for prompt processing. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.cacheTypeK`

KV cache type of the keys. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or one of "f16", "q8_0", "q4_0"`
- Default: `null`

### `programs.ai.llama.models.<name>.cacheTypeV`

KV cache type of the values. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or one of "f16", "q8_0", "q4_0"`
- Default: `null`

### `programs.ai.llama.models.<name>.contextSize`

Context length in tokens. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.cpuMoeLayers`

Mixture-of-experts layers kept on the CPU. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.models.<name>.device`

llama.cpp device, such as Vulkan0 or ROCm0. Null inherits `llama.model.device`, else the inventory value.

- Type: `null or string matching the pattern (ROCm|Vulkan)[0-9]+`
- Default: `null`

### `programs.ai.llama.models.<name>.enable`

Whether this model is selected, so that preparation fetches it and the router serves it.

- Type: `boolean`
- Default: `name == defaultModel`

### `programs.ai.llama.models.<name>.enableThinking`

Whether the model starts new reasoning. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.models.<name>.fit`

Whether llama.cpp fits offload and context to free memory. False keeps the fixed values.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.models.<name>.fitTarget`

Free memory, in MiB, that fitting leaves on the device. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.gpuLayers`

Layers offloaded to the GPU. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.models.<name>.microBatchSize`

Physical micro-batch size. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.minP`

Minimum token probability relative to the best token. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.models.<name>.mtpDraftTokens`

Tokens to draft at each step with the multi-token prediction layers of the model file. 0 turns drafting off. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (unsigned integer, meaning >=0)`
- Default: `null`

### `programs.ai.llama.models.<name>.parallel`

Concurrent request slots of the backend. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.presencePenalty`

Penalty for tokens already present. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.models.<name>.preserveThinking`

Whether earlier-turn reasoning stays in the prompt, where the template supports it. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.models.<name>.reasoningEffort`

Reasoning effort sent to the chat template. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or one of "minimal", "low", "medium", "high", "xhigh"`
- Default: `null`

### `programs.ai.llama.models.<name>.repetitionPenalty`

Penalty for repeated tokens. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.models.<name>.temperature`

Sampling temperature. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.models.<name>.threads`

CPU threads for generation. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.threadsBatch`

CPU threads for prompt processing. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.models.<name>.topK`

Top-k sampling limit. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.models.<name>.topP`

Nucleus sampling probability. Null inherits the `llama.model` value for the default model, else the inventory value.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.models.<name>.vramEstimateMiB`

Planned device memory of this model, in MiB, checked against memoryBudgetMiB.

- Type: `null or (positive integer, meaning >0)`
- Default: `null`

### `programs.ai.llama.profiles`

Named sampling profiles that share a model's backend and change only sampling and thinking.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `programs.ai.llama.profiles.<name>.enableThinking`

Whether the model starts new reasoning. Null inherits the value of the target model.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.profiles.<name>.minP`

Minimum token probability relative to the best token. Null inherits the value of the target model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.profiles.<name>.model`

Selected model that this profile runs on. Null uses the default model.

- Type: `null or string`
- Default: `null`

### `programs.ai.llama.profiles.<name>.presencePenalty`

Penalty for tokens already present. Null inherits the value of the target model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.profiles.<name>.preserveThinking`

Whether earlier-turn reasoning stays in the prompt, where the template supports it. Null inherits the value of the target model.

- Type: `null or boolean`
- Default: `null`

### `programs.ai.llama.profiles.<name>.reasoningEffort`

Reasoning effort sent to the chat template. Null inherits the value of the target model.

- Type: `null or one of "minimal", "low", "medium", "high", "xhigh"`
- Default: `null`

### `programs.ai.llama.profiles.<name>.repetitionPenalty`

Penalty for repeated tokens. Null inherits the value of the target model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.profiles.<name>.temperature`

Sampling temperature. Null inherits the value of the target model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.profiles.<name>.topK`

Top-k sampling limit. Null inherits the value of the target model.

- Type: `null or integer between 0 and 100000 (both inclusive)`
- Default: `null`

### `programs.ai.llama.profiles.<name>.topP`

Nucleus sampling probability. Null inherits the value of the target model.

- Type: `null or floating point number`
- Default: `null`

### `programs.ai.llama.proxy.enable`

Whether to enable the Caddy and Tailscale Serve proxy for llama.cpp.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.llama.proxy.httpsPort`

Tailnet HTTPS port that Tailscale Serve exposes for the proxy.

- Type: `integer between 1 and 65535 (both inclusive)`
- Default: `443`

### `programs.ai.llama.vramLimitsMiB`

`dmem.max` limit, in MiB, of each device memory region, for the router and all model backends together. An empty set enforces no limit.

- Type: `attribute set of (positive integer, meaning >0)`
- Default: `{ }`

### `programs.ai.skills.agents.enable`

Whether to enable the selected agent skills in ~/.agents/skills.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.builtins.abnertu.enable`

Whether to enable the built-in abnertu skill bundle.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.builtins.gh.enable`

Whether to enable the gh and gh-skill skills from the packaged GitHub CLI source.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.builtins.mattpocock.enable`

Whether to enable the built-in Matt Pocock skill bundle.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.builtins.obsidian.enable`

Whether to enable the built-in Obsidian skill bundle.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.builtins.vercel.enable`

Whether to enable the built-in Vercel skill bundle.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.claude.enable`

Whether to enable the selected agent skills in ~/.claude/skills.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.enable`

Whether to enable managed agent skills.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.exclude`

Skill names omitted from both targets. Forma ignores unmatched names, including names from disabled bundles.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "loop-me"
  ]
  ```

### `programs.ai.skills.sets`

Agent skill sets of this machine, keyed by set name. Each skill name may appear in one set.

- Type: `attribute set of (submodule)`
- Default: `{ }`
- Example:

  ```nix
  {
    personal = {
      source = inputs.personal-skills;
      skills.my-skill = "skills/my-skill";
    };
  }

  ```

### `programs.ai.skills.sets.<name>.enable`

Whether to enable this custom agent skill set.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.ai.skills.sets.<name>.skills`

Skills of the set: each name and its directory inside the source, which holds a SKILL.md.

- Type: `attribute set of string matching the pattern [^/].*`
- Default: `{ }`
- Example:

  ```nix
  {
    tdd = "skills/engineering/tdd";
  }
  ```

### `programs.ai.skills.sets.<name>.source`

Source tree of the set, such as a flake input.

- Type: `absolute path`
- Default: none

### `programs.bitwarden.enable`

Whether to enable the Bitwarden extension in Zen Browser, for each account. A user can switch the extension off in the browser. Applies with the package `zen-browser`, on Arch.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `programs.git.credentialStore`

Where Git Credential Manager keeps the credentials of Git over HTTPS, in each account with the `dev` profile. `secret-service` is the keyring of the desktop session, and applies to the deployment user; other accounts use Pass or nothing. `none` writes no credential setting.

- Type: `one of "secret-service", "pass", "none"`
- Default: ``secret-service` with `services.gnomeKeyring` or `services.cifra` on a desktop, else `pass` with `programs.pass`, else `none``

### `programs.pass.enable`

Whether to enable Pass, the GPG password store, in each account with the `dev` profile.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.sunshine.desktopOnly`

Whether to enable a Sunshine app list with only the desktop.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.sunshine.enable`

Whether to enable the Sunshine game-streaming host.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.sunshine.port`

Base port of Sunshine's own settings. Forma only reads it, to show a connected client on the lock screen. Set it when you change the port in Sunshine.

- Type: `16 bit unsigned integer; between 0 and 65535 (both inclusive)`
- Default: `47989`

### `programs.vesktop.enable`

Whether to enable the Vesktop Discord client.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.vicinae.enable`

Whether to enable the Vicinae launcher.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.winboat.enable`

Whether to enable WinBoat Windows applications through Podman.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.winboat.guest.apps`

Apps that a new Windows installation in WinBoat installs at its first desktop, in name order. An existing guest does not change. Requires `programs.winboat.enable`.

- Type: `attribute set of (submodule)`
- Default: `{ }`
- Example:

  ```nix
  {
    example-app = {
      url = "https://example.org/ExampleSetup.exe";
      verify.signer = "Example Corporation";
      arguments = [ "/S" ];
      installed = "%LOCALAPPDATA%\\Example\\Data\\settings.ini";
    };
  }

  ```

### `programs.winboat.guest.apps.<name>.arguments`

Arguments of the installer, each passed as one argument. The NSIS directory argument, such as `/D=C:\Program Files\Example`, must be the last one and needs no quotes. Include the no-restart switch of the installer.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "/S"
  ]
  ```

### `programs.winboat.guest.apps.<name>.installed`

Windows path that proves a complete installation. The launcher of an app can exist after an incomplete installation. It can hold `%VAR%` environment variable names.

- Type: `non-empty string`
- Default: none
- Example: `"%LOCALAPPDATA%\\Example\\Data\\settings.ini"`

### `programs.winboat.guest.apps.<name>.url`

HTTPS URL of the installer file.

- Type: `string matching the pattern https://[^[:space:]]+`
- Default: none

### `programs.winboat.guest.apps.<name>.verify`

Check of the downloaded file before it runs: exactly one of `sha256` and `signer`.

- Type: `attribute-tagged union with choices: sha256, signer`
- Default: none

### `programs.winboat.guest.apps.<name>.verify.sha256`

SHA-256 of the installer file, in hexadecimal.

- Type: `string matching the pattern [0-9A-Fa-f]{64}`
- Default: none

### `programs.winboat.guest.apps.<name>.verify.signer`

Simple name of the certificate that must sign the installer file with a valid Authenticode signature.

- Type: `non-empty string`
- Default: none

### `programs.winboat.guest.registry`

Registry values that a new Windows installation in WinBoat sets after the apps, by key and value name. Each key starts with `HKCU\` or `HKLM\`. The empty value name is the default value of the key.

- Type: `attribute set of attribute set of (submodule)`
- Default: `{ }`
- Example:

  ```nix
  {
    "HKCU\\Software\\Example".StartMinimized = {
      type = "dword";
      value = 1;
    };
  }

  ```

### `programs.winboat.guest.registry.<name>.<name>.type`

Registry type of the value.

- Type: `one of "dword", "qword", "string", "expandString", "multiString"`
- Default: none

### `programs.winboat.guest.registry.<name>.<name>.value`

Data of the value: an integer for `dword` and `qword`, a string for `string` and `expandString`, a list of strings for `multiString`.

- Type: `signed integer or string or list of string`
- Default: none

### `programs.wine.enable`

Whether to enable Wine and Winetricks.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `programs.zenBrowser.policies`

[Policies](https://mozilla.github.io/policy-templates/) of Zen Browser, for each account. Forma adds the policies of the Zen package, because this file replaces them. Applies with the package `zen-browser`, on Arch.

- Type: `JSON value`
- Default: `{ }`
- Example:

  ```nix
  {
    DisableTelemetry = true;
  }
  ```

## `role`

### `role`

Baseline composition: minimal, runner (rootless GitLab Runner), or workstation.

- Type: `one of "minimal", "runner", "workstation"`
- Default: `"workstation"`

## `security`

### `security.fileCapabilities`

File capabilities that deployment sets on native executables.

- Type: `list of (submodule)`
- Default: `[ ]`

### `security.fileCapabilities.*.capability`

Capability set in `setcap` syntax.

- Type: `string`
- Default: none
- Example: `"cap_sys_admin=p"`

### `security.fileCapabilities.*.package`

Native package that installs the executable.

- Type: `string matching the pattern [a-z0-9@._+-]+`
- Default: none

### `security.fileCapabilities.*.path`

Absolute path of the native executable.

- Type: `string matching the pattern /.*`
- Default: none

## `services`

### `services.cifra.enable`

Whether to enable Cifra as the Secret Service of the desktop session of the deployment user.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `services.fstrim.enable`

Whether to enable the native no-catch-up TRIM timer.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.gitlabRunner.configFiles`

Public instance TOML files, named after their instances.
[GitLab Runner](../gitlab-runner.md) gives their rules.

- Type: `list of absolute path`
- Default: `[ ]`

### `services.gitlabRunner.enable`

Whether to enable deployment of the declared GitLab Runner instances.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `services.gnomeKeyring.enable`

Whether to enable gnome-keyring as the Secret Service of the desktop session.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.gnomeKeyring.patch`

Whether the keyring has the client registration patch of Forma. Without it, the daemon can abort on the first call of an application or of Git. The keyring then stays locked until the next unlock of the session. On Arch, `forma upgrade system` compiles the patched package. It gets a new Arch release after the daily update of Forma.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `services.journald.enable`

Whether to enable management of the systemd-journald storage and retention.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.journald.maxRetentionDays`

Days after which journald removes old entries. Null keeps them until space runs out.

- Type: `null or integer between 1 and 3650 (both inclusive)`
- Default: `null`

### `services.journald.runtimeMaxUseMiB`

Largest memory, in MiB, that volatile logs may use. Null keeps the journald default.

- Type: `null or integer between 1 and 1048576 (both inclusive)`
- Default: `null`

### `services.journald.storage`

Where the journal keeps logs: on disk, in memory, or on disk when /var/log/journal exists.

- Type: `one of "auto", "persistent", "volatile"`
- Default: `"auto"`

### `services.journald.systemKeepFreeMiB`

Disk space, in MiB, that journald leaves free. Null keeps the journald default.

- Type: `null or integer between 1 and 1048576 (both inclusive)`
- Default: `null`

### `services.journald.systemMaxUseMiB`

Largest disk space, in MiB, that persistent logs may use. Null keeps the journald default.

- Type: `null or integer between 1 and 1048576 (both inclusive)`
- Default: `null`

### `services.logind.enable`

Whether to enable management of the systemd-logind power key and lid actions.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.logind.lidSwitch`

Action of closing the lid. Null keeps the logind default.

- Type: `null or one of "ignore", "suspend"`
- Default: `"suspend"`

### `services.logind.powerKey`

Action of the power key. Null keeps the logind default.

- Type: `null or one of "ignore", "poweroff", "suspend"`
- Default: `"poweroff"`

### `services.powerProfilesDaemon.enable`

Whether to enable power-profiles-daemon.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.powerpanel.allowedDeviceNodes`

Device node paths that the daemon may use for the UPS, separated by semicolons. Empty allows all.

- Type: `string`
- Default: `""`

### `services.powerpanel.cloudAccount`

Account of the CyberPower cloud service.

- Type: `string`
- Default: `""`

### `services.powerpanel.cloudActive`

Whether the daemon connects to the CyberPower cloud service.

- Type: `boolean`
- Default: `false`

### `services.powerpanel.enable`

Whether to enable management of the CyberPower PowerPanel UPS daemon.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `services.powerpanel.enableAlarm`

Whether the UPS sounds its alarm.

- Type: `boolean`
- Default: `true`

### `services.powerpanel.extraConfig`

Raw lines appended to pwrstatd.conf.

- Type: `strings concatenated with "\n"`
- Default: `""`

### `services.powerpanel.hibernate`

Whether the system hibernates instead of shutting down on a power event.

- Type: `boolean`
- Default: `false`

### `services.powerpanel.lowbattActive`

Whether the daemon runs the Battery Low script on a Battery Low event.

- Type: `boolean`
- Default: `true`

### `services.powerpanel.lowbattCmdPath`

Path of the Battery Low script.

- Type: `string`
- Default: `"/etc/powerpanel/pwrstatd-lowbatt.sh"`

### `services.powerpanel.lowbattDuration`

Time limit, in seconds, of the Battery Low script.

- Type: `integer between 0 and 60 (both inclusive)`
- Default: `0`

### `services.powerpanel.lowbattShutdown`

Whether the daemon shuts down the system on a Battery Low event.

- Type: `boolean`
- Default: `true`

### `services.powerpanel.lowbattThreshold`

Battery capacity, in percent, below which a Battery Low event occurs.

- Type: `integer between 0 and 90 (both inclusive)`
- Default: `35`

### `services.powerpanel.powerfailActive`

Whether the daemon runs the power failure script on a power failure.

- Type: `boolean`
- Default: `true`

### `services.powerpanel.powerfailCmdPath`

Path of the power failure script.

- Type: `string`
- Default: `"/etc/powerpanel/pwrstatd-powerfail.sh"`

### `services.powerpanel.powerfailDelay`

Seconds after a power failure before the power failure script and shutdown run.

- Type: `integer between 0 and 3600 (both inclusive)`
- Default: `60`

### `services.powerpanel.powerfailDuration`

Time limit, in seconds, of the power failure script.

- Type: `integer between 0 and 3600 (both inclusive)`
- Default: `0`

### `services.powerpanel.powerfailShutdown`

Whether the daemon shuts down the system at once on a power failure. When false, only a Battery Low event can start the shutdown.

- Type: `boolean`
- Default: `false`

### `services.powerpanel.prohibitClientAccess`

Whether the daemon refuses client tools such as pwrstat.

- Type: `boolean`
- Default: `false`

### `services.powerpanel.runtimeThreshold`

Remaining runtime, in seconds, below which a Battery Low event occurs.

- Type: `integer between 0 and 3600 (both inclusive)`
- Default: `300`

### `services.powerpanel.shutdownSustain`

Seconds that the system has to shut down before the UPS cuts power.

- Type: `integer between 0 and 3600 (both inclusive)`
- Default: `600`

### `services.powerpanel.turnUpsOff`

Whether the daemon turns the UPS off after the system shutdown starts.

- Type: `boolean`
- Default: `true`

### `services.powerpanel.upsPollingRate`

Interval, in seconds, between UPS polls.

- Type: `integer between 1 and 60 (both inclusive)`
- Default: `3`

### `services.powerpanel.upsRetryRate`

Interval, in seconds, between retries while the daemon finds no UPS.

- Type: `integer between 1 and 300 (both inclusive)`
- Default: `10`

### `services.ssh.remote.authorizedKeys`

Public keys that may log in, by login account. Each key is one
`authorized_keys` line. Forma writes them to `/etc/ssh/authorized_keys.d/<account>`.
Keys in `~/.ssh/authorized_keys` work too.

- Type: `attribute set of list of string matching the pattern [^\n]*[^\n[:space:]][^\n]*`
- Default: `{ }`
- Example:

  ```nix
  {
    alice = [
      "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExample alice@laptop"
    ];
  }
  ```

### `services.ssh.remote.enable`

Whether to enable the OpenSSH server for remote login.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `services.ssh.remote.passwordAuthentication`

Whether sshd accepts passwords. Keyboard-interactive login stays off.

- Type: `boolean`
- Default: `false`

### `services.ssh.remote.port`

TCP port that sshd listens on. The firewall allows it.

- Type: `integer between 1 and 65535 (both inclusive)`
- Default: `22`
- Example: `2222`

### `services.tailscale.enable`

Whether to enable Tailscale.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.tailscale.openFirewall`

Whether the Forma firewall allows the Tailscale listener port on every interface.

- Type: `boolean`
- Default: `true`

### `services.tailscale.port`

UDP port that tailscaled listens on for direct connections.

- Type: `integer between 1 and 65535 (both inclusive)`
- Default: `41641`

### `services.timesyncd.enable`

Whether to enable management of the systemd-timesyncd time synchronization.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `services.timesyncd.servers`

NTP servers. An empty list keeps the distribution defaults.

- Type: `list of string matching the pattern [A-Za-z0-9][A-Za-z0-9.:-]*`
- Default: `[ ]`
- Example:

  ```nix
  [
    "time.cloudflare.com"
  ]
  ```

## `systemd`

### `systemd.paths`

System path units by name without the `.path` suffix. They render into `systemd.units`.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `systemd.paths.<name>.adopt`

Whether Forma replaces an existing unit file that differs and that it does not record. Forma saves the original.

- Type: `boolean`
- Default: `false`

### `systemd.paths.<name>.after`

Units that this unit starts after.

- Type: `list of string`
- Default: `[ ]`

### `systemd.paths.<name>.before`

Units that this unit starts before.

- Type: `list of string`
- Default: `[ ]`

### `systemd.paths.<name>.description`

The unit description.

- Type: `null or string`
- Default: `null`

### `systemd.paths.<name>.enable`

Whether Forma manages this unit. A disabled unit is withdrawn like a removed one.

- Type: `boolean`
- Default: `true`

### `systemd.paths.<name>.overrideStrategy`

`asfile` writes the whole unit. `asDropin` writes `<unit>.d/overrides.conf`
over the packaged unit, or no file without unit options. It never enables,
starts or stops the unit. Its restart and reload options apply while the unit runs.

- Type: `one of "asfile", "asDropin"`
- Default: `"asfile"`

### `systemd.paths.<name>.package`

Declared Arch package that supplies this unit. A plan can preview its unit before installing it.

- Type: `null or string matching the pattern [a-zA-Z0-9@._+][a-zA-Z0-9@._+-]*`
- Default: `null`

### `systemd.paths.<name>.pathConfig`

`[Path]` keys. A list repeats its key. An empty string resets it.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.paths.<name>.reloadFiles`

Like `restartFiles`, but for `reloadTriggers` and a reload.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.paths.<name>.reloadTriggers`

Values whose change reloads the running unit. A restart for `restartTriggers`
takes precedence. With `restartIfChanged = false`, a change of the unit file reloads it too.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.paths.<name>.requires`

Units that this unit requires.

- Type: `list of string`
- Default: `[ ]`

### `systemd.paths.<name>.restartFiles`

Names of `environment.etc` entries that the unit reads when it starts.
The content of each enabled one comes first in `restartTriggers`. On Arch, the repair of an entry
whose content drifted restarts the running unit too.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.paths.<name>.restartIfChanged`

Whether a change of an authored unit file, or on Arch an upgrade of the unit's `package`, restarts the running unit.

- Type: `boolean`
- Default: `true`

### `systemd.paths.<name>.restartTriggers`

Values whose change restarts the running unit, such as the text of its configuration files.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.paths.<name>.unitConfig`

More `[Unit]` keys. A list repeats its key.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.paths.<name>.wantedBy`

Targets that want an authored unit. Forma enables and starts an authored unit only when this is set.

- Type: `list of string`
- Default: `[ ]`

### `systemd.paths.<name>.wants`

Units that this unit wants.

- Type: `list of string`
- Default: `[ ]`

### `systemd.services`

System service units by name without the `.service` suffix. They render into `systemd.units`.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `systemd.services.<name>.adopt`

Whether Forma replaces an existing unit file that differs and that it does not record. Forma saves the original.

- Type: `boolean`
- Default: `false`

### `systemd.services.<name>.after`

Units that this unit starts after.

- Type: `list of string`
- Default: `[ ]`

### `systemd.services.<name>.before`

Units that this unit starts before.

- Type: `list of string`
- Default: `[ ]`

### `systemd.services.<name>.description`

The unit description.

- Type: `null or string`
- Default: `null`

### `systemd.services.<name>.enable`

Whether Forma manages this unit. A disabled unit is withdrawn like a removed one.

- Type: `boolean`
- Default: `true`

### `systemd.services.<name>.environment`

Environment variables of the service. Never put secrets here.

- Type: `attribute set of string`
- Default: `{ }`

### `systemd.services.<name>.overrideStrategy`

`asfile` writes the whole unit. `asDropin` writes `<unit>.d/overrides.conf`
over the packaged unit, or no file without unit options. It never enables,
starts or stops the unit. Its restart and reload options apply while the unit runs.

- Type: `one of "asfile", "asDropin"`
- Default: `"asfile"`

### `systemd.services.<name>.package`

Declared Arch package that supplies this unit. A plan can preview its unit before installing it.

- Type: `null or string matching the pattern [a-zA-Z0-9@._+][a-zA-Z0-9@._+-]*`
- Default: `null`

### `systemd.services.<name>.reloadFiles`

Like `restartFiles`, but for `reloadTriggers` and a reload.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.services.<name>.reloadTriggers`

Values whose change reloads the running unit. A restart for `restartTriggers`
takes precedence. With `restartIfChanged = false`, a change of the unit file reloads it too.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.services.<name>.requires`

Units that this unit requires.

- Type: `list of string`
- Default: `[ ]`

### `systemd.services.<name>.restartFiles`

Names of `environment.etc` entries that the unit reads when it starts.
The content of each enabled one comes first in `restartTriggers`. On Arch, the repair of an entry
whose content drifted restarts the running unit too.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.services.<name>.restartIfChanged`

Whether a change of an authored unit file, or on Arch an upgrade of the unit's `package`, restarts the running unit.

- Type: `boolean`
- Default: `true`

### `systemd.services.<name>.restartTriggers`

Values whose change restarts the running unit, such as the text of its configuration files.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.services.<name>.serviceConfig`

`[Service]` keys. A list repeats its key. An empty string resets it.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.services.<name>.unitConfig`

More `[Unit]` keys. A list repeats its key.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.services.<name>.wantedBy`

Targets that want an authored unit. Forma enables and starts an authored unit only when this is set.

- Type: `list of string`
- Default: `[ ]`

### `systemd.services.<name>.wants`

Units that this unit wants.

- Type: `list of string`
- Default: `[ ]`

### `systemd.sockets`

System socket units by name without the `.socket` suffix. They render into `systemd.units`.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `systemd.sockets.<name>.adopt`

Whether Forma replaces an existing unit file that differs and that it does not record. Forma saves the original.

- Type: `boolean`
- Default: `false`

### `systemd.sockets.<name>.after`

Units that this unit starts after.

- Type: `list of string`
- Default: `[ ]`

### `systemd.sockets.<name>.before`

Units that this unit starts before.

- Type: `list of string`
- Default: `[ ]`

### `systemd.sockets.<name>.description`

The unit description.

- Type: `null or string`
- Default: `null`

### `systemd.sockets.<name>.enable`

Whether Forma manages this unit. A disabled unit is withdrawn like a removed one.

- Type: `boolean`
- Default: `true`

### `systemd.sockets.<name>.overrideStrategy`

`asfile` writes the whole unit. `asDropin` writes `<unit>.d/overrides.conf`
over the packaged unit, or no file without unit options. It never enables,
starts or stops the unit. Its restart and reload options apply while the unit runs.

- Type: `one of "asfile", "asDropin"`
- Default: `"asfile"`

### `systemd.sockets.<name>.package`

Declared Arch package that supplies this unit. A plan can preview its unit before installing it.

- Type: `null or string matching the pattern [a-zA-Z0-9@._+][a-zA-Z0-9@._+-]*`
- Default: `null`

### `systemd.sockets.<name>.reloadFiles`

Like `restartFiles`, but for `reloadTriggers` and a reload.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.sockets.<name>.reloadTriggers`

Values whose change reloads the running unit. A restart for `restartTriggers`
takes precedence. With `restartIfChanged = false`, a change of the unit file reloads it too.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.sockets.<name>.requires`

Units that this unit requires.

- Type: `list of string`
- Default: `[ ]`

### `systemd.sockets.<name>.restartFiles`

Names of `environment.etc` entries that the unit reads when it starts.
The content of each enabled one comes first in `restartTriggers`. On Arch, the repair of an entry
whose content drifted restarts the running unit too.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.sockets.<name>.restartIfChanged`

Whether a change of an authored unit file, or on Arch an upgrade of the unit's `package`, restarts the running unit.

- Type: `boolean`
- Default: `true`

### `systemd.sockets.<name>.restartTriggers`

Values whose change restarts the running unit, such as the text of its configuration files.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.sockets.<name>.socketConfig`

`[Socket]` keys. A list repeats its key. An empty string resets it.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.sockets.<name>.unitConfig`

More `[Unit]` keys. A list repeats its key.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.sockets.<name>.wantedBy`

Targets that want an authored unit. Forma enables and starts an authored unit only when this is set.

- Type: `list of string`
- Default: `[ ]`

### `systemd.sockets.<name>.wants`

Units that this unit wants.

- Type: `list of string`
- Default: `[ ]`

### `systemd.timers`

System timer units by name without the `.timer` suffix. They render into `systemd.units`.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `systemd.timers.<name>.adopt`

Whether Forma replaces an existing unit file that differs and that it does not record. Forma saves the original.

- Type: `boolean`
- Default: `false`

### `systemd.timers.<name>.after`

Units that this unit starts after.

- Type: `list of string`
- Default: `[ ]`

### `systemd.timers.<name>.before`

Units that this unit starts before.

- Type: `list of string`
- Default: `[ ]`

### `systemd.timers.<name>.description`

The unit description.

- Type: `null or string`
- Default: `null`

### `systemd.timers.<name>.enable`

Whether Forma manages this unit. A disabled unit is withdrawn like a removed one.

- Type: `boolean`
- Default: `true`

### `systemd.timers.<name>.overrideStrategy`

`asfile` writes the whole unit. `asDropin` writes `<unit>.d/overrides.conf`
over the packaged unit, or no file without unit options. It never enables,
starts or stops the unit. Its restart and reload options apply while the unit runs.

- Type: `one of "asfile", "asDropin"`
- Default: `"asfile"`

### `systemd.timers.<name>.package`

Declared Arch package that supplies this unit. A plan can preview its unit before installing it.

- Type: `null or string matching the pattern [a-zA-Z0-9@._+][a-zA-Z0-9@._+-]*`
- Default: `null`

### `systemd.timers.<name>.reloadFiles`

Like `restartFiles`, but for `reloadTriggers` and a reload.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.timers.<name>.reloadTriggers`

Values whose change reloads the running unit. A restart for `restartTriggers`
takes precedence. With `restartIfChanged = false`, a change of the unit file reloads it too.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.timers.<name>.requires`

Units that this unit requires.

- Type: `list of string`
- Default: `[ ]`

### `systemd.timers.<name>.restartFiles`

Names of `environment.etc` entries that the unit reads when it starts.
The content of each enabled one comes first in `restartTriggers`. On Arch, the repair of an entry
whose content drifted restarts the running unit too.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.timers.<name>.restartIfChanged`

Whether a change of an authored unit file, or on Arch an upgrade of the unit's `package`, restarts the running unit.

- Type: `boolean`
- Default: `true`

### `systemd.timers.<name>.restartTriggers`

Values whose change restarts the running unit, such as the text of its configuration files.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.timers.<name>.timerConfig`

`[Timer]` keys. A list repeats its key. An empty string resets it.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.timers.<name>.unitConfig`

More `[Unit]` keys. A list repeats its key.

- Type: `attribute set of (boolean or signed integer or string or list of string)`
- Default: `{ }`

### `systemd.timers.<name>.wantedBy`

Targets that want an authored unit. Forma enables and starts an authored unit only when this is set.

- Type: `list of string`
- Default: `[ ]`

### `systemd.timers.<name>.wants`

Units that this unit wants.

- Type: `list of string`
- Default: `[ ]`

### `systemd.units`

System units by full name, such as `demo.service` or `libvirtd.socket`.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `systemd.units.<name>.adopt`

Whether Forma replaces an existing unit file that differs and that it does not record. Forma saves the original.

- Type: `boolean`
- Default: `false`

### `systemd.units.<name>.enable`

Whether Forma manages this unit. A disabled unit is withdrawn like a removed one.

- Type: `boolean`
- Default: `true`

### `systemd.units.<name>.overrideStrategy`

`asfile` writes the whole unit. `asDropin` writes `<unit>.d/overrides.conf`
over the packaged unit, or no file without unit options. It never enables,
starts or stops the unit. Its restart and reload options apply while the unit runs.

- Type: `one of "asfile", "asDropin"`
- Default: `"asfile"`

### `systemd.units.<name>.package`

Declared Arch package that supplies this unit. A plan can preview its unit before installing it.

- Type: `null or string matching the pattern [a-zA-Z0-9@._+][a-zA-Z0-9@._+-]*`
- Default: `null`

### `systemd.units.<name>.reloadFiles`

Like `restartFiles`, but for `reloadTriggers` and a reload.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.units.<name>.reloadTriggers`

Values whose change reloads the running unit. A restart for `restartTriggers`
takes precedence. With `restartIfChanged = false`, a change of the unit file reloads it too.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.units.<name>.restartFiles`

Names of `environment.etc` entries that the unit reads when it starts.
The content of each enabled one comes first in `restartTriggers`. On Arch, the repair of an entry
whose content drifted restarts the running unit too.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "demo.conf"
  ]
  ```

### `systemd.units.<name>.restartIfChanged`

Whether a change of an authored unit file, or on Arch an upgrade of the unit's `package`, restarts the running unit.

- Type: `boolean`
- Default: `true`

### `systemd.units.<name>.restartTriggers`

Values whose change restarts the running unit, such as the text of its configuration files.

- Type: `list of anything`
- Default: `[ ]`

### `systemd.units.<name>.text`

Unit file content. Without it, Forma enables and starts the packaged unit.

- Type: `null or string`
- Default: `null`

### `systemd.units.<name>.wantedBy`

Targets that want an authored unit. Forma enables and starts an authored unit only when this is set.

- Type: `list of string`
- Default: `[ ]`

### `systemd.user.enabledUnits`

Packaged user units to enable for the deployment user.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "openrazer-daemon.service"
  ]
  ```

## `time`

### `time.enable`

Whether to enable time zone management.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `time.timeZone`

Time zone, as a zoneinfo name such as `Europe/Berlin`.

- Type: `string matching the pattern [A-Za-z0-9_+-]+(/[A-Za-z0-9_+-]+)*`
- Default: `"UTC"`

## `users`

### `users.groups`

System groups that systemd-sysusers creates, keyed by name. Withdrawal keeps the group.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `users.systemUsers`

System accounts that systemd-sysusers creates, keyed by name. They get no home composition. Withdrawal disables an account and keeps it.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `users.systemUsers.<name>.description`

The GECOS field of the system account.

- Type: `string matching the pattern [^:%"\\[:cntrl:]]*`
- Default: `""`

### `users.systemUsers.<name>.group`

Primary group of the system account. It must be a `users.groups` entry.

- Type: `string`
- Default: none

### `users.systemUsers.<name>.home`

Home directory of the system account: `/` or a normalized absolute path.

- Type: `string matching the pattern /|(/[A-Za-z0-9_+-][A-Za-z0-9._+-]*)+`
- Default: `"/"`

### `users.users`

Human login accounts, keyed by user name. On Arch they must exist before deployment. NixOS creates them.

- Type: `attribute set of (submodule)`
- Default: `{ }`

### `users.users.<name>.admin`

Whether this login account is an administrator.

- Type: `boolean`
- Default: `false`

### `users.users.<name>.description`

Login account description (the GECOS field).

- Type: `string`
- Default: none

### `users.users.<name>.development`

Local worktrees that the account develops in place.

- Type: `submodule`
- Default: `{ }`

### `users.users.<name>.development.hyprlandPath`

Absolute path to a writable Hyprland checkout with Forma's bundled configuration layout.

- Type: `null or string matching the pattern /.*`
- Default: `null`

### `users.users.<name>.development.links`

Home files linked to local paths, keyed by their path relative to the home directory. Each link replaces the declared source of its target, so an edit applies without a deployment.

- Type: `attribute set of string matching the pattern /.*`
- Default: `{ }`
- Example:

  ```nix
  {
    ".config/ghostty" = "/home/alice/src/dotfiles/ghostty";
    ".p10k.zsh" = "/home/alice/src/forma/files/home/.p10k.zsh";
  }
  ```

### `users.users.<name>.development.neovimPath`

Absolute path to a local Neovim configuration worktree, linked instead of a source.

- Type: `null or string matching the pattern /.*`
- Default: `null`

### `users.users.<name>.development.skillsPath`

Absolute path to a local checkout of the abnertu skills repository. Each selected skill of the `abnertu` bundle links into it instead of the locked source.

- Type: `null or string matching the pattern /.*`
- Default: `null`

### `users.users.<name>.groups`

Additional native groups of the login account.

- Type: `list of string matching the pattern [a-z][a-z0-9_-]*`
- Default: `[ ]`

### `users.users.<name>.home`

Home Manager overrides merged after the reusable configuration.

- Type: `module`
- Default: `{ }`

### `users.users.<name>.homeDirectory`

Login home: named path segments under /home.

- Type: `string matching the pattern /home/[a-zA-Z0-9_-]+(/[a-zA-Z0-9_-]+)*`
- Default: none

### `users.users.<name>.homeModules`

Additional Home Manager modules for this account.

- Type: `list of absolute path`
- Default: `[ ]`

### `users.users.<name>.modules.graphical-session.enable`

Whether to enable the systemd user services of the Hyprland session.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.modules.hyprland.enable`

Whether to enable the Hyprland configuration and its UWSM entry point.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.modules.noctalia-config.enable`

Whether to enable the reviewed Noctalia preferences and the noctalia sync tool.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.modules.noctalia-storage.enable`

Whether to enable Noctalia's file-based key storage.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.profiles.base.enable`

Whether to enable the base shell, Git and command-line tools.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.profiles.dev.enable`

Whether to enable the development tools: Neovim, Herdr, GitHub CLI, Node.js and Git credentials.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.profiles.workstation.enable`

Whether to enable the desktop application settings. They apply only when the desktop is enabled.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `users.users.<name>.profiles.workstation-tools.enable`

Whether to enable extra workstation apps for image editing, recording, calculation, and media playback.

- Type: `boolean`
- Default: `false`
- Example: `true`

### `users.users.<name>.sources`

Configuration sources that replace Forma's defaults for this account.

- Type: `submodule`
- Default: `{ }`

### `users.users.<name>.sources.hyprland`

Hyprland configuration source projected into ~/.config. Null uses Forma's bundled configuration.

- Type: `null or absolute path`
- Default: `null`

### `users.users.<name>.sources.neovim`

Neovim configuration source projected into ~/.config. Null uses Forma's pinned input.

- Type: `null or absolute path`
- Default: `null`

### `users.users.<name>.stateVersion`

Home Manager compatibility version. Keep it fixed through routine updates.

- Type: `string matching the pattern [0-9]{2}\.[0-9]{2}`
- Default: none

## `virtualization`

### `virtualization.enable`

Whether to enable virtualization.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `virtualization.kvm.enable`

Whether to enable KVM virtual machines through libvirt and QEMU.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `virtualization.kvm.gui.enable`

Whether to enable virt-manager with local libvirt management.

- Type: `boolean`
- Default: `true`
- Example: `true`

### `virtualization.podman.enable`

Whether to enable rootless Podman containers.

- Type: `boolean`
- Default: `true`
- Example: `true`

## Home options

Set these options in `users.users.<name>.home` of a login account.

### `users.users.<name>.home.workstation.fcitx5.globalOptions`

Sections of fcitx5's global config that differ from its defaults, as fcitx5 itself writes them.

- Type: `attribute set of attribute set of string`
- Default: `{ }`
- Example:

  ```nix
  {
    Behavior = {
      PreeditEnabledByDefault = "False";
    };
  }
  ```

### `users.users.<name>.home.workstation.fcitx5.inputMethods`

Input methods of the default group, starting with the keyboard layout used while the input method is off. Empty leaves fcitx5's configuration unmanaged.

- Type: `list of string`
- Default: `[ ]`
- Example:

  ```nix
  [
    "keyboard-us"
    "chewing"
  ]
  ```

### `users.users.<name>.home.workstation.noctalia.preferencesFile`

Reviewed Noctalia preferences that override Forma's public defaults. Null uses the defaults alone.

- Type: `null or absolute path`
- Default: `null`
