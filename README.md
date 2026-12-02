# Nacre

Declarative installation and deployment of Arch Linux and NixOS machines from one typed Nix policy.

[![Validate](https://github.com/abnertu/nacre/actions/workflows/validate-deployment.yml/badge.svg?branch=main)](https://github.com/abnertu/nacre/actions/workflows/validate-deployment.yml?query=branch%3Amain)
[![Release](https://img.shields.io/github/v/release/abnertu/nacre)](https://github.com/abnertu/nacre/releases/latest)
[![Arch Linux](https://img.shields.io/badge/Arch_Linux-1793D1?logo=archlinux&logoColor=white)](https://archlinux.org/)

Nacre manages Arch Linux and NixOS machines from one typed policy. NixOS supports the `minimal` role. Other distributions are out of scope.

[Nix](https://nixos.org/) validates typed policy and builds a fixed deployment with its [Home Manager](https://github.com/nix-community/home-manager) generation. Arch adapters converge native state before that exact home activates. Machine policy lives in a separate flake that follows Nacre. Credentials and mutable application data stay outside Git and the Nix store.

![Desktop preview](docs/assets/preview.png)

![Current machine version, status and build](docs/assets/demo.gif)

Recorded from the current machine. Personal identifiers are redacted; timing is edited for readability.
See the [recording sources](docs/assets/demo/README.md).

## Install

Install with this command:

```bash
bash <(curl -fsSL https://github.com/abnertu/nacre/releases/latest/download/install.sh)
```

[Install](docs/install.md) gives the procedure for each path, unattended setup, backup and restore.

## Documentation

| Guide | Use it for |
| --- | --- |
| [Install](docs/install.md) | Install, back up and restore a machine |
| [Operation](docs/operation.md) | Plan, switch, upgrade, purge and recover |
| [Configuration](docs/configuration.md) | The machine flake, roles, features, users and homes |
| [Native files](docs/native-files.md) | Files under `/etc`, system units and machine extensions |
| [System settings](docs/system-settings.md) | Native settings, kernel settings, GRUB, PowerPanel and the hotspot |
| [Firewall](docs/firewall.md) | The nftables firewall, its rules, logging and troubleshooting |
| [Packages](docs/packages.md) | Add, withdraw and hold packages, and change their source |
| [Desktop](docs/desktop.md) | Session, themes, application settings, Noctalia and Hyprland sources |
| [Local AI](docs/ai.md) | Prepare models and serve loopback APIs |
| [GitLab Runner](docs/gitlab-runner.md) | Declare Runner instances and manage their deployment boundary |
| [NixOS](docs/nixos.md) | Run the minimal role on NixOS |
| [Migration](docs/migration.md) | Migrate machines of older versions |
| [Development](docs/development.md) | Container test, native Runner test and generated references |

The [option](docs/reference/options.md), [CLI](docs/reference/cli.md) and [package](docs/reference/packages.md) references are generated from the code.
[CONTEXT.md](CONTEXT.md) explains composition and ownership. [CHANGELOG.md](CHANGELOG.md) records releases.
