# NixOS

Nacre runs the `minimal` and `workstation` roles on NixOS from the same typed policy as on Arch.
One configuration gives the same effect on both platforms, except where this guide names a difference.

## Machine flake

Set `deployment.platform = "nixos"` and a `role` in `configuration.nix`.
A `workstation` machine also sets `programs.sunshine.enable = false`, because NixOS does not support Sunshine.
Pass native NixOS settings, such as the hardware configuration, the boot loader and `system.stateVersion`, as `nixosModules`.
Pass `self`, so that the system records the revision of the machine flake:

```nix
{
  inputs.nacre.url = "github:abnertu/nacre";
  outputs = { self, nacre, ... }: nacre.lib.mkFlake {
    inherit self;
    modules = [ ./configuration.nix ];
    nixosModules = [ ./hardware-configuration.nix ];
  };
}
```

The flake has `nixosConfigurations.<hostname>`, `#deployment` and `nixosModules.default`, the realization alone.
A definition in `nixosModules` that conflicts with Nacre needs `lib.mkForce`.

## Deploy

`nacre plan` shows the dry activation of the new system and changes nothing.
`nacre switch` makes the new system the current system and the boot default, as `nixos-rebuild switch` does.
`nacre upgrade system` does the same, because `flake.lock` pins every package.
`nixos-rebuild switch --flake .#<hostname>` also deploys the machine.

The deployment user's home evaluates as on Arch.
The system embeds that home and activates it at boot and at each switch.
A system rollback also rolls back that home.

`nacre checkhealth` compares the checkout's commit with the revision of the current system, and the booted kernel with the current kernel.
`nacre packages` reports a system package as `installed` when the current system holds it, else `pending`.

## Differences from Arch

- Nacre declares the login accounts. They need not exist before deployment.
- Nacre gives the deployment user zsh as its login shell, the shell that its home configures. Other accounts keep the NixOS default. On Arch, each account keeps its own shell.
- The system installs each package from its nixpkgs path in the [package catalog](../modules/packages/catalog.nix). NixOS skips a package with `nix = false` unless a NixOS module loads it.
- NixOS modules load some desktop packages: fcitx5 and its addons, the PipeWire parts, Thunar and its plugins, mpv with its MPRIS script and the portals. Each follows its package declaration.
- A package whose name starts with `fcitx5-` is a fcitx5 addon. `fcitx5-gtk`, `fcitx5-qt` and `fcitx5-configtool` are part of fcitx5. A withdrawn `fcitx5-configtool` leaves the fcitx5 package.
- Give a Qt-based fcitx5 addon its `qt6Packages` path in `packages.<name>.nix`.
- fontconfig finds the fonts of each system package, as on Arch.
- A plugin also loads its parent package, as pacman installs a dependency on Arch. For example, `mpv-mpris` without `mpv` loads mpv with its MPRIS script.
- The `gvfs-*` backend packages are part of gvfs. While all of them are declared, NixOS uses the prebuilt gvfs.
- A withdrawn backend gives a gvfs that is built without it. This build runs from source.
- Each backend brings what its Arch dependencies install:
  - `gvfs-mtp`: the libmtp udev rules.
  - `gvfs-afc`: the usbmuxd udev rule and unit, and the `usbmux` system account and group. A withdrawal disables the account and keeps it.
  - `gvfs-gphoto2`: the libgphoto2 udev rules.
  - `gvfs-wsdd`: the `wsdd` program.
- gvfs on NixOS also has the `afp`, `afp-browse` and `archive` backends, which Arch does not ship.
- `pipewire-audio` is part of PipeWire on NixOS. A withdrawal does not remove it.
- nixpkgs has no Noto Sans TC. `noto-fonts-tc-vf` installs Noto Sans CJK TC, and fontconfig substitutes it for Noto Sans TC.
- The desktop stack comes from the `nixpkgs-unstable` input of Nacre: Hyprland, hyprpolkitagent, its portal, Quickshell, Noctalia, UWSM and Vicinae. The bundled configuration targets the versions that Arch ships.
- The Qt 6 plugins that this stack loads come from the same input: the qt6ct style and the fcitx5 input context. fcitx5, its addons and `fcitx5-configtool` follow them. The GTK and Qt 5 input modules stay on the stable release.
- nixpkgs has no `ttf-droid` and no `zen-browser`. NixOS skips them.
- `uninstall`, `forget`, `changes`, `install`, `ai` and `hotspot` exit 2 on NixOS.
- NixOS has no pacman cache, so it ignores `arch.paccache.enable`.
- With `desktop.noctalia.patch`, the overlay patches Noctalia. See [Patched Noctalia](desktop.md#patched-noctalia).
- `nacre noctalia deploy` switches the whole system. See [Deploy Noctalia preferences](desktop.md#deploy-noctalia-preferences).

## Unsupported features

These options fail evaluation on NixOS:

- `programs.sunshine.enable` and `hardware.openrazer.enable`.
- `programs.ai.llama.enable` and `programs.ai.claudeDesktop.enable`.
- `services.gitlabRunner.enable`, `networking.hotspot.enable` and `services.powerpanel.enable`.
- `boot.grub.kernelParams`, `security.fileCapabilities` and `systemd.user.enabledUnits`.
- `packages.<name>.hold` and `manage = false`.
- `arch.extensions` and `role = "runner"`.

The NixOS firewall is off. Nacre loads its own nftables table, as on Arch. `networking.nftables.enable` in `nixosModules` fails evaluation. See [Firewall](firewall.md).
