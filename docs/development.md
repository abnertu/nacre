# Development

This guide gives contributor procedures. [AGENTS.md](../AGENTS.md) holds the rules for changes.

## Generated references

`docs/reference/` holds the [option](reference/options.md), [CLI](reference/cli.md) and [package](reference/packages.md) references. Do not edit them by hand.

Run `just docs` after a change to an option declaration, `nacre --help`, the package catalog or a package inventory. It copies the references from the `docs` flake package. `just check-fast` runs the `docs-reference` check, which fails while a reference is stale.

## Container test

`just container-test` runs the checked-in install script and [container configuration](../checks/container/configuration.nix) in a disposable systemd Arch container. It verifies these behaviors:

- Missing-package rejection and update.
- A patched package build from a fixture PKGBUILD, and no rebuild on a second update.
- Quiet repeat convergence and an unchanged plan.
- A withdrawal generation that removes declared files, a unit, a drop-in and a sysctl value.
- Uninstall, and a second uninstall that changes nothing.
- Installation of a new minimal machine.
- Nix store integrity.

The test disables hardware and kernel features that the container cannot use.

Each step prints its duration. Pacman and yay caches persist in the `nacre-container-pacman` and `nacre-container-yay` volumes, pruned to one version of each package. `--keep` keeps the test container.

`just check-noctalia` builds, tests and installs the patched Noctalia package with makepkg in an Arch container. It keeps a ccache in `~/.cache/nacre/ccache` unless you give another directory.

## Workflows

| Workflow | Runs on | Covers |
| --- | --- | --- |
| Validate | pushes to `main`, pull requests, request | flake checks, NixOS VM checks, installer policy, Hyprland |
| Test Deployment Lifecycle | deployment changes in pushes to `main` and pull requests, weekly, request | `just container-test` |
| Test ISO Installation | installer changes in pushes to `main` and pull requests, request | fresh and restore ISO installations |
| Build Patched Noctalia | Noctalia and lock changes in pushes to `main` and pull requests, weekly, request | `just check-noctalia` |
| Publish Release | a `v*` tag; a request runs the gates only | all four workflows above, then the release |
| Update Flake Lock | weekly, request | a lock update pull request, with each workflow above |

## Native Runner test

The [Runner VM fixture](../modules/gitlab-runner/tests/native-vm.nix) exercises real accounts, subordinate allocations, user services, sockets and rootless containers.
It uses local HTTPS health and a deterministic image containing the locked Nixpkgs Runner binary.
Its TLS private key exists only inside the disposable guest.

The fixture simulates Arch package inventories, unrelated adapters and home activation inside a NixOS VM.
It does not verify Arch package installation, official image contents, registration or GitLab jobs.
`just check` requires this native lifecycle test with the published controller from the lock file.
The Validate workflow runs the same check set and requires KVM access.
Missing KVM access fails validation.

## System settings checks

Run the system settings checks in isolation:

```bash
nix build --no-link --show-trace --print-build-logs \
  .#checks.x86_64-linux.system-settings-interface \
  .#checks.x86_64-linux.system-settings-tests \
  .#checks.x86_64-linux.core-tests \
  .#checks.x86_64-linux.arch-switch-tests \
  .#checks.x86_64-linux.firewall-ruleset
```
