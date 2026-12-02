# Migration

This version keeps no compatibility with the state of older versions. Each section migrates a machine from one older version or layout.

## From 0.14.x

Nacre 0.15 replaces UFW with its own nftables table. Do these steps on the machine:

1. With the installed 0.14 Nacre, run `nacre purge`. UFW stays active.
2. Remove `networking.firewall.provider` from the configuration. Map the old options:
   - `logging`: `"off"` stays `"off"`. Each other level becomes `"refused"`.
   - Manual UFW rules: declare them as `rules`, `interfaceRules` or `forwardRules`.
3. Run `nacre upgrade self`. The deployment loads the Nacre table first, then disables UFW.

A deployment stops on a receipt record of a kind that 0.15 does not know. Purge with 0.14 first.

## From 0.11.x

Do these steps on the machine:

1. With the installed 0.11 Nacre, run `nacre purge`.
2. Run `nacre upgrade self`. It adopts this version, shows the plan, then switches.

Purge keeps packages, accounts, data and the current system settings. The new deployment adopts the existing files and saves them as originals.

## Home module arguments

The `capabilities`, `hardware`, `hostName` and `platform` arguments of home modules are gone. Use the [home module arguments](configuration.md#home-module-arguments) `nacreConfig` and `user`:

```nix
# Before: { lib, capabilities, hardware, ... }:
{ lib, nacreConfig, ... }:
{
  xdg.configFile.openrazer = lib.mkIf nacreConfig.hardware.openrazer.active {
    source = ./files/openrazer;
    recursive = true;
  };
  # Before: capabilities.programs.sunshine.enable
  xdg.configFile."sunshine/sunshine.conf" = lib.mkIf nacreConfig.programs.sunshine.enable {
    source = ./files/sunshine.conf;
  };
}
```

`hardware.openrazer` becomes `nacreConfig.hardware.openrazer.active`. `capabilities.tailscale` becomes `nacreConfig.services.tailscale.enable`. `hostName` becomes `nacreConfig.networking.hostname.name`.

## CPU microcode

An existing AMD host that used the graphics setting to select microcode needs a `hardware.cpu.microcode` declaration.

## Machine-owned GitLab Runner integration

When you adopt the [Runner feature](gitlab-runner.md), remove duplicate machine-owned Runner option declarations, package contributions and wrappers.
Keep the public instance files and their dependencies.
Set `services.gitlabRunner.enable = false` to keep reconciliation separate from deployment.
Keep registrations and mutable state in their existing locations.

## From `~/.config/nix` (before 0.1.0)

Deploy 0.1.x before you move the checkout. Then `/etc/nix/nix.conf` gets the managed flakes settings:

```bash
nacre switch
grep -A6 'BEGIN nix-config settings' /etc/nix/nix.conf
mv ~/.config/nix ~/.config/nacre
```

Version 0.2.0 removes the transitional user `nix.conf`. If you updated without a deployment of 0.1.x, pass `--extra-experimental-features 'nix-command flakes'` to the first `nix run .#nacre`. Nacre still discovers either checkout location.

## Out of a Nacre clone (before 0.5.0)

Before you update a clone that contains personal machine files, move them out:

```bash
mkdir ~/machine && cd ~/machine && git init
cp ~/.config/nacre/templates/machine/flake.nix .
cp -r ~/.config/nacre/{configuration.nix,hosts,homes} .
git add -A
nacre --dir ~/machine plan
```

1. Restore the necessary dotfiles with `git show v0.4.0:files/home/...`.
2. Project them through [home modules](configuration.md#users-and-homes).
3. Declare applications that the baseline removed with [`packages.<name>`](packages.md).
4. Replace the old checkout with the machine flake.
5. Run `nacre switch`.
