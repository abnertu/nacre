# Nacre

Declare an Arch Linux or NixOS machine in one typed Nix policy. Each deployment makes the system match the declaration, including removals.

[![Validate](https://github.com/abnertu/nacre/actions/workflows/validate.yml/badge.svg?branch=main)](https://github.com/abnertu/nacre/actions/workflows/validate.yml?query=branch%3Amain)
[![Release](https://img.shields.io/github/v/release/abnertu/nacre)](https://github.com/abnertu/nacre/releases/latest)
[![Arch Linux](https://img.shields.io/badge/Arch_Linux-1793D1?logo=archlinux&logoColor=white)](https://archlinux.org/)

![Show the declared file and service, build, plan, switch, plan again and probe both](docs/assets/demo.gif)

A commit declares one file and one service. `nacre build` builds that declaration, and `nacre switch` deploys it.

![Revert the declaration, plan, switch, probe both and plan again](docs/assets/demo-withdraw.gif)

A revert of that commit withdraws both, and the next plan is empty.

Both recordings run in a disposable Arch container, which has no kernel of its own.
Dependencies were cached, and the base packages were installed before the recording.

## What it does

- One typed policy describes an Arch Linux or NixOS machine. Other distributions are out of scope.
- [Nix](https://nixos.org/) validates the policy and builds a fixed deployment with its [Home Manager](https://github.com/nix-community/home-manager) generation.
- On Arch, adapters converge packages, files, units, accounts and settings. Then that exact home activates.
- A removed declaration returns its resource to the state before Nacre.
- Machine policy lives in a separate flake. Credentials and mutable application data stay outside Git and the Nix store.

The `minimal`, `runner` and `workstation` roles give the baselines. NixOS runs the `minimal` and `workstation` roles.

![Desktop preview](docs/assets/preview.png)

The `workstation` role: Hyprland with the Noctalia shell.

## Install

Install with this command:

```bash
bash <(curl -fsSL https://github.com/abnertu/nacre/releases/latest/download/install.sh)
```

[Install](docs/install.md) gives the procedure for each path, unattended setup, backup and restore.

## Usage

Edit the machine flake in `~/.config/nacre`. Then deploy the change:

```bash
nacre plan    # list each change; change nothing
nacre switch  # build the deployment, converge the system, activate the home
```

A routine switch installs no package. Run `nacre upgrade system` to install and upgrade packages.
To withdraw a resource, remove its declaration and switch again.
`nacre status` and `nacre checkhealth` report the state of the machine.
[Operation](docs/operation.md) describes each command, failures and recovery.

## Documentation

| Guide | Use it for |
| --- | --- |
| [Install](docs/install.md) | Install, back up and restore a machine |
| [Operation](docs/operation.md) | Plan, switch, upgrade, uninstall and recover |
| [Configuration](docs/configuration.md) | The machine flake, roles, features, users and homes |
| [Native files](docs/native-files.md) | Files under `/etc`, system units and machine extensions |
| [System settings](docs/system-settings.md) | Native settings, kernel settings, GRUB, PowerPanel and the hotspot |
| [Firewall](docs/firewall.md) | The nftables firewall, its rules, logging and troubleshooting |
| [Packages](docs/packages.md) | Add, withdraw and hold packages |
| [Desktop](docs/desktop.md) | Session, themes, application settings, Noctalia and Hyprland sources |
| [Local AI](docs/ai.md) | Prepare models and serve loopback APIs |
| [GitLab Runner](docs/gitlab-runner.md) | Declare Runner instances and manage their deployment boundary |
| [NixOS](docs/nixos.md) | Run a machine on NixOS |
| [Development](docs/development.md) | Container test, native Runner test and generated references |

The [option](docs/reference/options.md), [CLI](docs/reference/cli.md) and [package](docs/reference/packages.md) references are generated from the code.
[CONTEXT.md](CONTEXT.md) explains composition and ownership. [CHANGELOG.md](CHANGELOG.md) records releases.

## License

Copyright (C) 2026 abner.

Nacre is free software under the GNU General Public License, version 3 or (at your option) any later version (GPL-3.0-or-later). See [LICENSE](LICENSE).

Probe line for a CI path filter test.
