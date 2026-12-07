# Firewall

Nacre generates one nftables table, `inet nacre`, and loads it with one unit. Arch and NixOS load the same ruleset. Other tables stay, such as those of Tailscale, Podman, libvirt and NetworkManager.

The table denies incoming and forwarded traffic and allows outgoing traffic, except where the options below allow it.

## Options

| Option | Effect |
| --- | --- |
| `networking.firewall.enable` | Loads the table. `false` withdraws the unit and the table. |
| `logging` | `refused` (default) logs refused new connections. `off` logs nothing. |
| `rules` | Incoming TCP or UDP ports on each interface, over IPv4 and IPv6. |
| `trustedInterfaces` | Interfaces whose input, and forwarding from and to them, the table accepts. |
| `interfaceRules` | Incoming ports on one interface, optionally from a source subnet and to a destination address. |
| `forwardRules` | Forwarding from an input interface, to an output interface, or both, optionally from a source subnet. |

A name that ends in `*` matches each interface with that prefix. A rule that two declarations name loads once. A rule with a subnet or address matches its address family only. A rule without one matches IPv4 and IPv6.

```nix
networking.firewall = {
  rules = [ { protocol = "tcp"; fromPort = 8080; } ];
  interfaceRules = [
    { interface = "eth1"; protocol = "tcp"; fromPort = 9100; from = "192.168.1.0/24"; }
  ];
};
```

## Feature rules

| Feature | Rules |
| --- | --- |
| SSH | The port of `services.ssh.remote`, over TCP. |
| Tailscale | `tailscale0` is a trusted interface. The firewall accepts the Tailscale UDP listener on all interfaces. |
| Virtualization | DHCP, DHCPv6 and DNS input from `podman*` and `virbr*`. Forwarding from and to these bridges. |
| Hotspot | DHCP input on the AP interface. DNS input from the AP subnet. Forwarding from the AP to the uplink. |

`services.tailscale.port` sets the daemon and firewall port. The default is `41641`.
Set `services.tailscale.openFirewall = false` to withdraw the automatic UDP rule.
If you override the native listener, set `services.tailscale.port` to match it or turn off automatic opening.
tailscaled writes its own rules to nftables.

On Arch, Nacre writes the port and firewall mode to `/etc/default/tailscaled`. A change of this file restarts tailscaled once, as the switch does on NixOS. The restart can cut a session over Tailscale. Rerun `nacre switch` when the session drops.

## Ruleset

`/etc/nacre-firewall.nft` holds the ruleset. It replaces the table in one transaction. A second load changes nothing.

- `input`: drop invalid packets. Accept established traffic, loopback and the UFW default ICMP, ICMPv6, DHCP client, mDNS and UPnP packets. Then accept trusted interfaces and declared rules. Drop broadcast and multicast without a log line. Log and drop the rest.
- `forward`: drop invalid packets. Accept established traffic, published container ports (`ct status dnat`) and the UFW default ICMP and ICMPv6 types. Then accept trusted interfaces and declared forward rules. Log and drop the rest.
- `output`: accept.

The feature also sets the kernel settings of UFW's `sysctl.conf` as defaults, such as `rp_filter = 1` and `accept_redirects = 0`.

## Units

`nacre-firewall.service` loads the table before `network-pre.target`. A ruleset change reloads the table in one transaction. The table never goes away during a change. Stop or withdrawal removes the table.

When the ruleset does not load, `nacre-firewall-fallback.service` loads a fallback table. It accepts loopback and established traffic and drops all other input and forwarding. The next successful start of `nacre-firewall.service` replaces it.

On Arch, `nacre-ufw-disable.service` runs `ufw disable` at each boot after the table loads. Nacre never enables UFW again. The deployment stops while `nftables.service` is enabled or active, because `/etc/nftables.conf` flushes each table.

On NixOS, the platform sets `networking.firewall.enable = false`. Evaluation fails when `nixosModules` set `networking.nftables.enable`.

## Logging

Refused new connections go to the kernel log, at most 5 each minute with a burst of 10. The prefixes are `[nacre in] ` and `[nacre fwd] `.

```bash
journalctl -k --grep 'nacre (in|fwd)'
```

## Troubleshooting

Show the loaded table:

```bash
sudo nft list table inet nacre
```

Trace one packet through each table. Add a trace rule in a separate table, then remove the table:

```bash
sudo nft add table inet trace
sudo nft 'add chain inet trace pre { type filter hook prerouting priority -350; }'
sudo nft add rule inet trace pre tcp dport 8080 meta nftrace set 1
sudo nft monitor trace
sudo nft delete table inet trace
```

A failed unit shows in `nacre checkhealth`. Read its log with `journalctl -u nacre-firewall.service`.
