# Packages

Nacre declares each package by a logical name, such as `gh` or `ripgrep`.
The platform installs each package.
The [package reference](reference/packages.md) lists each package in the catalog and the inventories.

## Declare packages

Declare packages under `packages` in the machine's `configuration.nix`:

```nix
packages = {
  meld = { };                             # add a package
  onlyoffice.arch.aur = "onlyoffice-bin"; # add an AUR package
  yt-dlp.enable = false;                  # withdraw a default package
  ghostty.hold = true;                    # keep the installed version through upgrades
  linux = { manage = false; hold = true; }; # hold a package that Nacre does not install
};
```

The [option reference](reference/options.md#packagesnamearch) describes each field of an entry.
A machine `arch` or `nix` field replaces the catalog mapping completely.

## Managers

On Arch, pacman installs repository and LizardByte packages.
Nacre builds AUR packages with makepkg at the commit that `aur.lock` names. See [AUR packages](#aur-packages).
On NixOS, the system installs each package from its `nix` path in nixpkgs.
Each package belongs to the machine, so each account can use it.

The catalog marks some packages with `nix = false`. NixOS skips such a package, as with `pacman-contrib`.

Home Manager installs these packages into every home, on Arch and on NixOS:

| Package | Reason |
| --- | --- |
| `nix-output-monitor` | Arch has no package. |
| `winboat` | A Nix overlay patches it. See [WinBoat](desktop.md#winboat). |

Only a Nacre inventory installs such a package. A machine can withdraw `nix-output-monitor`, which is a default package.
On Arch, Nacre builds a patched pacman package where that is possible, as for [Noctalia](desktop.md#patched-noctalia).

For a package that Arch does not have, add the nixpkgs package to `home.packages` in the home configuration of the account.
`nacre packages` lists it as a `home` row.

## Required and default packages

Each feature and profile lists its packages in an inventory.
The machine installs the packages of a profile while an account selects the profile.
The workstation profile also needs the desktop.
A required package is one that a Nacre unit, session, alias or configuration file starts or loads.
A machine cannot withdraw a required package or change its platform names.
To withdraw `pacman-contrib`, also set `arch.paccache.enable = false`, because `paccache.timer` requires it.
A machine can withdraw a default package.

## Locked package versions

`arch.snapshot` locks the Arch repository packages to one Arch Linux Archive date. `nacre install` sets it to yesterday:

```nix
arch.snapshot = "2026-12-01";
```

- Nacre writes `/etc/pacman.d/mirrorlist` with the archive of that date, before each package transaction. The [Arch Linux Archive](https://archive.archlinux.org) comes first, and its official mirror `umea.archive.pkgbuild.com` second. pacman uses the second when the first fails. It saves the original and restores it when the option goes away.
- `nacre upgrade system` moves the date in `configuration.nix` to yesterday, in UTC. Then it upgrades. Commit `configuration.nix` after the update.
- With a locked date, an update refreshes each database and downgrades a package that is newer than the archive.
- `nacre rollback` on Arch runs the earlier deployment with `--update`, so the host gets the packages of that deployment's date.
- The archive has no AUR or LizardByte packages. `aur.lock` locks the AUR packages. LizardByte packages follow their source.
- Null follows the configured mirrors.

## AUR packages

`aur.lock` beside `configuration.nix` locks each declared AUR package to one AUR Git commit. The machine reads it through this option:

```nix
arch.aurLock = ./aur.lock;
```

- A lock path that does not exist reads as an empty lock.
- `nacre upgrade aur` moves an entry to the AUR head only after a [review](#review-of-aur-changes). It installs nothing.
- It removes the entries of undeclared packages without a review. It gives two packages of one AUR base the same commit.
- A held package keeps its entry. It gets a first entry when it has none.
- `nacre upgrade system` reviews the AUR changes, moves `arch.snapshot`, then upgrades. Commit `aur.lock` with `configuration.nix`.
- `nacre install` reviews the entries that a new machine lacks. `nacre install --repo` uses the committed lock.
- Both commands stop before any change while a declared AUR package has no entry.
- `NACRE_KEEP_SNAPSHOT=1` keeps both locks. Then no review occurs.

`nacre upgrade aur` keeps the entry of a package and exits 1 when one of these occurs:

- The AUR does not know the package.
- The head has a VCS source, such as `git+https://`.
- No sync package satisfies a dependency. An AUR package that needs another AUR package fails here.
- The fetch fails.
- Git cannot read the `.SRCINFO` or the files of the head or of the locked commit.
- Another package of its AUR base keeps its commit, because it is held or has a problem. Release the hold to move the base.

The dependency check reads the sync databases of the current `arch.snapshot`. A head that needs a newer repository package moves at the next upgrade. Declare a new package of that kind after that upgrade.

When the AUR does not answer, the lock stays unchanged. Then `nacre upgrade system` prints a warning and upgrades with the committed lock.

### Review of AUR changes

A change is a new commit, a first entry or a new maintainer of an AUR base. A package problem gives no change. A held package gives a change only for its first entry. For each change, Nacre prints these lines:

- One line for each declared package of the base: the name, the locked version, the new version and the short commit.
- One `flags:` line with the risk flags of the base, or `none`.

On a terminal, Nacre then asks one question for each base, in name order:

| Answer | Effect |
| --- | --- |
| `a` or `accept` | Write the new entries of the base |
| `d` or `diff` | Show the change, then ask again |
| `s` or `skip` | Keep the entries of the base |
| `r` or `reject` | Keep the entries of the base, and record the head commit as rejected |
| `q` or `quit` | Stop the review |

- Nacre asks again after any other answer.
- The review base is the locked commit of the base, when it is an ancestor of the head. A first entry has no review base. A package that moved from another base has none either.
- `diff` shows `git diff` from the review base to the head. Without a review base, it shows each file of the head.
- Without a review base, a binary file shows as one line with its size. A text file shows its first 1000 lines. The clone under `~/.cache/nacre/aur/clones` holds the rest.
- The PKGBUILD and the install scripts always show as text, also with a NUL byte.
- Nacre shows control characters, bidirectional controls and bytes that are not UTF-8 as escapes, such as `\x1b`.
- A skip is no failure. The skipped change comes back at the next review. A skipped first entry leaves the package without an entry.
- Reject needs an entry in the same AUR base for each package of the change, and a new commit. Otherwise Nacre prints the rule and asks again. Skip a first entry or a new maintainer.
- Quit, end of input and Ctrl-C stop the review. The lock keeps the changes that you accepted before the stop. The command exits 130.
- `--yes` accepts each change without a question. The lines of each change still print.
- Without a terminal and without `--yes`, no entry moves. One line names the waiting changes. The exit status is 0, or 1 after a package problem.

A reject writes the head commit under the `rejected` key of `aur.lock`, by AUR base:

```json
"rejected": { "foo": "0123456789abcdef0123456789abcdef01234567" }
```

- While the head is the rejected commit, the base gives no change, also with `--yes` and without a terminal. Its entries stay.
- Each `nacre upgrade aur` prints one line for the rejected base. That line is no failure.
- A package of the base without an entry stays without one. The line names it. Withdraw the package, or remove the line under `rejected`.
- When the head moves past the rejected commit, the question returns. The diff starts at the locked commit, so it holds the rejected change too.
- An accept of the base removes its record. A base without an entry in the lock loses its record, except in `nacre install`.
- To review the rejected commit again, remove its line under `rejected`. Commit `aur.lock`.
- Deployment reads no record.

| Flag | Shows when |
| --- | --- |
| `new-package` | A package of the base has no entry |
| `history` | A package has an entry, and the base has no review base |
| `maintainer` | The AUR maintainer differs from the entry, or the package has no maintainer |
| `source-host` | A source of the head downloads from a new host |
| `unverified-source` | Only `SKIP` covers the checksum of a source |
| `install-script` | The install script of a declared package is new, renamed or changed |
| `pgp-keys` | The head has `validpgpkeys`, or the set of keys changed |
| `new-file` | The head adds a file besides `PKGBUILD` and `.SRCINFO` |
| `dependency` | A declared package gets a new dependency name |
| `downgrade` | The new version is lower than the locked version |
| `same-version` | The commit changed and the version did not |

- `source-host`, `new-file` and `dependency` compare with the review base. Without a review base, such as for a first entry, they do not show.
- Without a review base, `install-script` and `pgp-keys` show when the head has a script or keys.
- A source URL whose host does not parse shows `source-host`.

`nacre upgrade system` reviews before `arch.snapshot` moves:

- On a terminal, it asks as `nacre upgrade aur` does. Without a terminal, no entry moves.
- A stop exits 130 before `arch.snapshot` moves and before the build.
- When a new commit waits for a review, a warning names the package. That package keeps its locked commit while the repository packages upgrade.
- A rejected commit gives no warning. The rejected line still prints.
- A new maintainer at the same commit gives no warning. Only the line of the waiting changes names it.
- `nacre upgrade system` has no `--yes`. For an unattended upgrade, run `nacre upgrade aur --yes`, then `nacre upgrade system`.

`nacre upgrade system` builds each AUR package whose locked commit is not installed:

1. Before the repository transaction, it fetches each commit from the AUR, else from the GitHub mirror of the AUR. It stops when the version of that commit differs from the lock.
2. Before the repository transaction, it runs `makepkg --printsrcinfo` in each commit. It stops when a compared field differs from the committed `.SRCINFO`, or when `makepkg` fails.
3. Before the repository transaction, it stops when the name of a source with a checksum is not one path component, such as `../x` or `a/b`. Sources with `SKIP`, VCS sources and local files are not checked.
4. After the repository transaction, it builds each package with `makepkg --syncdeps --rmdeps`, with the option `!debug`, in a private directory.
5. When every build succeeds, it installs the built packages in one `pacman --upgrade` transaction. A failed build installs none.

A source download slower than 500 KB/s for 20 s restarts on a new connection, up to five times. Then it continues without the limit. Each restart shows `Operation too slow` in the makepkg output. It resumes where the host supports ranges. This applies to the `http` and `https` curl agents of `makepkg.conf`; another agent stays unchanged.

The restart applies to each makepkg run on the host, yay builds and manual runs included. On each Arch machine, Nacre writes makepkg settings that wrap the `http` and `https` agents to `/etc/makepkg.conf.d/60-nix-config.conf`. Nacre's own builds skip that file and use the download program of the generation that builds.

Limits of the restart in other makepkg runs:

- A later file of `makepkg.conf.d`, or the user's makepkg configuration, that sets `DLAGENTS` replaces the wrapped agents.
- After `nacre upgrade self`, these runs use the program of the deployed generation until the next deployment.
- After a store collection removes that program, these runs use the stock agents until the next deployment.

Details of the AUR builds:

- The compared fields are the pkgnames, `pkgver`, `pkgrel`, `epoch`, `install`, `validpgpkeys`, and the `source`, `depends`, `makedepends`, `checkdepends` and checksum arrays with their `_<arch>` forms.
- The comparison reads each section, and each array in order. An empty override in a pkgname section counts. Other fields, such as `pkgdesc` and `optdepends`, are not compared.
- `nacre switch` never builds. `nacre plan` lists each pending build with its version and commit.
- `nacre checkhealth` warns about a package without an entry, and about an unheld package whose installed version differs from the lock.
- To rebuild a package at the same commit, run `nacre forget aurbuild:NAME`, then `nacre upgrade system`.
- A long AUR or patched build keeps the sudo timestamp, so sudo asks once. [Deploy a change](operation.md#deploy-a-change) gives the cases where sudo asks again.
- Clones stay in `$XDG_CACHE_HOME/nacre/aur`, by default `~/.cache/nacre/aur`. Patched package builds use `$XDG_CACHE_HOME/nacre` too.
- The sources of the last build of each AUR base stay in `aur/sources`. A rebuild of that commit downloads only the missing sources. A source with an unchanged checksum stays across locked commits. A cached file that fails its checksum is downloaded again at the next build. You can remove the sources at any time. A `SRCDEST` in `/etc/makepkg.conf` or `/etc/makepkg.conf.d/*.conf` replaces this directory. The builds do not read `~/.config/pacman/makepkg.conf` or `~/.makepkg.conf`.

Limits:

- No Arch packager vouches for the package. A review covers the PKGBUILD, not the content of a `-bin` download.
- The flags read `.SRCINFO`. The review runs no PKGBUILD, so only `nacre upgrade system` compares `.SRCINFO` with the PKGBUILD.
- A source with checksum `SKIP` is unverified.
- The AUR and upstream hosts can delete a commit or a download. An old lock then cannot build, and a rollback to it stops.
- The build runs on the host as the login user. Host packages can change its result. A killed build can leave make dependencies installed.
- pacman installs the built packages without a signature.
- A generation with a declared AUR package that its lock lacks stops its `--update`, so a rollback to it stops too.

## Mirrors

`arch.mirrors` lists Arch mirrors in order of preference:

```nix
arch.mirrors = [
  "https://mirror.example.org/archlinux/$repo/os/$arch"
];
```

- Each URL uses `https` and contains `$repo` and `$arch`.
- With `arch.snapshot`, each mirror becomes a `CacheServer`. The archive of the date and its official mirror stay the only `Server` lines.
- pacman downloads databases from the archive only. It downloads each package file from the first mirror that has it, else from the archive.
- pacman checks each package file against the archive database and its signature, so a mirror cannot change the locked versions.
- pacman fetches a signature only from the server of its package. A mirror that has the package without its signature stops the transaction.
- So `nacre upgrade system` downloads the packages first. When that download fails, it downloads again from the archive alone, up to three times, then installs. The ISO installation downloads again from the archive alone once.
- With `arch.snapshot`, the repository dependencies of AUR packages download from the archive, not from the mirrors.
- A manual `pacman -S` gets no retry. Run `nacre upgrade system`, or remove the failing mirror.
- Without `arch.snapshot`, the mirrors become the `Server` list.
- With neither option, Nacre leaves `/etc/pacman.d/mirrorlist` alone.
- When the options go away, Nacre restores the original mirrorlist.
- `nacre checkhealth` reads `lastsync` from each declared mirror, with a timeout of 5 seconds.
- It names each mirror that does not answer with its sync time, or that last synced more than one day ago. Replace that mirror in `arch.mirrors`.
- `nacre install` declares the first five `https` mirrors of `/etc/pacman.d/mirrorlist` that contain `$repo` and `$arch`. It skips the Arch Linux Archive and its official mirror.
- `arch.mirrors` is Arch-only.

## Undeclared packages

Nacre uses no AUR helper.

- `nacre upgrade system` upgrades each installed repository package, also an undeclared one. With `arch.snapshot`, it moves each one to the archive date.
- Nacre never removes, locks or builds an undeclared package. An AUR helper upgrades an undeclared AUR package.
- An AUR helper that upgrades a declared AUR package moves it off its lock. For a package without `hold`, `nacre checkhealth` warns, and the next `nacre upgrade system` builds the locked commit again.
- A held package keeps the build of the AUR helper.
- To lock an AUR helper itself, declare it, such as `yay.arch.aur = true;`.

## Limits

- `nacre upgrade system` restarts a running `nix-daemon.service` when it upgrades the `nix` package. A manual `pacman -Syu` does not. Then run `sudo systemctl restart nix-daemon`.
- `nacre upgrade system` removes a withdrawn package that Nacre installed. `nacre plan` lists the removal first.
- A package that existed before Nacre stays. A package that another installed package needs stays as a dependency.
- A declared package that pacman installed as a dependency becomes explicit while it is declared, so the removal of its last requirer keeps it. Its withdrawal marks it as a dependency again.
- `nacre uninstall` removes each package that Nacre installed, except the owner of an account's login shell.
- Only `nacre upgrade system` and `nacre install` install and upgrade packages on Arch. A new declared package stops `nacre switch` until then.
- Arch and NixOS install different versions of one package. The Arch repositories and the nixpkgs lock set them.
- `hold` does not apply to a package that Home Manager installs. The flake lock pins it.
- `hold` is Arch-only.
- `hold = true` alone also installs the package. Add `manage = false` to hold a package that Nacre does not install.
- Dependency resolution can fail when another package needs a newer version of a held package.
- Manual pacman operations ignore `hold`.

These declarations fail evaluation. The message names the package:

- Withdrawing a required package, or changing its platform names.
- `manage = false` without `hold`.
- `enable = false` for a name that no inventory lists.
- `hold`, `manage = false` or `arch` for a package that Home Manager installs.
- A machine entry that adds a package that Home Manager installs, such as `winboat` without `programs.winboat.enable`.
- Two logical names that select the same Arch package.
- A `nix` path that nixpkgs does not provide as a package. This rule applies on NixOS, and on Arch to a package that Home Manager installs.

## Inspect packages

Run `nacre packages` to list each declared package. It changes nothing.
It also lists each package that a home installs outside `packages`, such as the package of `programs.git`. These rows have the KIND `home`.

| Column | Value |
| --- | --- |
| `NAME` | The logical name |
| `NATIVE` | The Arch package name on Arch, or the nixpkgs path on NixOS. `-` for Nacre's own home packages, a `home` row, or a Home Manager package on NixOS |
| `MANAGER` | pacman, AUR, LizardByte, NixOS or Home Manager |
| `OWNER` | The inventories that list it, such as `desktop` or `profile-base`, `machine`, or `home-manager` for a `home` row |
| `KIND` | `required`, `default`, `machine`, `hold-only` or `home`. A held package that Nacre does not install is `hold-only`. |
| `STATE` | For a package on Arch: `installed` or `missing`. On NixOS: `installed` or `pending`. For a Home Manager package: `in this home`, `pending` or `not in this home`. |

A `home` row comes from the home configuration: a Home Manager `programs` or `services` module, the account's `homeConfig` or `homeModules`.
One name can have a declared row and a `home` row, such as the pacman `zsh` and the Home Manager `zsh` of `programs.zsh`.
A Home Manager package is `pending` when this account will receive it with the next home activation.
The state compares logical names with the active home generation, so a lock update does not change it.
A `home` row compares the Nix package name instead, so a rename in nixpkgs shows the new name as `pending` until the next home activation.

On Arch, after the table, `nacre packages` lists two groups:

- Unmanaged: explicitly installed pacman packages that no entry declares. A withdrawn package that existed before Nacre is unmanaged.
- Duplicates: declared packages that another manager also installs explicitly.

A Home Manager package in this home is a duplicate when pacman lists the package of its `NATIVE` name as explicitly installed.
Nacre does not check `home` rows for duplicates.
An AUR entry installed from a sync repository is a duplicate too.
A pacman entry installed as a foreign package is a duplicate too.

`nacre checkhealth` reports all duplicates in one `warn` line.
For each duplicate, the line gives the `pacman -Rns` command when no other package requires the native copy.
Otherwise it names the packages that require the native copy.

`nacre packages --json` prints the same report as one JSON object:

- `packages`: one object for each row, with `name`, `native`, `manager`, `owner`, `kind`, `hold` and `state`. `manager` is `pacman`, `aur`, `lizardbyte`, `nixos` or `home-manager`. One name can have two objects; `kind` tells them apart.
- `unmanaged`: the names of the unmanaged packages.
- `duplicates`: one object with `name` and `reason` for each duplicate.

On NixOS, `unmanaged` and `duplicates` are null.

## Change Nacre's packages

The header of [`modules/packages/catalog.nix`](../modules/packages/catalog.nix) tells you how to add and withdraw a package in Nacre.
Run `just docs` after each change to the catalog or an inventory.
The `docs-reference` check fails while the package reference is stale.
