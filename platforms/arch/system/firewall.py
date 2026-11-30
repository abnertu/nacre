"""UFW convergence for declared service ports and the hotspot."""

from __future__ import annotations

import contextlib
import ipaddress
import re
import shlex
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from nix_adapter import Change, Conflict, Native, assignments
from schema import Hotspot, Rule

UFW_DEFAULTS = "/etc/default/ufw"
LOGGING_LEVELS = ("off", "low", "medium", "high", "full")

if TYPE_CHECKING:
    from runtime import System


def format_port_range(from_port: int | str, to_port: int | str | None = None) -> str:
    """Format a port or port range as a string like '80' or '27031:27036'."""
    return (
        str(from_port)
        if to_port is None or to_port == from_port
        else f"{from_port}:{to_port}"
    )


def parse_ufw_status(text: str) -> dict[str, Any]:
    """Parse 'ufw status verbose' output into structured policy and rules."""
    if text.strip() == "Status: inactive":
        return {"active": False, "rules": set()}
    if not text.startswith("Status: active\n"):
        raise Conflict("unrecognized UFW status")

    policy = re.search(
        r"^Default: (deny|allow|reject) \(incoming\), (deny|allow|reject) \(outgoing\), (deny|allow|reject|disabled) \(routed\)$",
        text,
        re.M,
    )
    logging = re.search(r"^Logging: (off|on \((low|medium|high|full)\))$", text, re.M)
    profiles = re.search(r"^New profiles: (skip|allow|deny|reject)$", text, re.M)
    if not policy or not logging or not profiles:
        raise Conflict("incomplete UFW status")

    rules: set[tuple[str, str, bool]] = set()
    for line in text.splitlines():
        match = re.fullmatch(
            r"(\d+(?::\d+)?)/(tcp|udp)\s*(\(v6\))?\s+ALLOW IN\s+Anywhere(?: \(v6\))?\s*(?:#.*)?",
            line,
        )
        if match:
            port, protocol, v6 = match.groups()
            rules.add((port, protocol, bool(v6)))
        elif re.search(r"\b(DENY|REJECT|LIMIT)\b", line):
            raise Conflict(
                "UFW has restrictive rules requiring explicit ownership review"
            )

    return {
        "active": True,
        "rules": rules,
        "policy": policy.groups(),
        "logging": logging[2] or "off",
        "profiles": profiles[1],
    }


def check_kernel_rule(
    chain: str,
    protocol: str,
    port: str,
    v6: bool = False,
    *,
    native: Native,
) -> bool:
    """Check if a specific port acceptance rule is loaded in the netfilter chain."""
    command = "ip6tables" if v6 else "iptables"
    match = ["-m", "multiport", "--dports", port] if ":" in port else ["--dport", port]
    return (
        native.run(
            command,
            "-w",
            "5",
            "-C",
            chain,
            "-p",
            protocol,
            *match,
            "-j",
            "ACCEPT",
            check=False,
        ).returncode
        == 0
    )


def check_kernel_policy(native: Native) -> bool:
    """Verify that default kernel policies for INPUT, OUTPUT, FORWARD match UFW defaults."""
    for command in ("iptables", "ip6tables"):
        for chain, policy in (
            ("INPUT", "DROP"),
            ("OUTPUT", "ACCEPT"),
            ("FORWARD", "DROP"),
        ):
            result = native.run(command, "-w", "5", "-S", chain, check=False)
            if (
                result.returncode
                or f"-P {chain} {policy}" not in result.stdout.splitlines()
            ):
                return False
    return True


def canonical_rule(
    words: Sequence[str],
) -> tuple[tuple[str, Any], ...] | None:
    """Normalize UFW's show-added syntax; unrelated rule forms remain unowned."""
    w = list(words)
    if w[:1] == ["ufw"]:
        w.pop(0)
    routed = w[:1] == ["route"]
    if routed:
        w.pop(0)
    if w[:1] != ["allow"]:
        return None
    w.pop(0)
    result: dict[str, Any] = {"routed": routed, "from": "0.0.0.0/0", "to": "0.0.0.0/0"}
    try:
        while w:
            if not read_rule_field(w, result):
                return None
    except (IndexError, ValueError):
        return None
    return tuple(sorted(result.items()))


def read_rule_field(words: list[str], result: dict[str, Any]) -> bool:
    """Consume one field of a UFW rule into `result`; False if it is unowned.

    Raise `IndexError` when a field lacks its value and `ValueError` on an
    invalid address.
    """
    key = words.pop(0)
    if key in ("in", "out"):
        if words.pop(0) != "on":
            return False
        result[key] = words.pop(0)
    elif key in ("from", "to"):
        value = words.pop(0)
        network = "0.0.0.0/0" if value == "any" else value
        result[key] = str(ipaddress.ip_network(network, strict=False))
    elif key in ("port", "proto"):
        result[key] = words.pop(0)
    elif key == "comment":
        words.pop(0)
    else:
        return False
    return True


def hotspot_firewall_rules(
    interface: str, uplink: str, address: str
) -> list[tuple[list[str], list[str]]]:
    """Return scoped UFW commands and their corresponding IPv4 kernel rules for an AP."""
    addr = ipaddress.IPv4Interface(address)
    subnet, host = str(addr.network), str(addr.ip)
    rules: list[tuple[list[str], list[str]]] = [
        (
            ["allow", "in", "on", interface, "proto", "udp", "to", "any", "port", "67"],
            [
                "ufw-user-input",
                "-i",
                interface,
                "-p",
                "udp",
                "--dport",
                "67",
                "-j",
                "ACCEPT",
            ],
        )
    ]
    for protocol in ("udp", "tcp"):
        rules.append(
            (
                [
                    "allow",
                    "in",
                    "on",
                    interface,
                    "proto",
                    protocol,
                    "from",
                    subnet,
                    "to",
                    host,
                    "port",
                    "53",
                ],
                [
                    "ufw-user-input",
                    "-i",
                    interface,
                    "-s",
                    subnet,
                    "-d",
                    host,
                    "-p",
                    protocol,
                    "--dport",
                    "53",
                    "-j",
                    "ACCEPT",
                ],
            )
        )
    rules.append(
        (
            [
                "route",
                "allow",
                "in",
                "on",
                interface,
                "out",
                "on",
                uplink,
                "from",
                subnet,
            ],
            [
                "ufw-user-forward",
                "-i",
                interface,
                "-o",
                uplink,
                "-s",
                subnet,
                "-j",
                "ACCEPT",
            ],
        )
    )
    return rules


class Firewall:
    """Owns declared UFW rules; other owners' rules are preserved."""

    def __init__(self, system: System):
        desired = system.desired["firewall"]
        if desired is None:
            raise Conflict("the firewall is not managed")
        self.system = system
        self.files = system.files
        self.desired = desired

    def run(self, *args: Any, **kwargs: Any) -> Any:
        return self.system.run(*args, **kwargs)

    def act(self, *command: str) -> None:
        self.files.mark("firewall")
        self.run("ufw", *command)
        self.system.actions += 1

    def add(self, *command: str) -> None:
        """Record a rule, then add it, so its withdrawal can delete it."""
        text = " ".join(command)
        self.system.record(
            f"ufw:{text}", {"kind": "ufw", "name": text, "command": list(command)}
        )
        self.act(*command)

    def snapshot(self) -> dict[str, Any]:
        return parse_ufw_status(self.run("ufw", "status", "verbose").stdout)

    def preflight(self, installed: bool = False) -> None:
        defaults = assignments(self.files.read(UFW_DEFAULTS), source=UFW_DEFAULTS)
        if defaults:
            if defaults.get("IPV6") != "yes" or defaults.get("MANAGE_BUILTINS") != "no":
                raise Conflict(
                    "UFW requires IPv6 and MANAGE_BUILTINS=no to preserve other owners"
                )
            for key, value in [
                ("DEFAULT_INPUT_POLICY", "DROP"),
                ("DEFAULT_OUTPUT_POLICY", "ACCEPT"),
                ("DEFAULT_FORWARD_POLICY", "DROP"),
            ]:
                if defaults.get(key) != value:
                    raise Conflict(
                        "UFW default policy adoption requires operator review"
                    )
        elif installed:
            raise Conflict("UFW defaults are unavailable")

        for name in (
            "ufw.conf",
            "user.rules",
            "user6.rules",
            "before.rules",
            "before6.rules",
            "after.rules",
            "after6.rules",
        ):
            self.files.read("/etc/ufw/" + name)

        state = self.system.unit("nftables.service")
        if state.get("ActiveState") in ("active", "activating") or state.get(
            "UnitFileState"
        ) in ("enabled", "enabled-runtime"):
            raise Conflict("standalone nftables service conflicts with UFW ownership")

        if installed:
            self.system.ready_unit("ufw.service")
            self.snapshot()

    def kernel_rule(self, rule: Rule, v6: bool = False) -> bool:
        return check_kernel_rule(
            chain="ufw6-user-input" if v6 else "ufw-user-input",
            protocol=rule["protocol"],
            port=format_port_range(rule["fromPort"], rule.get("toPort")),
            v6=v6,
            native=self.system.native,
        )

    def kernel_drift(self, rules: list[Rule]) -> bool:
        return not check_kernel_policy(self.system.native) or any(
            not self.kernel_rule(rule, v6) for rule in rules for v6 in (False, True)
        )

    def existing_rules(self) -> set[tuple[tuple[str, Any], ...] | None]:
        """The canonical form of every rule that UFW added."""
        existing: set[tuple[tuple[str, Any], ...] | None] = set()
        for line in self.run("ufw", "show", "added").stdout.splitlines():
            with contextlib.suppress(ValueError):
                existing.add(canonical_rule(shlex.split(line)))
        return existing

    def plan_hotspot_rules(self) -> list[Change]:
        """The hotspot forwarding rules that UFW does not have yet."""
        hotspot = self.system.desired.get("hotspot")
        if hotspot is None:
            return []
        existing = self.existing_rules()
        rules = hotspot_firewall_rules(
            hotspot["interface"], hotspot["uplink"], hotspot["address"]
        )
        return [
            Change("+", "ufw " + " ".join(command))
            for command, _ in rules
            if canonical_rule(command) not in existing
        ]

    def plan(self) -> list[Change]:
        """The rule, logging, profile, activation and kernel-rule changes."""
        rules = self.desired["rules"]
        logging = self.desired["logging"]
        state = self.snapshot()
        changes: list[Change] = []
        for rule in rules:
            port = format_port_range(rule["fromPort"], rule.get("toPort"))
            wanted = {(port, rule["protocol"], v6) for v6 in (False, True)}
            if not wanted <= state["rules"]:
                changes.append(Change("+", f"ufw allow in {port}/{rule['protocol']}"))
        if state["active"] and state["logging"] != logging:
            changes.append(Change("~", f"ufw logging {state['logging']} -> {logging}"))
        if state["active"] and state["profiles"] != "skip":
            changes.append(Change("~", f"ufw new profiles {state['profiles']} -> skip"))
        if not state["active"]:
            changes.append(Change("~", "enable ufw"))
        elif self.files.pending("firewall") or self.kernel_drift(rules):
            changes.append(Change("~", "reload ufw to restore kernel rules"))
        changes += self.plan_hotspot_rules()
        changes += self.system.plan_unit("ufw.service")
        return changes

    def converge(self) -> None:
        self.converge_service_rules()
        hotspot = self.system.desired.get("hotspot")
        if hotspot is not None:
            self.converge_hotspot_rules(hotspot)
        self.files.clear("firewall")

    def converge_service_rules(self) -> None:
        rules = self.desired["rules"]
        logging = self.desired["logging"]
        profiles = "skip"
        state = self.snapshot()
        if "firewall:state" not in self.system.records:
            # The UFW state before Nacre, which a withdrawal returns to.
            self.system.record(
                "firewall:state",
                {
                    "kind": "firewall",
                    "name": "state",
                    "active": state["active"],
                    "logging": state.get("logging"),
                    "profiles": state.get("profiles"),
                },
            )
        pending = self.files.pending("firewall")
        expected = {
            (
                format_port_range(rule["fromPort"], rule.get("toPort")),
                rule["protocol"],
                v6,
            )
            for rule in rules
            for v6 in (False, True)
        }

        for rule in rules:
            port = format_port_range(rule["fromPort"], rule.get("toPort"))
            if (
                not {(port, rule["protocol"], v6) for v6 in (False, True)}
                <= state["rules"]
            ):
                self.add("allow", "in", f"{port}/{rule['protocol']}")
        if state.get("logging") != logging:
            self.act("logging", logging)
        if state.get("profiles") != profiles:
            self.act("app", "default", profiles)
        if not state["active"]:
            self.act("--force", "enable")
        elif pending or self.kernel_drift(rules):
            self.act("reload")

        self.system.service("ufw.service", "firewall")

        final = self.snapshot()
        # UFW displays disabled routing while forwarding is off. The native
        # policy check still requires FORWARD DROP for both protocol families.
        if (
            not final["active"]
            or final["policy"]
            not in {("deny", "allow", "deny"), ("deny", "allow", "disabled")}
            or final["logging"] != logging
            or final["profiles"] != profiles
            or not expected <= final["rules"]
            or self.kernel_drift(rules)
        ):
            self.files.mark("firewall")
            raise Conflict("UFW policy or kernel rules did not converge")

    def converge_hotspot_rules(self, hotspot: Hotspot) -> None:
        """Add the hotspot forwarding rules that UFW does not have yet."""
        rules = hotspot_firewall_rules(
            hotspot["interface"], hotspot["uplink"], hotspot["address"]
        )
        existing = self.existing_rules()
        for command, _ in rules:
            if canonical_rule(command) not in existing:
                self.add(*command)

        def missing() -> bool:
            return any(
                self.run("iptables", "-w", "5", "-C", *rule, check=False).returncode
                for _, rule in rules
            )

        if missing():
            self.act("reload")
        if missing():
            raise Conflict("hotspot firewall rules did not converge")


def declared_rules(system: System) -> set[str]:
    """The text of each UFW rule that the manifest declares."""
    firewall = system.desired["firewall"]
    if firewall is None:
        return set()
    declared = {
        f"allow in {format_port_range(rule['fromPort'], rule.get('toPort'))}/"
        f"{rule['protocol']}"
        for rule in firewall["rules"]
    }
    if (hotspot := system.desired.get("hotspot")) is not None:
        declared |= {
            " ".join(command)
            for command, _ in hotspot_firewall_rules(
                hotspot["interface"], hotspot["uplink"], hotspot["address"]
            )
        }
    return declared


def rule_ports(command: list[str]) -> set[str]:
    """The local TCP ports that a rule admits, as ss prints them."""
    ports: set[str] = set()
    if command[-1].endswith("/tcp"):
        span = command[-1].removesuffix("/tcp")
        low, _, high = span.partition(":")
        ports |= {str(port) for port in range(int(low), int(high or low) + 1)}
    elif "port" in command and command[command.index("proto") + 1] == "tcp":
        ports.add(command[command.index("port") + 1])
    return ports


def established_ports(system: System) -> set[str]:
    """Listening ports with an established inbound TCP connection.

    Only local ports are read, never peer addresses. A local port that no
    socket listens on belongs to an outbound connection, so it does not count.
    """

    def local_ports(*args: str, column: int) -> set[str]:
        output = system.run("ss", *args).stdout
        return {
            fields[column].rpartition(":")[2]
            for fields in (line.split() for line in output.splitlines())
            if len(fields) > column
        }

    established = local_ports("-Htn", "state", "established", column=2)
    return established & local_ports("-Htln", column=3)


def rule_refusal(system: System, key: str, record: dict[str, Any]) -> str | None:
    """Why a withdrawn rule must stay: a live inbound connection uses its port."""
    if rule_ports(record["command"]) & established_ports(system):
        return (
            f"UFW rule '{record['name']}' admits an established connection; "
            f"run `nacre forget {key}` to keep it unmanaged, or run "
            f"`sudo ufw delete {record['name']}` from a local console"
        )
    return None


def withdraw_rule(system: System, key: str, record: dict[str, Any]) -> None:
    """Delete a rule that Nacre added, unless a live connection uses its port."""
    command: list[str] = record["command"]
    if refusal := rule_refusal(system, key, record):
        raise Conflict(refusal)
    if rule_present(system, command):
        # A route rule deletes as `ufw route delete allow ...`.
        routed = command[:1] == ["route"]
        delete = ["route", "delete", *command[1:]] if routed else ["delete", *command]
        system.run("ufw", *delete)
        system.actions += 1


def rule_present(system: System, command: list[str]) -> bool:
    """Whether UFW still has the rule that `command` added."""
    if "on" in command:
        wanted = canonical_rule(command)
        return any(
            canonical_rule(shlex.split(line)) == wanted
            for line in system.run("ufw", "show", "added").stdout.splitlines()
            if line.startswith("ufw ")
        )
    port, _, protocol = command[-1].partition("/")
    state = parse_ufw_status(system.run("ufw", "status", "verbose").stdout)
    return any((port, protocol, v6) in state["rules"] for v6 in (False, True))


def state_refusal(system: System, key: str, record: dict[str, Any]) -> str | None:
    """Why returning UFW to its state before Nacre would loosen protection."""
    state = parse_ufw_status(system.run("ufw", "status", "verbose").stdout)
    if not state["active"]:
        return None
    stop = f"then run `nacre forget {key}`"
    previous, current = record["logging"], state["logging"]
    if not record["active"]:
        return (
            f"UFW was inactive before Nacre; run `sudo ufw disable` from a local "
            f"console if you want that, {stop}"
        )
    if LOGGING_LEVELS.index(previous) < LOGGING_LEVELS.index(current):
        return (
            f"UFW logging was lower before Nacre; run `sudo ufw logging {previous}` "
            f"if you want that, {stop}"
        )
    if record["profiles"] == "allow" and state["profiles"] != "allow":
        return (
            "UFW allowed new application profiles before Nacre; run "
            f"`sudo ufw app default allow` if you want that, {stop}"
        )
    return None


def withdraw_state(system: System, key: str, record: dict[str, Any]) -> None:
    """Return UFW to its state before Nacre, unless that loosens protection."""
    if refusal := state_refusal(system, key, record):
        raise Conflict(refusal)
    state = parse_ufw_status(system.run("ufw", "status", "verbose").stdout)
    if not state["active"]:
        return
    if record["logging"] != state["logging"]:
        system.run("ufw", "logging", record["logging"])
        system.actions += 1
    if record["profiles"] != state["profiles"]:
        system.run("ufw", "app", "default", record["profiles"])
        system.actions += 1
