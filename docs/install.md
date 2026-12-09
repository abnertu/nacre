# Install

Nacre supports the Arch Linux `x86_64` live ISO and installed Arch systems.
The install script is the single entry point for both:

```bash
bash <(curl -fsSL https://github.com/abnertu/nacre/releases/latest/download/install.sh)
```

Read [the install script](../scripts/install.sh) before you run it.

## Install from the live ISO

Boot the official Arch Linux ISO directly from its installation media in UEFI mode.
Connect to the internet. Use a disk of at least 32 GiB.
The installer creates one ext4 root and a FAT EFI partition mounted at `/efi`.
It installs Arch and GRUB.
It replaces the partition table of the selected disk. Back up any files you need first.

At the ISO root prompt, preview the available disks:

```bash
bash <(curl -fsSL https://github.com/abnertu/nacre/releases/latest/download/install.sh) --plan
```

Run the same command without `--plan` to install. Select the disk. Type the confirmation shown for that disk.
Enter the target username and hostname. Set the user's password at the native prompt.
Reboot from the target disk. Connect the installed system to the network.
Sign in as the new user. Run `nacre-continue`.
Review the deployment plan. Confirm the deployment.
On a desktop machine, the first deployment also builds [the patched Noctalia](desktop.md#patched-noctalia).
If the installer reports a kernel change, reboot. Then run `nacre-continue` again.
The generated machine flake follows the release channel of the ISO launcher.

A new machine installs its packages from yesterday's Arch Linux Archive date, in UTC.
Its `arch.snapshot` starts at that date. The first deployment keeps that date. It changes no package version, except that the patched Noctalia replaces the archive build.
To lock another date, pass `--snapshot YYYY-MM-DD` to `nacre install`. The date must be a valid calendar date.
Before it installs the base, the installer keeps the five fastest of the 20 most recently synced `https` mirrors, through `reflector`. When `reflector` fails, it keeps the live mirrorlist.
These mirrors serve package files, and the archive date serves the databases.
Before the first plan, `nacre-continue` restores the live mirrorlist that the base installation copied.
The new machine's `arch.mirrors` declares the mirrors of that list.
A new machine locks its AUR packages at the AUR head without a question. You review the plan after that.
Later `nacre upgrade system` runs move the date forward.

## Install on a booted system

This path needs these items:

- An installed, booted Arch Linux `x86_64` system.
- Network access.
- A login account in `wheel` with a home under `/home/<name>`.

Run the install script as that login user.
When a prerequisite is missing, the script enables `[multilib]` and installs base packages and Nix with `pacman -Syu`. It starts the Nix daemon. Then it runs the newest release of `nacre` in the checkout:

| Checkout | Command |
| --- | --- |
| `NACRE_DIR`, else `~/.config/nacre`, with a `flake.nix` | `nacre upgrade self` |
| None, `NACRE_REPO` set | `nacre install --repo "$NACRE_REPO"` |
| None | `nacre install` |

`~/.config` stands for `$XDG_CONFIG_HOME` when it is set. In a terminal, the script asks before it runs the command. Without a terminal, it prints the command. Set `NACRE_YES=1` to run it with `--yes`. If group membership changed, the script prints the command. Log in again before you run it.

`nacre install` asks for the user, hostname, role, time zone and locale. Then it does these steps:

1. Detects AMD graphics, the CPU vendor, and usable initramfs images in `/boot`.
2. Writes the [machine template](../templates/machine/configuration.nix) and a flake that follows Nacre into `~/.config/nacre`.
3. Stages the generated files, so that Nix can see them.
4. Asks you to review each AUR package that has no `aur.lock` entry. See [Review of AUR changes](packages.md#review-of-aur-changes).
5. Shows a preview of the machine and asks before `nacre upgrade system`.

A skip or a stop at the AUR review ends the installation before the plan. The machine files stay. Run `nacre upgrade aur`, then `nacre upgrade system`.

The locale must be a [supported UTF-8 locale](system-settings.md#locales) with the syntax that the option type accepts. The installer reads the list from `/usr/share/i18n/SUPPORTED`. The detected locale comes from `LANG`:

- A `LANG` with a UTF-8 codeset gives the UTF-8 entry with the same language, territory and modifier. The codeset comparison ignores case and dashes. `ur_PK.UTF-8` gives `ur_PK`, and `sr_RS.utf8@latin` gives `sr_RS@latin`.
- A `LANG` without a codeset gives only a UTF-8 entry of the same name.
- Another or an unset `LANG` gives `en_US.UTF-8`. For a set `LANG`, `nacre install` prints `LANG=<value> is not a supported UTF-8 locale; the locale is en_US.UTF-8` on stderr, also with `--yes`.

A `--locale` value or an entered locale is used as written. A name outside the list stops the installation before a write, with `select a supported UTF-8 locale such as en_US.UTF-8`. A `SUPPORTED` file without a UTF-8 entry also stops it. Without `SUPPORTED`, the installer uses `LANG` and does no list check.

The new flake follows the release tag of the running `nacre`, such as `github:abnertu/nacre/v0.11.0`. A `nacre` from another commit writes `github:abnertu/nacre`, which follows `main`.

For unattended installation, supply each value and `--yes`. `--yes` also locks each AUR package at the AUR head without a review. Use the newest release tag, so that the machine flake follows it:

```bash
nix run github:abnertu/nacre/v0.11.0#nacre -- install --user alice --hostname box \
  --role minimal --timezone Europe/Berlin --locale en_US.UTF-8 --yes
```

Without a terminal or `--yes`, installation stops after the plan. Without a terminal and without `--yes`, it stops before the plan while a declared AUR package has no entry. In an existing flake, installation protects uncommitted `configuration.nix` changes, unless you pass `--force`.
A `configuration.nix` that Git does not track counts as uncommitted.
In a checkout without a commit, installation stages each `configuration.nix` that it writes, so that it can run again.
`nacre upgrade system` stages its new `arch.snapshot` there too. A `configuration.nix` that Git ignores stops both commands.
There, only a change that is not staged counts as uncommitted. A rerun replaces a staged change.

For the `runner` role, select at least one public instance file with `--runner-config FILE`. Repeat that flag for each instance:

```bash
nacre install --user alice --hostname runner-host --role runner \
  --runner-config ./public/frontend.toml --runner-config ./public/dotnet.toml
```

The flag requires the `runner` role. Installation copies the selected public dependency closure into `runners/` and stages its files before it builds the plan.
It preserves identical destination files. Conflicting files or symlinks stop installation, including with `--force`.
Empty `.nix-config-directory` markers preserve required empty lookup directories in Git.
Read [Runner configuration](gitlab-runner.md#public-configuration) before you select files.

## After installation

The activated home provides `nacre`. Add hardware, home modules and optional features as [configuration](configuration.md) describes. The [fixture](../checks/fixtures/configuration.nix) shows feature composition.
Your configuration stays separate from the Nacre source.
To adopt a newer Nacre, run the install script again, or see [Upgrade Nacre](operation.md#upgrade-nacre).

## Backup

The flake rebuilds configuration. Deployment creates no backups. Back up irreplaceable external state to encrypted media with its original owner and mode. Keep secrets outside Git and the Nix store.

### Required state

| State | Location | Loss consequence |
| --- | --- | --- |
| GPG private keys | `~/.gnupg/` | Password store and Git credentials cannot be decrypted |
| Password store | `~/.password-store/` | Stored passwords are lost |
| SSH keys | `~/.ssh/` | Keys must be replaced at every authorized service |
| Noctalia storage key and encrypted data | Key: `~/.local/share/noctalia/file-key-v1/master-key` | A newly generated key cannot decrypt old data |
| Hotspot connection | `/etc/NetworkManager/system-connections/` | Recreate it with `nacre hotspot prepare` and the old password |
| Sunshine credentials and pairing state | `~/.config/sunshine/credentials/` and `~/.config/sunshine/sunshine_state.json` | Set up Sunshine credentials and pair clients again |

Machine extensions can add required state. Follow the backup procedures of each extension.

### Rebuildable state

| State | Location | Recovery cost |
| --- | --- | --- |
| Tailscale identity | `/var/lib/tailscale/` | Authenticate as a new node |
| AI binaries and models | Declared native install and model paths | Rebuild and download through `nacre ai prepare` |
| Tool sessions | Tool-owned login directories | Authenticate again |
| Input learning | `~/.local/share/fcitx5/` | Relearn phrases and order |

Before you reinstall, review uncaptured Noctalia preferences. [Capture](desktop.md#capture-noctalia-preferences) and commit the preferences that you want to keep. The Nix store, home generations and deployment pending markers are not restore inputs.

## Restore

### From the live ISO

1. Set `NACRE_REPO` and `NACRE_REVISION` before you start the ISO command.
   - Use the full commit ID of a machine revision with a committed `flake.lock`.
   - The revision must declare the selected login user and its home under `/home/<name>`.
   - Use a repository URL without credentials.
2. Boot the new system. Sign in as the deployment user.
3. Set up private Git access if the repository requires it.
4. Run `nacre-continue` to fetch the checkout. Pause when it asks you to prepare external state.
5. Press `Ctrl+C` to return to the shell. Restore the required state with its original ownership and mode.
6. Run `nacre-continue`. Review the plan before you confirm the deployment.

Before the first home activation, run the preparation commands of the enabled features from the locked checkout.
For example, run these commands to recreate a hotspot connection:

```bash
machine="${XDG_CONFIG_HOME:-$HOME/.config}/nacre"
NACRE_NO_UPDATE_LOCK_FILE=1 nix run --no-update-lock-file "$machine#nacre" -- \
  --dir "$machine" hotspot prepare
```

If the installer reports a kernel change, reboot before you resume.
If the selected revision needs a lock update, commit a valid lock on a separate checkout before you reinstall.

A restore installs its base from yesterday's Arch Linux Archive date, in UTC, as a fresh installation does.
When the revision has one literal `arch.snapshot` line with an older date, `nacre-continue` moves that line to the base date.
It changes nothing else in the checkout. The first deployment upgrades and downgrades no package, except the patched Noctalia.
At the end, it prints the new date.
Commit `configuration.nix` on a branch. Then run `nacre switch`.
Until that switch, `nacre checkhealth` warns that the checkout differs from the last switch.
Later `nacre upgrade system` runs move the date forward, as on any machine.
A revision without one literal `arch.snapshot` line keeps its declaration.
Without the option, its first deployment upgrades the base packages from the live mirrors and can stop once at the kernel gate.
With a date in another form, its first deployment installs the packages of that date and can downgrade them.

### On a booted system

1. Install Arch and create the login account in `wheel` again.
2. Set up the credentials for a private repository.
3. Run the install script with `NACRE_REPO` set to the machine repository:

   ```bash
   NACRE_REPO=git@github.com:you/machines.git bash <(curl -fsSL https://github.com/abnertu/nacre/releases/latest/download/install.sh)
   ```

4. Answer no when it asks to apply the plan.
5. Restore the required external state with its original metadata, including extension-owned state.
6. Review `nacre plan`. Then run `nacre upgrade system`.
7. Prepare AI and each machine extension that needs a separate setup step.

`nacre install --repo` clones into an absent or empty checkout. It pins the newest Nacre on the channel of the repository. It takes no machine options, such as `--role`.
