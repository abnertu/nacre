# pyright: standard
"""The parity scenario's checks, the same on a NixOS VM and an Arch container.

`check(stage, sh)` runs each check of `stage` (`first` or `second`) through
`sh(command) -> (status, output)`. As a program it runs the commands through
the runner argv after `--`, such as `podman exec NAME`.
"""

import subprocess
import sys

# The kernel default of the parity sysctl key, which withdrawal restores.
FIN_TIMEOUT_BEFORE = "60"
# The running sshd binary: NixOS keeps it off PATH.
SSHD = '"$(readlink -f /proc/$(systemctl show -P MainPID sshd.service)/exe)"'
# nix-gc.service runs the command: in ExecStart on Arch, in the script that
# ExecStart names on NixOS.
GC_COMMAND = (
    "cmd=$(systemctl show -P ExecStart nix-gc.service); "
    'script=$(printf %s "$cmd" | sed -n "s/.*path=\\([^ ;]*\\).*/\\1/p"); '
    'printf %s "$cmd" | grep -q -- "--delete-older-than 21d" || '
    'grep -qs -- "--delete-older-than 21d" "$script"'
)
SSHD_SETTINGS = [
    "port 2222",
    "permitrootlogin no",
    "passwordauthentication no",
    "kbdinteractiveauthentication no",
    "authorizedkeysfile .ssh/authorized_keys /etc/ssh/authorized_keys.d/%u",
]

CHECKS = {
    "first": [
        ("the /etc file is declared", "grep -qx parity /etc/nacre-parity.conf"),
        (
            "the authored service runs",
            "systemctl is-active --quiet nacre-parity.service",
        ),
        (
            "the sysctl key holds its value",
            'test "$(sysctl -n net.ipv4.tcp_fin_timeout)" = 37',
        ),
        ("the system account exists", "getent passwd nacre-parity >/dev/null"),
        ("the system group exists", "getent group nacre-parity >/dev/null"),
        (
            "the firewall accepts the port",
            "nft list chain inet nacre input | grep -q 'tcp dport 8090 accept'",
        ),
        *(
            (f"sshd reports {setting}", f"{SSHD} -T | grep -qix '{setting}'")
            for setting in SSHD_SETTINGS
        ),
        (
            "the firewall accepts the SSH port",
            "nft list chain inet nacre input | grep -q 'tcp dport 2222 accept'",
        ),
        ("the GC timer is enabled", "systemctl is-enabled --quiet nix-gc.timer"),
        ("the GC timer runs", "systemctl is-active --quiet nix-gc.timer"),
        ("the GC service removes old generations", GC_COMMAND),
    ],
    "second": [
        ("the /etc file goes away", "! test -e /etc/nacre-parity.conf"),
        (
            "the authored service stops",
            "! systemctl is-active --quiet nacre-parity.service",
        ),
        (
            "the unit file goes away",
            "! test -e /etc/systemd/system/nacre-parity.service",
        ),
        (
            "the sysctl key returns to its value before Nacre",
            f'test "$(sysctl -n net.ipv4.tcp_fin_timeout)" = {FIN_TIMEOUT_BEFORE}',
        ),
        ("the system account stays", "getent passwd nacre-parity >/dev/null"),
        (
            "the system account cannot log in",
            "getent shadow nacre-parity | cut -d: -f2 | grep -q '^!'",
        ),
        (
            "the firewall port is closed",
            "! nft list ruleset 2>/dev/null | grep -q 'dport 8090'",
        ),
        (
            "nothing listens on the SSH port",
            "! { ss -Htln 'sport = :2222' || echo failed; } | grep -q .",
        ),
        (
            "the declared SSH key goes away",
            "! grep -rqs snakeoil /etc/ssh/authorized_keys.d",
        ),
        (
            "the GC timer is disabled",
            "! systemctl is-enabled --quiet nix-gc.timer",
        ),
        ("the GC timer stops", "! systemctl is-active --quiet nix-gc.timer"),
    ],
}


def check(stage, sh):
    """Run the checks of `stage`; raise AssertionError naming each failure."""
    failed = [name for name, command in CHECKS[stage] if sh(command)[0] != 0]
    assert not failed, f"parity {stage}: " + "; ".join(failed)


def main():
    stage, separator, *runner = sys.argv[1:]
    assert separator == "--", "usage: assertions.py first|second -- RUNNER..."

    def sh(command):
        result = subprocess.run(
            [*runner, "sh", "-c", command], capture_output=True, text=True
        )
        return result.returncode, result.stdout

    check(stage, sh)
    print(f"parity {stage}: passed")


if __name__ == "__main__":
    main()
