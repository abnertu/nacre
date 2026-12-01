# Development

This guide gives contributor procedures. [AGENTS.md](../AGENTS.md) holds the rules for changes.

## Generated references

`docs/reference/` holds the [option](reference/options.md), [CLI](reference/cli.md) and [package](reference/packages.md) references. Do not edit them by hand.

Run `just docs` after a change to an option declaration, `nacre --help`, the package catalog or a package inventory. It copies the references from the `docs` flake package. `just check-fast` runs the `docs-reference` check, which fails while a reference is stale.

## Container test

`just container-test` runs the checked-in install script and [container configuration](../checks/container/configuration.nix) in a disposable systemd Arch container. It verifies these behaviors:

- Missing-package rejection and update.
- Quiet repeat convergence and an unchanged plan.
- A withdrawal generation that removes declared files, a unit, a drop-in and a sysctl value.
- Purge, and a second purge that changes nothing.
- Installation of a new minimal machine.
- Nix store integrity.

The test disables hardware and kernel features that the container cannot use.

Pacman and yay caches persist in the `nacre-container-pacman` and `nacre-container-yay` volumes. `--keep` keeps the test container. The Test Deployment Lifecycle workflow runs on deployment changes to `main`, each week and on request.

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
  .#checks.x86_64-linux.system-firewall-integration
```
