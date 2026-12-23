# Development

This guide gives contributor procedures. [AGENTS.md](../AGENTS.md) holds the rules for changes.

## Generated references

`docs/reference/` holds the [option](reference/options.md), [CLI](reference/cli.md) and [package](reference/packages.md) references. Do not edit them by hand.

Run `just docs` after a change to an option declaration, `nacre --help`, the package catalog or a package inventory. It copies the references from the `docs` flake package. `just check-fast` runs the `docs-reference` check, which fails while a reference is stale.

## Checks

`just check` builds every flake check. It runs one Nix process for the other checks, one for the package checks and one for each VM check. A failed group does not stop the next group; the recipe fails at the end and names each failed group.

`just check` does not evaluate the other flake outputs. The `Evaluate Flake Outputs` job of Validate evaluates them on each change. To evaluate them locally, run `nix flake check --no-build` after `just check`. It evaluates with a read-only store, so it fails while a generated file of a check is missing from the store. A whole-flake evaluation needs about 16 GB of memory.

`just check-fast` builds the format, lint, type, interface and reference checks.

## Container test

`just container-test` runs the checked-in install script and [container configuration](../checks/container/configuration.nix) in a disposable systemd Arch container. It verifies these behaviors:

- Missing-package rejection and update.
- A patched package build from a fixture PKGBUILD, and no rebuild on a second update.
- An AUR build of a fixture split base at its locked commit, and the removal of its package after withdrawal.
- A manual `makepkg` download that restarts on a slow local host, and the makepkg agents before deployment, after it and after uninstall.
- A run of the installed Codex under `--strict-config` against the deployed llama.cpp profile and a fake endpoint.
- Quiet repeat convergence and an unchanged plan.
- A withdrawal generation that removes declared files, a unit, a drop-in and a sysctl value.
- Uninstall, and a second uninstall that changes nothing.
- Installation of a new minimal machine.
- Nix store integrity.

The test disables hardware and kernel features that the container cannot use. The script seeds the AUR clone of the fixture base in `~/.cache/nacre/aur/clones`, because no AUR server has that base.
The container uses the pasta network on every host. It gets the flake inputs from the host store, so `nacre install` fetches no flake input. Each deployment stops after 10 minutes and fails with its log.

Each step prints its duration. The installation of a new machine prints three durations: the source copy and prerequisites, `nacre install`, and `nacre status` with `nacre changes`. The pacman cache persists in the `nacre-container-pacman` volume, pruned to one version of each package. The AUR sources persist in the `nacre-container-aur-sources` volume, with the sources of the last built commit of each AUR base. The new machine gets a copy of `checks/fixtures/aur.lock`, so the AUR builds use fixed commits. `--keep` keeps the test container and the logs. A failed test keeps its logs and prints their directory. In Actions, Test Deployment Lifecycle uploads them as the `container-test-logs` artifact, also after a cancellation.

`just aur-lock` moves `checks/fixtures/aur.lock` to the AUR head with `--yes`, without a review. It sets `NACRE_AUR_LOCK`, which replaces the lock path of `nacre upgrade aur`. Run it when the fixture declares a new AUR package.

`just check-noctalia` builds, tests and installs the patched Noctalia package with makepkg in an Arch container. It keeps a ccache in `~/.cache/nacre/ccache` unless you give another directory.

[`checks/arch.json`](../checks/arch.json) locks the Arch base of the Arch containers: an Arch Linux Archive date and an `archlinux` image from the day before. The container test, `just check-noctalia` and the Hyprland job of Validate install the packages of that date. A test result then changes only with the code or with this lock. Update Flake Lock moves the lock to yesterday each week. To move it by hand, run `python3 scripts/arch_pin.py update`.

## Workflows

| Workflow | Runs on | Covers |
| --- | --- | --- |
| Validate | pushes to `main`, pull requests, request | flake checks, NixOS VM checks, the evaluation of every flake output, installer policy, Hyprland |
| Test Deployment Lifecycle | deployment changes in pushes to `main` and pull requests, weekly, request | `just container-test` |
| Test ISO Installation | installer changes in pushes to `main` and pull requests, request | fresh and restore ISO installations; with the `patched_noctalia` input, as in Publish Release, the fresh one builds the patched Noctalia |
| Build Patched Noctalia | Noctalia and lock changes in pushes to `main` and pull requests, weekly, request | `just check-noctalia` |
| Publish Release | a `v*` tag; a request runs the gates only | all four workflows above, then the release |
| Update Flake Lock | daily for Noctalia, weekly for the rest, request | the Noctalia release of Arch, the flake inputs and `checks/arch.json`; it lands each update that passes the first four workflows |

## Automatic updates

Update Flake Lock pushes to `main` without a review. It does the first step daily and all steps weekly:

1. It moves the Noctalia pin to the release in Arch `extra`. It drops each patch that the release contains. The other patches must apply without fuzz.
2. It updates the flake inputs. A failed Noctalia update does not stop this step.
3. It opens an issue when nixpkgs has a new WinBoat. Nacre pins the WinBoat recipe, so the release waits for a person.

Each update is one commit on a branch `automation/*`. When a workflow fails two times, `main` stays as it is. An issue then names the failed run, and the next update that lands closes it.

When the tests reject a Noctalia update, or its patches do not fit, the schedule gives one notice. It tries again after one of these events:

- Arch has a new release.
- `modules/noctalia/` changed.
- You closed the issue.

To repeat an update at once, run `gh workflow run update-flake-lock.yml`.

The workflow lists the inputs that it moves. A new input stays until you add it there.
The inputs `matt-pocock-skills`, `obsidian-skills` and `vercel-skills` hold instructions of other authors for agents, so they stay. To move them:

1. Run `nix flake update matt-pocock-skills obsidian-skills vercel-skills`.
2. Read the changes of the skills.
3. Run `just check`, then commit the lock.

When the Noctalia update stops, do the step that the issue names:

- A patch does not apply: rebase it onto the new tag and write it to `modules/noctalia/`.
- Arch changed the PKGBUILD: apply the change to `modules/noctalia/module.nix`. Then set `archPackaging` in `source.json` to the digest in the issue.

Push the correction, then start the workflow again.

## Native Runner test

The [Runner VM fixture](../modules/gitlab-runner/tests/native-vm.nix) exercises real accounts, subordinate allocations, user services, sockets and rootless containers.
It uses local HTTPS health and a deterministic image containing the locked Nixpkgs Runner binary.
Its TLS private key exists only inside the disposable guest.

The fixture simulates Arch package inventories, unrelated adapters and home activation inside a NixOS VM.
It does not verify Arch package installation, official image contents, registration or GitLab jobs.
`just check` builds this native lifecycle test with the published controller from the lock file.
The VM checks need KVM access. Missing KVM access fails `just check` and Validate.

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
