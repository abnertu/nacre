# Configuration

A machine flake calls `nacre.lib.mkFlake` with its modules. Installation starts with one `configuration.nix`. Imported machine files can define baselines with `lib.mkDefault`. Ordinary definitions override those baselines regardless of import order. Unknown options, wrong types and invalid combinations fail during evaluation.

```nix
{ ... }:
{
  imports = [ ./hosts/box ];
  networking.firewall.enable = false;
  services.fstrim.enable = false;
  time.timeZone = "UTC";
}
```

Before you build, inspect the normalized policy:

```bash
nix eval .#lib.configuration.networking.hostname.name
nix eval --json .#lib.configuration.networking.firewall
```

`lib.configuration` fails on an invalid configuration, as each build does. The error lists each failed assertion.

## Roles

`minimal` supplies the core system, shell and development tools. `workstation`, the default, adds Hyprland, Sunshine, Vesktop and Vicinae. Role baselines yield to machine defaults and ordinary overrides.

`runner` enables GitLab Runner and Podman, with desktop and KVM tools disabled. Declare public instance files before building this role. Read the [Runner guide](gitlab-runner.md#runner-role) for installation.

A deployment has the name `<hostname>-<role>`. It is also available as `#deployment`.

## Options

| Change | Namespace |
| --- | --- |
| Network, AP, firewall, hostname | `networking` |
| Locale, timezone, console | `i18n`, `time`, `console` |
| Native services and AI | `services`, `programs.ai` |
| Hardware and virtualization | `hardware`, `virtualization` |
| Kernel modules and sysctl | `boot.kernelModules`, `boot.kernel.sysctl` |
| Arguments for an installed GRUB menu | `boot.grub.kernelParams` |
| Managed Nix daemon block | `nix.settings` |
| Additional native packages | `packages.extra.pacman`, `packages.extra.aur` |
| Held upgrades | `packages.hold` |
| Desktop and home programs | `desktop`, `programs`, `users.users.<name>.home` |

Set `hardware.cpu.microcode` to `"amd"` or `"intel"` to manage the native CPU microcode package.
An existing AMD host that used the graphics setting to select microcode needs a CPU declaration.

When you disable an Arch feature, Nacre keeps its packages, services, registrations and data. It withdraws the feature's [files under /etc](#files-under-etc). Home Manager still activates the newly declared home.

`packages.exclude = [ "yt-dlp" ];` stops Nacre from installing a default package. Each feature lists required and default packages. A required package is one that a Nacre unit, session or configuration file starts or loads. Excluding a required package, a name that no feature offers as a default, or a name in `packages.extra` fails evaluation. Exclusion never removes an installed package; run `pacman -Rns` for that.

`packages.hold = [ "ghostty" ];` excludes installed packages from Nacre's pacman and AUR upgrades. Missing held packages still install. Dependency resolution can fail if another package needs a newer version. Manual pacman operations ignore this declaration. Remove the hold to resume upgrades.

Features declare the kernel settings that they need. Nacre loads the declared modules before it starts system units. Bluetooth enables the `bluetooth` module. Virtualization loads `bridge`, `br_netfilter` and `veth` and enables IPv4 and IPv6 forwarding and bridge filtering. The hotspot and Tailscale enable IPv4 forwarding. A service outside Nacre that needs forwarding, such as Docker, needs its own `boot.kernel.sysctl` keys. Change the kernel settings with these options.

- Override a sysctl key.
- Set a key to `null` to withdraw management.
- Replace the module list with `lib.mkForce`.

## Files under /etc

`environment.etc.<name>` declares a file or a symlink under `/etc`. The name is relative to `/etc`:

```nix
environment.etc."sudoers.d/50-alice" = {
  text = "alice ALL=(ALL) NOPASSWD: /usr/bin/systemctl\n";
  mode = "0440";
};
environment.etc."ssh/sshd_config.d/50-local.conf".source = ./files/sshd-local.conf;
environment.etc."resolv.conf" = {
  target = "/run/systemd/resolve/stub-resolv.conf";
  adopt = true;
};
```

| Option | Behavior |
| --- | --- |
| `text`, `source`, `target` | The content: text, the bytes of a store file, or a symlink to an absolute native path. A definition with a higher priority wins. Equal priorities fail evaluation. |
| `mode` | Octal mode, `0644` by default. A symlink keeps the default. |
| `group` | Owning group, `root` by default. The owner is always root. A symlink keeps the default. |
| `adopt` | Replace an existing file or symlink that differs. Nacre saves the original. |
| `enable` | Set it to `false` to withdraw the file. |

Never put secrets in an entry. Its content lands in the Nix store and the deployment manifest.

A `source` is a Nix path or a store path with its context, and it may be binary. A `target` never points into `/nix/store`, so a garbage collection cannot break it. Nacre never follows a symlink. It compares the literal target, so a relative native link differs from an absolute declaration and needs `adopt = true`. A `source` or `target` cannot replace a path that an adapter reads as text, such as `sysctl.d` or the journald, logind and timesyncd configuration. Declare those with `text`.

Prefer a drop-in directory, such as `sshd_config.d`, to a whole file. A drop-in needs no adoption.

Nacre records each file that it writes. These rules apply:

- A file that Nacre created goes away when its declaration goes away.
- An adopted file gets its original back when its declaration goes away.
- An existing file or symlink that differs stops preflight until you set `adopt = true`. An identical one is adopted without it.
- A directory, FIFO or socket at a declared path stops preflight.
- A declared file that someone edited is written again.
- A withdrawn file that someone edited stops the deployment. Restore or delete it, or run `nacre forget file:<name>` to leave it unmanaged.

Built-in files use the same option. Override the NetworkManager files with a plain definition or `lib.mkDefault`. The kernel module, sysctl and PowerPanel files come from their typed options. Change `boot.kernelModules`, `boot.kernel.sysctl` or `services.powerpanel` instead.

Evaluation rejects absolute names, `.` and `..` components, nested entries and paths that another owner writes. The system settings, AI, the repository, managed blocks and account databases own reserved paths. An extension reserves the paths that its adapter writes with `arch.extensions.<name>.reservedPaths`.

## System units

`systemd.units.<unit>` declares a system unit by its full name. `systemd.services`, `systemd.timers`, `systemd.sockets` and `systemd.paths` declare typed units by name without the suffix. Nacre renders them into `systemd.units`:

```nix
systemd.services.backup = {
  description = "Nightly backup";
  after = [ "network-online.target" ];
  serviceConfig = {
    ExecStart = "/usr/bin/restic backup /srv";
    NoNewPrivileges = true;
  };
  wantedBy = [ "multi-user.target" ];
};
systemd.timers.backup = {
  timerConfig.OnCalendar = "daily";
  wantedBy = [ "timers.target" ];
};
systemd.units."libvirtd.socket" = { };
```

A unit without content is a packaged unit. Nacre enables it and keeps it running. A unit with `text`, or a typed unit with any rendered option, is an authored unit. Nacre writes it under `/etc/systemd/system`. A typed unit with only common options enables the packaged unit. `wantedBy` needs an authored unit, because a packaged unit or a drop-in keeps its own `[Install]`.

| Option | Behavior |
| --- | --- |
| `wantedBy` | Nacre enables and starts an authored unit only when a target wants it. |
| `package` | Name the declared Arch package that supplies a packaged unit. The plan can show its unit before installation. |
| `overrideStrategy` | `asDropin` writes `<unit>.d/overrides.conf` over the packaged unit. A drop-in never enables, starts or stops its unit. |
| `restartTriggers` | A change of these values restarts the running unit once. |
| `restartIfChanged` | Set it to `false` to keep a running unit when its file changes. |
| `unitConfig`, `serviceConfig`, `timerConfig`, `socketConfig`, `pathConfig` | Section keys. A list repeats its key. An empty string resets it. |

Nacre reloads systemd after each unit-file change. These rules apply when a declaration goes away:

- An authored unit stops, is disabled, and its file goes away.
- A drop-in goes away, and systemd reloads.
- A packaged unit keeps running. Nacre stops managing it.

A changed socket restarts with its service. Nacre stops the socket and the units that it triggers, then starts the socket and the units that ran. This interrupts the service, even when the service sets `restartIfChanged = false`. An `Accept=yes` socket restarts and keeps its open connections.

The desktop autologin is the drop-in `systemd.services."getty@tty1"`. It sets `restartIfChanged = false`, so a change never ends the running session.

Read [local AI](ai.md) before you select models, offload or context under `programs.ai.llama.models`.
Read [GitLab Runner](gitlab-runner.md) before you declare instances under `services.gitlabRunner`.

## Users and homes

`deployment.username` selects an existing login account declared in `users.users`. To select another user, change both declarations. Service accounts are [system accounts](#system-accounts) without home composition. Keep Home Manager's `stateVersion` fixed during routine updates.

Shared profiles provide shell, development tools, themes and default application configuration.

Enable `users.users.<name>.profiles.workstation-tools.enable` for the deployment user to add GIMP, OBS Studio, Qalculate and VLC to a graphical machine.
Use `packages.exclude` to omit an app from this profile.

Add personal settings with a machine-owned home module:

```nix
users.users.alice.homeModules = [ ./homes/alice/home.nix ];
```

```nix
# homes/alice/home.nix
{
  programs.git.settings.user.name = "Alice";
  xdg.configFile.ghostty = {
    source = ./files/ghostty;
    recursive = true;
  };
}
```

### Home module arguments

A home module receives two arguments from Nacre besides the Home Manager arguments:

- `nacreConfig` is the checked machine configuration, such as `nacreConfig.desktop.enable` or `nacreConfig.hardware.openrazer.active`.
- `user` is the login account. `user.profiles` lists its enabled profiles. `user.modules` lists its enabled home switches while the desktop is enabled.

The `capabilities`, `hardware`, `hostName` and `platform` arguments are gone. Replace them as in this example:

```nix
# Before: { lib, capabilities, hardware, ... }:
{ lib, nacreConfig, ... }:
{
  xdg.configFile.openrazer = lib.mkIf nacreConfig.hardware.openrazer.active {
    source = ./files/openrazer;
    recursive = true;
  };
  # Before: capabilities.programs.sunshine.enable
  xdg.configFile."sunshine/sunshine.conf" = lib.mkIf nacreConfig.programs.sunshine.enable {
    source = ./files/sunshine.conf;
  };
}
```

`hardware.openrazer` becomes `nacreConfig.hardware.openrazer.active`. `capabilities.tailscale` becomes `nacreConfig.services.tailscale.enable`. `hostName` becomes `nacreConfig.networking.hostname.name`.

Nacre sets these defaults at priority 1100, as roles do, so a plain home definition or `lib.mkDefault` replaces each one. Lists, such as `home.packages`, and the `.zprofile` text keep merging, so your definitions add to them. Select a reviewed [Noctalia snapshot](noctalia-config.md) to override the bundled preferences. Keep it at `homes/<user>/noctalia/config.toml` in the machine flake.

After you edit, run `nacre build`. Then review `nacre plan`.

## System accounts

`users.systemUsers` and `users.groups` declare system accounts and groups. Modules and machines can declare them. They get no home composition:

```nix
users.groups.backup = { };
users.systemUsers.backup = {
  group = "backup";
  description = "Nightly backup";
};
environment.etc."backup/key.conf" = {
  text = "repository = /srv/backup\n";
  group = "backup";
  mode = "0640";
};
```

Nacre writes `/etc/sysusers.d/60-nix-config.conf` and runs `systemd-sysusers` on that file only, before it writes `/etc` entries. An entry can then name the group. The shell is always `/usr/bin/nologin`. These rules apply:

- An existing account or group with a system ID is adopted. A system ID is at most `SYS_UID_MAX` or `SYS_GID_MAX` in `/etc/login.defs`, or 65534.
- An existing name with another ID, or an account with another primary group, stops preflight.
- An existing account with another description, home or shell also stops preflight. The error names each field.
- Nacre never changes an existing account. To change a field of an existing account, change the account with `usermod`, or change the declaration back.
- When a declaration goes away, Nacre stops managing the account or group, and the account or group stays.
- `nacre forget account:<name>` or `system-group:<name>` drops one record. A name that is still declared is adopted again on the next deployment.

## Machine extensions

Features and machine modules state native requirements through platform-neutral options:

- `packages.extra.pacman` and `packages.extra.aur` add packages.
- `deployment.groups` adds groups of the deployment user.
- `systemd.user.enabledUnits` enables packaged user units for the deployment user.
- `boot.kernel.sysctlModules` names the kernel module that supplies a sysctl key.
- `security.fileCapabilities` sets file capabilities on native executables.

Declare system units with [`systemd.units` and `systemd.services`](#system-units). Register privileged adapters under `arch.extensions`:

```nix
{ my-service }:
{ config, lib, ... }:
{
  options.services.myService.enable = lib.mkEnableOption "my service";
  config = lib.mkIf config.services.myService.enable {
    packages.extra.pacman = [ "podman" ];
    arch.extensions.my-service = {
      label = "my-service";
      adapter = ./adapter.py;
      manifest.executable = "${my-service.packages.x86_64-linux.default}/bin/my-service";
      requires = [ "ai" ];
      notReady = "run my-service-setup first";
      reservedPaths = [ "my-service/" ];
    };
    systemd.services.my-service = {
      serviceConfig.ExecStart = "${my-service.packages.x86_64-linux.default}/bin/my-service";
      wantedBy = [ "multi-user.target" ];
    };
  };
}
```

Nacre invokes `adapter MANIFEST PHASE` as root for `preflight`, `plan` and `converge`. Exit 20 means preparation has never completed. [nix-adapter](https://github.com/abnertu/nix-adapter) provides the base adapter classes. Extensions converge after built-in optional modules. Declare their units with `systemd.services` and their files with `environment.etc`, so the core adapter withdraws them. List the paths that the adapter writes itself in `reservedPaths`.

Set `arch.extensions.<name>.purge = true` when the adapter owns additional retirement work. The default is false. Each deployment records the adapter, manifest and Python of each extension under GC roots in `/nix/var/nix/gcroots/nacre/`. These rules apply:

- When an extension leaves the declaration, the next deployment runs its recorded purge phase, if it opted in. Then the record and roots go away.
- Purge invokes opted-in adapters before built-in retirement, in extension-name order. It does not check preparation readiness or dependencies.
- Every hook failure, including exit 20, stops the run. To drop a broken extension without retirement, run `nacre forget extension:<name>`.

Pass external inputs into the module from the `flake.nix` of the machine. `extraOutputs` exposes additional packages, apps and checks:

```nix
outputs = { nacre, my-service, ... }: nacre.lib.mkFlake {
  modules = [ ./configuration.nix (import ./modules/my-service.nix { inherit my-service; }) ];
  extraOutputs.packages.x86_64-linux.my-service = my-service.packages.x86_64-linux.default;
};
```
