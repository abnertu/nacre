# Operation

Run `nacre` as the deployment user on Arch Linux `x86_64`. The login account must exist and belong to `wheel`. Nix and the required native commands must be available. A machine with AUR packages needs `git` and `makepkg`. Declared `lib32-*` packages need `[multilib]`. The running kernel needs its matching module directory.

The [CLI reference](reference/cli.md) lists the commands and their arguments. This guide gives their behavior beyond `--help`.

On a host without Nix, follow [Install](install.md). Before the first deployment, read [configuration](configuration.md) and the preparation guide of each enabled feature.

The home generation supplies `nacre` and bash and zsh completions. Before the first home activation, run `nix run .#nacre -- <command>` from the machine checkout.

## Deploy a change

1. Edit the machine configuration.
2. Run `nacre plan`. Review the changes.
3. Run `nacre switch`.
4. Commit the change.

`plan` compares packages, native state, module readiness and the home generation. Its prefixes are `=` unchanged, `~` changed, `+` added and `!` conflict. A conflict fails the plan. System settings show preflight results, not individual changes.

A routine `switch` installs nothing. It exits 3 when packages are missing. Then run `nacre upgrade system`. On a terminal, it asks you to review each AUR change before `aur.lock` moves. Then it moves `arch.snapshot` to yesterday, fully upgrades pacman and builds the AUR packages whose lock moved. When a new AUR commit waits for a review, a warning names the package. That package keeps its locked commit while the repository packages upgrade. A new maintainer at the same commit gives no warning. [Locked package versions](packages.md#locked-package-versions) and [AUR packages](packages.md#aur-packages) describe the locks. On Arch, an upgrade restarts a running unit when its declared `package` changes and `restartIfChanged` is `true`. Over SSH, such as through Tailscale, the session can drop. Then rerun `nacre switch` to finish. A kernel upgrade can need a reboot. The final `checkhealth` report does not change the exit status of the upgrade.

sudo asks for the password once in a deployment. While `arch-switch` runs, Nacre renews the sudo timestamp with `sudo -n -v` each minute. So a long build asks no second time. Nacre never reads or stores the password. The renewal keeps the timestamp valid for the whole deployment. sudo asks again at a later stage when its policy refuses a renewal:

- `timestamp_timeout=0`.
- A `timestamp_timeout` below one minute.
- A timestamp that expired before the renewal began.

After a refusal, the renewal stops until the next successful `sudo -v` of the deployment. A machine with `NOPASSWD` for some commands only still has a timestamp, and the same rules apply. The renewal serves each `timestamp_type`. The renewed timestamp serves these commands:

- With the default `tty`, each sudo command in the terminal that runs `nacre`.
- With `global`, each sudo command of the user, in every terminal.
- With `ppid`, the sudo commands of `arch-switch` alone. A sudo command that `makepkg` runs itself in an AUR build has its own record and still asks.

The renewal ends with `arch-switch`, before the home stage. After the home stage, `sudo nix-env --set` registers the system generation. When the home stage outlasts `timestamp_timeout`, that command asks again.

`build` prints the deployment artifact path, also after a cached build.

## Withdraw a resource

1. Remove the declaration, or set its option to `false`.
2. Run `nacre plan`. Each withdrawal line has the form `~ <resource> (withdrawn, <action>)`.
3. Run `nacre switch`.

![Revert the declaration, plan, switch, probe both and plan again](assets/demo-withdraw.gif)

The recording reverts a commit that declared one file and one service. The switch removes both, and the next plan is empty.
The recording runs in a disposable Arch container, which has no kernel of its own.

A withdrawn resource returns to its state before Nacre. [Native files](native-files.md) and [Packages](packages.md) give the rules for each kind.

## Upgrade Nacre

`nacre upgrade self` changes only the `nacre` input of the machine flake. It follows the channel of that input:

- `github:abnertu/nacre/vX.Y.Z` moves to the newest release tag.
- A branch pin, such as `github:abnertu/nacre` for `main`, keeps its URL and refreshes its lock entry.

A pin newer than the newest release is refused. A failed lookup or lock update restores `flake.nix` and `flake.lock`. The command prints the old and the new revision, shows the plan and asks before `switch`. Without `--yes` and without a terminal, it stops after the plan. A switch that stops at missing packages exits 3. On a terminal without `--yes`, the command then asks to run `nacre upgrade system`. After the switch, review and commit `flake.nix` and `flake.lock`.

To try local Nacre changes, pass `--override-input nacre path:<checkout>` to `plan` or `switch`. It applies to each Nix evaluation. Before routine use, publish the change and adopt it with `nacre upgrade self`.

## Inspect the machine

`checkhealth` reports these findings, and exits 1 when it finds one:

- Revision drift and pending work.
- Missing kernel modules.
- Failed or unstarted units.
- Uncaptured Noctalia preferences.
- Backup files beside managed home files.
- A development link whose local source is missing.
- Packages that two managers install.
- A patched package that differs from its declared build, or whose repository release is newer or older than the release that the build follows.
- A declared mirror that does not answer with its sync time, or that last synced more than one day ago.

`changes` reads package changes from the pacman log since the start of the last update. `--since` takes an ISO date or time.
`packages` is described in [Inspect packages](packages.md#inspect-packages).
`generations` lists the system generations. Each switch registers one: the NixOS system profile, or `/nix/var/nix/profiles/nix-config-system` on Arch. A system generation embeds its home generation.
`rollback [GENERATION]` switches to an earlier system generation with its home, by default the one before the current one. The switch registers it as the newest generation. An Arch rollback runs its deployment with `--update`, so packages follow its locked archive date and AUR commits.
The next `switch` after a `rollback` activates the current declaration again.
With `nix.gc`, a generation older than `keepDays` can go away. [Disk space](#disk-space) describes which generations stay.

## Disk space

These items grow without a limit unless you remove them. Nacre removes the first two on a timer.

- `nix.gc.enable = true` removes unused store paths and the system and home generations that are older than `keepDays`.
  - The current generation stays.
  - Of the older generations, the newest stays too, because it was active at that age. It is the rollback target.
  - After `keepDays` days without a switch, only the current generation stays.
  - To collect once, run `sudo nix-collect-garbage --delete-older-than 30d`.
  - To collect the home profiles once, run `nix-collect-garbage --delete-older-than 30d`.
- `arch.paccache.enable` runs `paccache.timer`, which keeps three versions of each package in `/var/cache/pacman/pkg`. `sudo paccache -rk1` and `sudo paccache -ruk0` remove more. A rollback downloads its packages from the archive of its `arch.snapshot` date, so it does not need the cache.

Collection keeps each store path that a GC root names. `nix-store --gc --print-roots` lists the roots:

- A `result` link in a checkout is a root. Remove it to free its closure.
- A Nacre command that builds the deployment roots it through a link in `$XDG_RUNTIME_DIR/nacre/` while it runs. Without a usable runtime directory there is no root.
- The runtime directory goes away when the last session of the account ends, unless lingering is on. A deployment that still runs in tmux then loses its root.
- An Arch `rollback` has no such root. A collection that starts during a rollback to a generation older than `keepDays` can remove that generation. Before such a rollback, run `sudo systemctl stop nix-gc.timer nix-gc.service`.

`nix.settings.auto-optimise-store = true` replaces identical store files with hard links. `nix-store --optimise` does it once.

Nacre does not own these items. Check each one before you remove it:

- The yay cache: `yay -Sc`. Nacre's AUR sources in `~/.cache/nacre/aur/sources` can go at any time, as [AUR packages](packages.md#aur-packages) describes.
- Orphan packages: review `pacman -Qdtq` before `sudo pacman -Rns`. A package that Nacre declares is explicit and never an orphan.
- The journal: set `services.journald.systemMaxUseMiB` or `maxRetentionDays`. `sudo journalctl --vacuum-size=500M` removes old entries once.
- Core dumps: `coredumpctl list` lists them. They stay in `/var/lib/systemd/coredump`.
- Containers: `podman system df` shows the space. `podman image prune` removes unused images. A volume holds data, so check each one in `podman volume ls` before you remove it.
- Other caches: `du -xh --max-depth=1 ~/.cache | sort -h` and `sudo du -xh --max-depth=2 / | sort -h | tail` find the large directories.

## Failure boundaries

Deployment does these steps:

1. Preflights core state and optional modules.
2. Converges packages, only during an update.
3. Converges native state.
4. Activates the embedded home.

If home activation fails, the Arch changes stay.

A module can skip as `not ready` only before its preparation has ever completed. Nacre does not touch the files and services of a skipped module. Each of these conditions stops the run:

- Invalid receipts.
- Checksum drift.
- A file conflict that [Files under /etc](native-files.md#files-under-etc) describes.
- A host deployed by an older Nacre without receipts.
- Ownership conflicts.
- Missing core hardware.
- Failed native commands.
- A readiness change after preflight.

## Uninstall

`nacre uninstall` stops Nacre from managing this Arch machine. Use it to leave Nacre, or before you adopt a breaking release. For day-to-day changes, set an option to `false` or remove its declaration instead.

Uninstall leaves no system generation to roll back to. The core, system and AI records are all checked for drift before any extension hook or withdrawal runs. Then uninstall withdraws everything that a deployment would withdraw when all declarations go away:

- Policy that opted-in extension adapters withdraw in their purge phase.
- The AI Tailscale route, Caddy site and llama-swap configuration.
- Units, including the firewall unit, which removes the firewall table. A packaged unit returns to its state before Nacre. A packaged unit with reload triggers that keeps running reloads after its files go away. Network units such as NetworkManager and tailscaled stop last.
- Recorded `/etc` files. Adopted files get their originals back.
- System settings, as [System settings](system-settings.md) describes for a withdrawn setting.
- Group memberships, file capabilities, sysctl values and kernel modules that Nacre set. `wheel` stays.
- The sysusers file of the system accounts. The accounts are disabled. The accounts and groups stay.
- The repository, the `nix.conf` block and the initramfs block. The boot images are rebuilt.
- The GRUB kernel argument drop-in. The menu is regenerated from the native defaults.
- The deployment state under `/var/lib/nix-config/arch`.
- The system generations under `/nix/var/nix/profiles/nix-config-system`.
- The packages that Nacre installed, last, in one transaction. A package that another package needs stays as a dependency. The owner of an account's login shell stays.

Uninstall keeps these items:

- Packages that existed before Nacre, login and system accounts, system groups, registrations, mutable data and prepared AI artifacts.
- The home, as NixOS keeps it when a Home Manager declaration goes away. Home Manager does not activate. The home files and `nacre` stay usable, so `nacre switch` can deploy again.
- With `nix.gc`, the user `nix-gc.timer` of the home. It keeps removing old home generations and unused store paths.

A second uninstall changes nothing.

[Machine extensions](native-files.md#machine-extensions) gives the order and failures of extension purge phases.

### Leave Nix completely

Uninstall keeps Nix and the home generation. To remove them too, do these steps after uninstall:

1. Stop the home collection timer: `systemctl --user disable --now nix-gc.timer`.
2. Replace each Home Manager link in the home with a copy of its file: `cp --remove-destination "$(readlink -f FILE)" FILE`. A copied file that names a store path stops working after the next step.
3. Remove the Home Manager profile: `rm ~/.local/state/nix/profiles/home-manager*`.
4. Delete the unused store paths: `nix-collect-garbage -d`.
5. Remove Nix with pacman, if Nacre did not install it: `sudo pacman -Rns nix`.

## Progress and diagnostics

Version, status, build results and CLI errors use colors on terminals.
Redirected output, `NO_COLOR`, `TERM=dumb` and non-empty `CI` disable these colors.

Nix reports build progress. Deployment tracks running, finished, skipped and failed tasks. Deployment displays native tool output when necessary. Each of these selects plain logs: verbose mode, redirected stderr, `TERM=dumb`, a `NO_COLOR` value or a non-empty `CI`. Verbose mode reaches Nix, Home Manager and privileged adapters.

Adapter failures report the command, exit code, stdout, stderr and partial timeout output. Secrets are redacted.

## Recovery

| Result | Next step |
| --- | --- |
| Exit 2 | Correct the arguments |
| Exit 3 | Review missing packages and run `upgrade system` |
| Exit 130 | The review stopped. Run the command again |
| AUR changes wait for a review, exit 0 | Run `nacre upgrade aur` on a terminal, and accept, skip or reject each change. Or run `nacre upgrade aur --yes`. Then run `nacre upgrade system` |
| A PKGBUILD does not generate its `.SRCINFO` | Restore the `aur.lock` entry of the package from Git. Then run `nacre upgrade aur` and reject the commit. For a first entry, withdraw the package |
| Exit 75 | Wait for the lock or boot a kernel matching installed modules |
| Module skipped | Complete its preparation |
| Native or home failure | Fix the reported cause, then run again |

Managed mutations first write a pending marker under `/var/lib/nix-config/arch/`. They clear it after success. Keep markers during recovery. Healthy reruns keep identical files and healthy services. Uninstall is not a recovery shortcut. Run `nacre --verbose switch` for native diagnostics.

The receipt at `/var/lib/nix-config/arch/receipts/core.json` records each file that Nacre writes. The [AI resources](ai.md#withdrawal) have a receipt of their own. Saved originals stay under `/var/lib/nix-config/arch/adopted/`, readable only by root. Never edit or copy them by hand. An interrupted run completes its record on the next run. A corrupt receipt stops the deployment. Without a receipt, an existing file identical to its declaration counts as Nacre's own, and withdrawal removes it.

When a run stops with `deployed by an older Nacre`, run `nacre uninstall` with the installed older Nacre. Then switch again.

`nacre forget` drops one record and its saved original. The file stays as it is.
