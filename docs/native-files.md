# Native files

This guide covers files under `/etc`, system units and machine extensions. The [option reference](reference/options.md) lists their options.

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
| `mode` | A symlink keeps the default. |
| `group` | The owner is always root. A symlink keeps the default. |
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

A unit without content is a packaged unit. Nacre records whether it was enabled and active, then enables it and keeps it running. A unit with `text`, or a typed unit with any rendered option, is an authored unit. Nacre writes it under `/etc/systemd/system`. A typed unit with only common options enables the packaged unit. `wantedBy` needs an authored unit, because a packaged unit or a drop-in keeps its own `[Install]`.

| Option | Behavior |
| --- | --- |
| `wantedBy` | Nacre enables and starts an authored unit only when a target wants it. |
| `package` | Name the declared Arch package that supplies a packaged unit. The plan can show its unit before installation. `nacre upgrade system` restarts the running unit after this package changes when `restartIfChanged` is `true`. |
| `overrideStrategy` | `asDropin` writes `<unit>.d/overrides.conf` over the packaged unit. A drop-in never enables, starts or stops its unit. |
| `restartTriggers` | A change of these values restarts the running unit once. |
| `restartIfChanged` | Set it to `false` to keep a running unit when its file changes. On Arch, `false` also keeps a running packaged unit through an upgrade of its `package`. |
| `reloadTriggers` | A change of these values reloads the running unit once. A restart takes precedence. With `restartIfChanged = false`, a changed unit file reloads the unit too. |
| `unitConfig`, `serviceConfig`, `timerConfig`, `socketConfig`, `pathConfig` | Section keys. A list repeats its key. An empty string resets it. |

Nacre reloads systemd after each unit-file change. These rules apply when a declaration goes away:

- An authored unit stops, is disabled, and its file goes away.
- A drop-in goes away, and systemd reloads.
- A packaged unit returns to its state before Nacre. Nacre disables it, stops it, or both, when it was disabled or inactive before. `nacre plan` lists each change.
- A packaged unit with reload triggers that keeps running reloads after the withdrawn files go away. Thus it drops the withdrawn configuration. `nacre plan` lists the reload.

A changed socket restarts with its service. Nacre stops the socket and the units that it triggers, then starts the socket and the units that ran. This interrupts the service, even when the service sets `restartIfChanged = false`. An `Accept=yes` socket restarts and keeps its open connections.

The desktop autologin is the drop-in `systemd.services."getty@tty1"`. It sets `restartIfChanged = false`, so a change never ends the running session.

## Machine extensions

Features and machine modules state native requirements through platform-neutral options:

- `packages.<name>` adds a [package](packages.md).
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
    packages.podman = { };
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

Set `arch.extensions.<name>.purge = true` when the adapter has more withdrawal work. Each deployment records the adapter, manifest and Python of each extension under GC roots in `/nix/var/nix/gcroots/nacre/`. These rules apply:

- When an extension leaves the declaration, the next deployment runs its recorded purge phase, if it opted in. Then the record and roots go away.
- Uninstall runs the purge phase of opted-in adapters before it withdraws the built-in resources, in extension-name order. It does not check preparation readiness or dependencies.
- Every hook failure, including exit 20, stops the run. To drop a broken extension without its purge phase, run `nacre forget extension:<name>`.

Pass external inputs into the module from the `flake.nix` of the machine. `extraOutputs` exposes additional packages, apps and checks:

```nix
outputs = { nacre, my-service, ... }: nacre.lib.mkFlake {
  modules = [ ./configuration.nix (import ./modules/my-service.nix { inherit my-service; }) ];
  extraOutputs.packages.x86_64-linux.my-service = my-service.packages.x86_64-linux.default;
};
```
