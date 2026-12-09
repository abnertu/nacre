# System settings

The system adapter owns locale, timezone, console, hostname, hotspot and selected native service settings. Core adapters own the remaining native files, units, group memberships, system accounts and kernel parameters. Their Nix-generated manifests define both convergence and uninstall. Home Manager does not own these `/etc` files.

| Options | Native resources |
| --- | --- |
| `i18n`, `time`, `console` | Locale, timezone, keymap and font |
| `networking.hostname`, `networking.hotspot` | Hostname and an existing NetworkManager AP |
| `services.timesyncd`, `services.journald`, `services.logind`, `services.fstrim`, `services.powerpanel` | Native settings, service state and UPS configuration |

Preflight checks files, ownership, commands and units before mutations. Missing interfaces or resources, conflicting providers and failed queries stop the core stage. Before the first adoption, inspect current ownership from a local session that permits recovery. Examine networking, time sync, storage discard and console settings carefully. See [Wi-Fi hotspot](#wi-fi-hotspot) to create the AP connection.

[Firewall](firewall.md) describes the nftables firewall.

When a setting goes away, Nacre returns it to its state before Nacre. The system receipt `/var/lib/nix-config/arch/receipts/system.json` records each change:

- A drop-in goes away. systemd reloads and the service restarts. logind changes apply after the next boot.
- The locale, console, time zone and hostname get their values before Nacre back. A file that Nacre created goes away.
- The `locale.gen` block goes away, and `locale-gen` runs.
- The hotspot connection gets its properties back. An AP that Nacre brought up goes down. The connection and its credentials stay.

A value that changed since Nacre set it stops the deployment. Restore it, or run `nacre forget <kind>:<name>` to leave it unmanaged. The kinds are `dropin`, `locale`, `console`, `timezone`, `hostname` and `hotspot`.

## Locales

`i18n.generated` and `i18n.lang` accept a supported UTF-8 locale. This is a name that glibc's `SUPPORTED` list gives with the charset `UTF-8`. Examples are `en_US.UTF-8`, `ur_PK`, `sr_RS@latin` and `C.UTF-8`. The option type checks the syntax of the name: a language, an optional territory, an optional `.UTF-8` and an optional modifier. A name of another charset, such as `en_US.ISO-8859-1`, stops the evaluation.

Each platform checks the name against glibc's list. On NixOS, the `glibcLocales` build refuses a name outside the list. On Arch, preflight compares each name in `i18n.generated` with `/usr/share/i18n/SUPPORTED`. A name without a `<name> UTF-8` line stops the deployment before `/etc/locale.gen` changes. A host without `SUPPORTED` gets no check.

## Kernel modules and sysctl

Features declare the kernel settings that they need. Nacre loads the declared modules before it starts system units. Bluetooth enables the `bluetooth` module. Virtualization loads `bridge`, `br_netfilter` and `veth` and enables IPv4 and IPv6 forwarding and bridge filtering. The hotspot and Tailscale enable IPv4 forwarding. A service outside Nacre that needs forwarding, such as Docker, needs its own `boot.kernel.sysctl` keys. Change the kernel settings with these options:

- Override a sysctl key.
- Set a key to `null` to withdraw management.
- Replace the module list with `lib.mkForce`.

## GRUB kernel arguments

Declare arguments for normal Linux entries with `boot.grub.kernelParams`:

```nix
boot.grub.kernelParams = [ "fbcon=nodefer" ];
```

This option requires an installed Arch GRUB menu at `/boot/grub/grub.cfg`.
Declare each argument once as a name or a `name=value` pair without spaces.
Nacre keeps matching arguments from GRUB defaults and adds missing arguments through a drop-in.
Fix conflicting values or dynamic kernel assignments in the native GRUB defaults before deployment.
Nacre checks the generated menu before replacing it. Reboot to apply the new arguments.
Removal or uninstall removes the drop-in and regenerates the menu from the native defaults.

If regeneration fails, fix the reported cause and repeat the command. The last valid menu stays in place.

## SSH remote login

`services.ssh.remote` runs an OpenSSH server for remote login. Arch and NixOS get the same settings:

```nix
services.ssh.remote = {
  enable = true;
  port = 2222;
  authorizedKeys.alice = [ "ssh-ed25519 AAAA... alice@laptop" ];
};
```

- sshd accepts keys only. Set `passwordAuthentication = true` to accept passwords too.
- Root cannot log in. Keyboard-interactive login stays off.
- Nacre writes the keys of each account to `/etc/ssh/authorized_keys.d/<account>`. Keys in `~/.ssh/authorized_keys` work too.
- Each account in `authorizedKeys` must be a login account in `users.users`.
- The [firewall](firewall.md#feature-rules) accepts the port.
- sshd makes its host keys at its first start. Nacre does not manage them.

Before you change the port or the keys over SSH, keep the current session open. Then test a new login.

On Arch, Nacre writes `/etc/ssh/sshd_config.d/00-nix-config.conf`. sshd keeps the first value that it reads, so this drop-in wins over the other drop-ins. `Port` lines add up: a `Port` line in another file keeps that port open too. Remove such lines. A change reloads `sshd.service`, and open sessions stay. Nacre saves a key file that already exists, and withdrawal restores it.

Withdrawal removes the drop-in and the key files. On Arch, an sshd that ran before Nacre keeps running and reloads its own configuration. Otherwise, sshd stops.

## PowerPanel (CyberPower UPS)

`services.powerpanel` manages `/etc/pwrstatd.conf`, the `powerpanel` AUR package and `pwrstatd.service`. A power failure starts a shutdown at once only with `powerfailShutdown`. Otherwise, a Battery Low event starts it, as `lowbattThreshold` and `runtimeThreshold` define. Before you change the policy, inspect `powerfailShutdown`, `lowbattThreshold`, `runtimeThreshold` and `lowbattShutdown`.

The deployment user joins `power`. Thus it can run `pwrstat -status` and `pwrstat -config` without root. A changed daemon configuration restarts a running service once, through `restartTriggers`.

## Wi-Fi hotspot

Nacre adopts a NetworkManager AP connection by unique name and manages its public properties. `nacre hotspot prepare` creates that connection. NetworkManager retains the UUID, WPA credentials and other fields. The adapter does not read or print the password.

### Preparing the connection

Before you deploy with `networking.hotspot`, do these steps:

1. Start NetworkManager. On a new host, deploy once without `networking.hotspot`.
2. Declare `networking.hotspot`.
3. Run `nacre hotspot prepare`. Type the password twice.
4. Make sure that the declared wireless and uplink interfaces exist.
5. Make sure that no other connection holds the wireless interface.

```bash
nacre hotspot prepare
nacre switch
```

Prepare creates a WPA2 (RSN, CCMP) AP with the declared properties and `autoconnect` off. It writes the password only into a root-only keyfile under `/etc/NetworkManager/system-connections/`. A password has 8 to 63 printable ASCII characters, or 64 hex digits. Prepare stops and writes nothing when the connection or its keyfile exists. When NetworkManager does not load the keyfile, prepare removes it again. You can also create the connection by hand.

The deployment applies the declared `autoconnect`. With `autoconnect = true`, it starts the AP. With `autoconnect = false`, run `nmcli connection up <connection>`.

Set `networking.hotspot.interface` and `.uplink` for the hardware. Otherwise, disable the feature. Missing interfaces, duplicate or non-AP connections, unsafe ownership and failed queries stop the system preflight.

### Deploying and verifying

```bash
nacre switch
nmcli -f DEVICE,TYPE,STATE device status
sudo nft list table inet nacre
```

Changed AP properties can activate the connection again and briefly disconnect clients. An unchanged healthy AP keeps running. With the firewall, Nacre accepts IPv4 DHCP, gateway DNS and forwarding for the chosen subnet and uplink. NetworkManager supplies NAT. Other traffic stays default-deny.

Check address assignment, DNS and internet access from a client. `iw dev <interface> info` shows radio state.

## Changes and recovery

Adapters compare content, owner and mode before atomic replacement. logind changes wait until reboot. The adapter does not restart an active login session. fstrim keeps the native schedule with catch-up disabled. It refuses conflicting schedules.

To recover from a failure, follow [Recovery](operation.md#recovery).
