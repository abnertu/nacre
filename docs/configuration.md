# Configuration

A machine flake calls `nacre.lib.mkFlake` with its modules. Installation starts with one `configuration.nix`. The [option reference](reference/options.md) lists every option with its type, default and description.

Imported machine files can define baselines with `lib.mkDefault`. Ordinary definitions override those baselines regardless of import order. Unknown options, wrong types and invalid combinations fail during evaluation.

```nix
{ ... }:
{
  imports = [ ./hosts/box ];
  role = "workstation";
  networking.firewall.enable = false;
  time.timeZone = "UTC";
  users.users.alice.home.programs.git.settings.init.defaultBranch = "main";
}
```

Before you build, inspect the normalized policy:

```bash
nix eval .#lib.configuration.networking.hostname.name
nix eval --json .#lib.configuration.networking.firewall
```

`lib.configuration` fails on an invalid configuration, as each build does. The error lists each failed assertion.

After you edit, run `nacre build`. Then review `nacre plan`.

Files under `/etc`, system units and machine extensions are in [native files](native-files.md).

## Roles

`role` selects a baseline. Role baselines yield to machine defaults and ordinary overrides.

- `minimal` supplies the core system, shell and development tools.
- `workstation` adds Hyprland through UWSM, Noctalia, Sunshine, Vesktop, Vicinae and shared desktop configuration.
- `runner` enables rootless GitLab Runner instances and Podman, with desktop and KVM tools disabled. Declare public instance files before you build this role. Read the [Runner role](gitlab-runner.md#runner-role) for installation.

A deployment has the name `<hostname>-<role>`. It is also available as `#deployment`.

## Features

Optional features include local AI, virtualization, a NetworkManager hotspot and machine-owned adapters. The [fixture machine](../checks/fixtures/configuration.nix) shows the full configuration. Read the guide of a feature before you enable it:

| Feature | Guide |
| --- | --- |
| Packages, their managers and holds | [Packages](packages.md) |
| Native settings, kernel settings, PowerPanel and the hotspot | [System settings](system-settings.md) |
| Firewall ports, trusted interfaces and forwarding | [Firewall](firewall.md) |
| Desktop session, themes and Noctalia | [Desktop](desktop.md) |
| llama.cpp models, offload and context under `programs.ai.llama.models` | [Local AI](ai.md) |
| Herdr, `pcw` and services for each Git worktree | [Herdr](herdr.md) |
| Instances under `services.gitlabRunner` | [GitLab Runner](gitlab-runner.md) |

When you disable a feature, the next `nacre switch` withdraws what the feature declared. Its [files under /etc](native-files.md#files-under-etc), units and native settings return to their state before Nacre. `nacre upgrade system` removes the packages that Nacre installed for it, as [Limits](packages.md#limits) describes. Registrations, credentials and data stay. Home Manager activates the newly declared home.

## Users and homes

`deployment.username` selects an existing login account declared in `users.users`. To select another user, change both declarations. Service accounts are [system accounts](#system-accounts) without home composition.

Shared profiles provide shell, development tools, themes and default application configuration.
A profile selects configuration for one account. The machine installs the [packages](packages.md#required-and-default-packages) of each selected profile, for all accounts.
Enable `users.users.<name>.profiles.workstation-tools.enable` for the deployment user to add GIMP, OBS Studio, Qalculate and VLC to a graphical machine.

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

Nacre sets its home defaults at priority 1100, as roles do. A plain home definition or `lib.mkDefault` replaces each one. Lists, such as `home.packages`, and the `.zprofile` text keep merging, so your definitions add to them. To override the bundled Noctalia preferences, select a [reviewed snapshot](desktop.md#noctalia-preferences).

### Home module arguments

A home module receives two arguments from Nacre besides the Home Manager arguments:

- `nacreConfig` is the checked machine configuration, such as `nacreConfig.desktop.enable` or `nacreConfig.hardware.openrazer.active`.
- `user` is the login account. `user.profiles` lists its enabled profiles. `user.modules` lists its enabled home switches while the desktop is enabled.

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
- Nacre changes only the expiry date of an existing account. To change a field of an existing account, change the account with `usermod`, or change the declaration back.
- When an account declaration goes away, Nacre disables the account: it sets the expiry date to day 1. The account, its UID and its files stay.
- When the declaration returns, Nacre clears that expiry date.
- When a group declaration goes away, Nacre stops managing the group, and the group stays.
- `nacre forget account:<name>` or `system-group:<name>` drops one record. A name that is still declared is adopted again on the next deployment.
