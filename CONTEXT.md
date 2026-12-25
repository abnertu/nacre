# Composition model

Nacre evaluates machine policy into a fixed deployment with the selected Home Manager generation. Arch adapters reconcile native state first. Then that exact home activates.

| Boundary | Owner | Contract |
| --- | --- | --- |
| Public policy | `lib/configuration-options.nix`, `modules/*/module.nix` | Typed options, defaults, assertions and native contributions |
| Role | `roles/` | `minimal`, `runner` and `workstation` baselines at priority 1100 |
| Machine | A separate flake based on `templates/machine/` | Identity, existing login accounts, hardware, features and personal home modules |
| Packages | `modules/packages/` | The `packages.<name>` option, the catalog, the inventory option and the platform-neutral resolution |
| Package inventories | Each feature module, `profiles/*/packages.nix` | The logical names that a feature or profile lists as required or default |
| Platform | `platforms/arch/`, Arch adapters built on [nix-adapter](https://github.com/abnertu/nix-adapter) | Arch package names and managers, native files, system accounts, services and privileged adapters |
| NixOS platform | `platforms/nixos/` | The NixOS module that realizes the checked configuration, the embedded homes and the deployment program |
| Firewall | `modules/firewall/` | The `inet nacre` nftables table and its units on both platforms; features add rules through `networking.firewall` |
| Feature realization on NixOS | Each feature module, through `nixos.modules` | The NixOS module of a feature that needs D-Bus, polkit or udev wiring |
| Home | `profiles/`, `lib/home/`, the home parts in `modules/default.nix`, applied by Home Manager | The catalog's Home Manager packages, static configuration and user services |
| Hyprland startup | UWSM | The Hyprland session entry point |
| Runtime preparation | Operator and feature preparation commands | Credentials, mutable data, native builds and model downloads |

`lib/mk-flake.nix` gives each machine fixed output names, including `#deployment`, `#nacre` and `lib.configuration`. Nacre applies it to `checks/fixtures`. The fixture enables features without the data of a real machine.

`lib/eval-configuration.nix` combines the explicit feature registry, each platform module and the machine modules. A platform module applies only when `deployment.platform` selects it. The result is checked only after all cross-field assertions hold. Feature modules state group memberships, units, kernel modules and file capabilities through platform-neutral options. Their package inventories name logical packages through `packageInventory`. The package feature resolves them with the machine's `packages` entries into one platform-neutral result. The Arch platform maps that result to pacman, AUR and LizardByte. `aur.lock` fixes the commit of each AUR package. The NixOS platform maps it to nixpkgs paths. `lib/mk-flake.nix` takes the outputs from `platforms/<deployment.platform>/default.nix`, which reads the checked configuration. Each resource has one owner.

`modules/default.nix` is the one feature registry. An entry names its policy module, its per-account switches and its home parts. Each home part is imported always, with an account switch and the desktop, or with a profile. `lib/mk-home-configuration.nix` composes each home from the registry and `profiles/`. Home modules read the machine through `nacreConfig` and the account through `user`.

Role definitions at priority 1100 yield to machine `lib.mkDefault` baselines at 1000. Ordinary definitions override both baselines. Import order does not set precedence.

## Static policy and live convergence

Nix generates home files, units, drop-ins, routing and Caddy configuration. Native adapters handle ownership, safe file adoption, accounts, locks, pending markers, package operations, service state and recovery. Machine-owned adapters join through `arch.extensions`.

`platforms/arch/engine/` converges typed resources that Nix describes as JSON: files, units, address checks, Tailscale Serve routes and prepared assets. Core uses it for files and units. A **group** is a set of these resources that becomes ready, converges and goes away together, with its own receipt. AI is a group, so its module holds no convergence code.

The [Runner feature](docs/gitlab-runner.md) also contributes through `arch.extensions`.
Its configured controller owns native instance state. Operator outputs remain available independently of deployment enablement.

Home Manager projects static files into the home. Arch adapters copy or merge native files with native ownership. `environment.etc` declares files and symlinks under `/etc`. Its symlinks point to native paths, never into the store. The core adapter records each one in its receipt and withdraws it when the declaration goes away. Prepared llama.cpp binaries and GGUF models stay outside the store.

Hyprland and Neovim use these sources in order of increasing priority:

- Nacre bundles Hyprland and pins Neovim.
- Machine-provided `sources.hyprland` / `sources.neovim`.
- Local worktrees that `development.hyprlandPath` / `development.neovimPath` select.

[Agent skills](docs/ai.md#agent-skills) use Nacre-owned defaults from locked inputs and the packaged GitHub CLI source. Machine flakes can disable bundles, exclude skills, and add custom sets from their own sources. Activation downloads no skills.

## Deployment flow

1. Build the deployment and its embedded home generation.
2. Preflight core native state and optional-module readiness.
3. With `--update`, converge packages. Then converge native files and services.
4. Converge ready optional modules.
5. Activate the embedded home.

Core failures stop immediately. An optional module can skip as `not ready` only before its preparation has ever completed. The Arch and home stages share no rollback transaction. See [Recovery](docs/operation.md#recovery). See [AI](docs/ai.md) for the separate preparation lifecycle.
