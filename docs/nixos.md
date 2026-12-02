# NixOS

Nacre runs the `minimal` role on NixOS from the same typed policy as on Arch.
One configuration gives the same effect on both platforms, except where this guide names a difference.

## Machine flake

Set `deployment.platform = "nixos"` and `role = "minimal"` in `configuration.nix`.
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
- Nacre does not set the login shell on either platform. Set `users.users.<name>.shell` in `nixosModules`.
- A removed account or group is disabled and never deleted; its UID, home and files stay.
- A native package comes from its nixpkgs path in the [package catalog](../modules/packages/catalog.nix). NixOS skips a package with `nix = false`.
- A removed sysctl key keeps its last value until the next boot.
- `purge`, `forget`, `rollback`, `generations`, `changes`, `install`, `ai`, `hotspot` and `noctalia` exit 2 on NixOS.

## Unsupported features

These options fail evaluation on NixOS:

- `desktop.enable`, `programs.sunshine.enable` and `hardware.openrazer.enable`.
- `programs.ai.llama.enable` and `programs.ai.claudeDesktop.enable`.
- `services.gitlabRunner.enable`, `networking.hotspot.enable` and `services.powerpanel.enable`.
- `boot.grub.kernelParams`, `security.fileCapabilities` and `systemd.user.enabledUnits`.
- `packages.<name>.hold` and `manage = false`.
- `arch.extensions` and a role other than `minimal`.

The NixOS firewall is off. Nacre loads its own nftables table, as on Arch. `networking.nftables.enable` in `nixosModules` fails evaluation. See [Firewall](firewall.md).
