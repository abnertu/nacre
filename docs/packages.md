# Packages

Nacre declares each package by a logical name, such as `gh` or `ripgrep`.
The distribution or Nix installs each package.
The [package reference](reference/packages.md) lists each package in the catalog and the inventories.

## Declare packages

Declare packages under `packages` in the machine's `configuration.nix`:

```nix
packages = {
  meld = { };                             # add a distribution package
  onlyoffice.arch.aur = "onlyoffice-bin"; # add an AUR package
  yq.source = "nix";                      # add a Nix package to every home
  ripgrep.source = "native";              # change the source of a Nix default to native
  yt-dlp.enable = false;                  # withdraw a default package
  ghostty.hold = true;                    # keep the installed version through upgrades
  linux = { manage = false; hold = true; }; # hold a package that Nacre does not install
};
```

Each entry has these fields:

| Field | Effect |
| --- | --- |
| `enable` | `false` withdraws a default package. |
| `manage` | `false` installs nothing and keeps only `hold`. |
| `source` | `native` selects the distribution. `nix` selects Home Manager. |
| `hold` | `nacre upgrade system` keeps the installed native package at its version, as pacman's `--ignore` does. |
| `arch` | A pacman name, or `{ aur = <name>; }`. `aur = true` selects the AUR package of the logical name. |
| `nix` | An attribute path in nixpkgs. On NixOS, a native package comes from this path too. |

A machine `arch` or `nix` field replaces the catalog mapping completely.

## Sources

A `native` package comes from the distribution.
On Arch, pacman installs repository and LizardByte packages.
yay installs AUR packages.
On NixOS, the system installs the package from its nixpkgs path.

A `nix` package comes from nixpkgs through Home Manager.
A feature entry reaches every home, unless its inventory names a profile.
A profile entry reaches only the homes that select the profile.
The workstation profile also needs the desktop.
A machine entry for a name that no enabled inventory lists reaches every home.

Some packages accept only one source:

- A distribution-only (`distroOnly`) package accepts only `native`. GUI applications, fonts, themes and desktop components are distribution-only.
  A GUI package uses Nix only when it needs patches that only a Nix overlay applies reasonably. Its feature guide gives the reason, as for [WinBoat](desktop.md#winboat). On Arch, Nacre builds a patched native package instead, as for [Noctalia](desktop.md#patched-noctalia).
- A Nix-only package accepts only `nix`. No distribution package provides it, as with `nix-output-monitor`.
- An Arch-only package has `nix = false` in the catalog and accepts only `native`. NixOS skips it, as with `pacman-contrib`.

## Required and default packages

Each feature and profile lists its packages in an inventory.
A required package is one that a Nacre unit, session, alias or configuration file starts or loads.
A machine cannot withdraw a required package, change its source or change its platform names.
A machine can withdraw a default package or change its source.

## Locked package versions

`arch.snapshot` locks the Arch repository packages to one Arch Linux Archive date. `nacre install` sets it to yesterday:

```nix
arch.snapshot = "2026-12-01";
```

- Nacre writes `/etc/pacman.d/mirrorlist` with the archive of that date, before each package transaction. It saves the original and restores it when the option goes away.
- `nacre upgrade system` moves the date in `configuration.nix` to yesterday, in UTC. Then it upgrades. Commit `configuration.nix` after the update.
- With a locked date, an update refreshes each database and downgrades a package that is newer than the archive.
- `nacre rollback` on Arch runs the earlier deployment with `--update`, so the host gets the packages of that deployment's date.
- The archive has no AUR or LizardByte packages. Their packages follow their sources.
- Null follows the configured mirrors.

## Mirrors

`arch.mirrors` lists Arch mirrors in order of preference:

```nix
arch.mirrors = [
  "https://mirror.example.org/archlinux/$repo/os/$arch"
];
```

- Each URL uses `https` and contains `$repo` and `$arch`.
- With `arch.snapshot`, each mirror becomes a `CacheServer`. The archive of the date stays the only `Server`.
- pacman downloads databases from the archive only. It downloads each package file from the first mirror that has it, else from the archive.
- pacman checks each package file against the archive database and its signature, so a mirror cannot change the locked versions.
- pacman fetches a signature only from the server of its package. A mirror that has the package without its signature stops the transaction.
- So `nacre upgrade system` downloads the packages first. When that download fails, it downloads again from the archive alone, then installs. The ISO installation does the same.
- With `arch.snapshot`, the repository dependencies of AUR packages download from the archive, not from the mirrors.
- A manual `pacman -S` gets no retry. Run `nacre upgrade system`, or remove the failing mirror.
- Without `arch.snapshot`, the mirrors become the `Server` list.
- With neither option, Nacre leaves `/etc/pacman.d/mirrorlist` alone.
- When the options go away, Nacre restores the original mirrorlist.
- `nacre install` declares the first five `https` mirrors of `/etc/pacman.d/mirrorlist` that contain `$repo` and `$arch`. It skips the Arch Linux Archive.
- `arch.mirrors` is Arch-only.

## Limits

- `nacre upgrade system` removes a withdrawn native package that Nacre installed. `nacre plan` lists the removal first.
- A package that existed before Nacre stays. A package that another installed package needs stays as a dependency.
- `nacre uninstall` removes each package that Nacre installed, except the owner of an account's login shell.
- A native package whose source changes to `nix` follows the same rule.
- Only `nacre upgrade system` and `nacre install` install and upgrade native packages.
- `hold` applies only to native packages. The flake lock pins Nix packages.
- `hold = true` alone also installs the package. Add `manage = false` to hold a package that Nacre does not install.
- Dependency resolution can fail when another package needs a newer version of a held package.
- Manual pacman operations ignore `hold`.

These declarations fail evaluation. The message names the package:

- Withdrawing a required package, or changing its source or platform names.
- `manage = false` without `hold`, or with source `nix`.
- `enable = false` for a name that no inventory lists.
- `hold = true` with source `nix`.
- Two logical names that select the same Arch package.
- Source `nix` for a distribution-only package, or source `native` for a Nix-only package.
- A `nix` path that nixpkgs does not provide as a package.

## Inspect packages

Run `nacre packages` to list each declared package. It changes nothing.
It also lists each package that a home installs outside `packages`, such as the package of `programs.git`. These rows have the KIND `home`.

| Column | Value |
| --- | --- |
| `SOURCE` | `native` or `nix` |
| `NATIVE` | The Arch package name on Arch, the nixpkgs path on NixOS, or `-` for a Nix-only package, Nacre's own home packages or a `home` row |
| `MANAGER` | pacman, AUR, LizardByte, NixOS or Nix |
| `OWNER` | The inventories that list it, such as `desktop` or `profile-base`, `machine`, or `home-manager` for a `home` row |
| `KIND` | `required`, `default`, `machine`, `hold-only` or `home`. A held package that Nacre does not install is `hold-only`. |
| `STATE` | For a native package on Arch: `installed` or `missing`. On NixOS: `installed` or `pending`. For a Nix package: `in this home`, `pending` or `not in this home`. |

A `home` row comes from the home configuration: a Home Manager `programs` or `services` module, the account's `homeConfig` or `homeModules`.
One name can have a declared row and a `home` row, such as the native `zsh` and the Nix `zsh` of `programs.zsh`.
A Nix package is `pending` when this account will receive it with the next home activation.
The state compares logical names with the active home generation, so a lock update does not change it.
A `home` row compares the Nix package name instead, so a rename in nixpkgs shows the new name as `pending` until the next home activation.

On Arch, after the table, `nacre packages` lists two groups:

- Unmanaged: explicitly installed native packages that no entry declares. A withdrawn package that existed before Nacre is unmanaged.
- Duplicates: declared packages that another manager also installs explicitly.

A declared Nix package in this home is a duplicate when pacman lists its Arch package as explicitly installed.
Nacre does not check `home` rows for duplicates.
An AUR entry installed from a sync repository is a duplicate too.
A pacman entry installed as a foreign package is a duplicate too.

`nacre checkhealth` reports all duplicates in one `warn` line.
For each duplicate, the line gives the `pacman -Rns` command when no other package requires the native copy.
Otherwise it names the packages that require the native copy.

`nacre packages --json` prints the same report as one JSON object:

- `packages`: one object for each row, with `name`, `source`, `native`, `manager`, `owner`, `kind`, `hold` and `state`. `manager` is `pacman`, `aur`, `lizardbyte`, `nix` or `nixos`. One name can have two objects; `kind` tells them apart.
- `unmanaged`: the names of the unmanaged packages.
- `duplicates`: one object with `name` and `reason` for each duplicate.

On NixOS, `unmanaged` and `duplicates` are null.

## Change Nacre's packages

The header of [`modules/packages/catalog.nix`](../modules/packages/catalog.nix) tells you how to add and withdraw a package in Nacre, and how to change its default source.
Two inventories that give one package different sources fail evaluation with `inventories <names> give <package> different sources`.
Give the package the same source in each inventory.
Run `just docs` after each change to the catalog or an inventory.
The `docs-reference` check fails while the package reference is stale.
