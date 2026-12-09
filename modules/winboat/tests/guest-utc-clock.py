# pyright: standard
"""Run the answer writer on each pinned Dockur asset and check the UTC clock command."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

UNATTEND = "urn:schemas-microsoft-com:unattend"
U = f"{{{UNATTEND}}}"
COMMAND = (
    'reg.exe add "HKLM\\SYSTEM\\CurrentControlSet\\Control\\TimeZoneInformation"'
    " /v RealTimeIsUniversal /t REG_DWORD /d 1 /f"
)
WCM = "http://schemas.microsoft.com/WMIConfig/2002/State"
DEPLOYMENT = f"{U}settings[@pass='specialize']/{U}component[@name='Microsoft-Windows-Deployment']"

CLOCK_WRITER = "updateClockXML"

# Dockur sources these helpers from src/utils.sh of the qemux/qemu base image
# that its Dockerfile pins (qemux/qemu:7.48). answer.sh does not define them.
PRELUDE = r"""
info () { :; }
error () { printf 'ERROR: %s\n' "${1:-}" >&2; }
warn () { printf 'Warning: %s\n' "${1:-}" >&2; }
enabled() { case "${1,,}" in y|yes|true|1|on|enable|enabled) return 0 ;; *) return 1 ;; esac; }
disabled() { case "${1,,}" in n|no|none|false|0|off|disable|disabled) return 0 ;; *) return 1 ;; esac; }
source "$1"
getLanguage() { printf en-US; }
"$3" "$2" English
"""

SYNTHETIC = {
    "APP": "Windows",
    "ENGINE": "QEMU",
    "USERNAME": "tester",
    "PASSWORD": "synthetic-password",
    "WIDTH": "1280",
    "HEIGHT": "720",
    "DOMAIN": "",
    "WORKGROUP": "",
    "DOMAIN_OU": "",
}


def write(script, asset, detected, entry="updateXML"):
    """Run one answer writer on the asset and return its exit status."""
    result = subprocess.run(
        ["bash", "-c", PRELUDE, "winboat-answer-test", script, str(asset), entry],
        env={**os.environ, **SYNTHETIC, "DETECTED": detected},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode:
        # The input is synthetic, so the diagnostics hold no secret.
        sys.stderr.write(result.stderr)
    return result.returncode


def commands(path):
    """Return (order, path) of each specialize deployment command."""
    root = ET.parse(path).getroot()
    return [
        (int(command.findtext(f"{U}Order", "")), command.findtext(f"{U}Path"))
        for command in root.findall(
            f"./{DEPLOYMENT}/{U}RunSynchronous/{U}RunSynchronousCommand"
        )
    ]


def clock_actions(path):
    """Return the wcm:action of each clock command; Windows Setup needs "add"."""
    root = ET.parse(path).getroot()
    return [
        command.get(f"{{{WCM}}}action")
        for command in root.findall(
            f"./{DEPLOYMENT}/{U}RunSynchronous/{U}RunSynchronousCommand"
        )
        if command.findtext(f"{U}Path") == COMMAND
    ]


def has_deployment(path):
    return ET.parse(path).getroot().find(f"./{DEPLOYMENT}") is not None


def check_clock(name, before, after):
    """The clock command is the only addition, once, with the largest unique order."""
    clock = [item for item in after if item[1] == COMMAND]
    assert len(clock) == 1, (name, clock)
    others = [item for item in after if item[1] != COMMAND]
    assert others == before, name
    order = clock[0][0]
    assert all(order > item[0] for item in others), (name, order)


def edited(source, target, edit):
    tree = ET.parse(source)
    edit(tree.getroot().find(f"./{DEPLOYMENT}"))
    ET.register_namespace("", UNATTEND)
    ET.register_namespace("wcm", WCM)
    tree.write(target, xml_declaration=True, encoding="UTF-8")


def check_edited(work, script, unpatched, source, label, edit):
    """The clock command of an edited asset gets the largest unique order."""
    target = Path(work) / f"{label}.xml"
    reference = Path(work) / f"{label}.reference.xml"
    edited(source, target, edit)
    reference.write_bytes(target.read_bytes())
    assert write(unpatched, reference, source.stem) == 0, label
    assert write(script, target, source.stem) == 0, label
    check_clock(label, commands(reference), commands(target))


def main():
    script, unpatched, assets = sys.argv[1:]
    sources = sorted(Path(assets).glob("*.xml"))
    assert sources, assets
    with_deployment = 0
    with tempfile.TemporaryDirectory() as work:
        for source in sources:
            name = source.stem
            reference = Path(work) / f"{name}.reference.xml"
            once = Path(work) / f"{name}.once.xml"
            twice = Path(work) / f"{name}.twice.xml"
            for path in (reference, once):
                path.write_bytes(source.read_bytes())
            assert write(unpatched, reference, name) == 0, name
            assert write(script, once, name) == 0, name
            if has_deployment(source):
                with_deployment += 1
                check_clock(name, commands(reference), commands(once))
                assert clock_actions(once) == ["add"], name
            else:
                assert "RealTimeIsUniversal" not in once.read_text(), name
                assert once.read_bytes() == reference.read_bytes(), name
            # updateXML refuses a second run at its first-logon command check,
            # so the second run enters through the clock writer alone.
            twice.write_bytes(once.read_bytes())
            assert write(script, twice, name, CLOCK_WRITER) == 0, name
            assert twice.read_bytes() == once.read_bytes(), name
        assert with_deployment > 0, assets

        largest = max(
            (source for source in sources if has_deployment(source)),
            key=lambda source: len(commands(source)),
        )
        name = largest.stem

        # A gap in the orders must not give the clock command a used order.
        def remove_middle(component):
            run = component.find(f"{U}RunSynchronous")
            items = run.findall(f"{U}RunSynchronousCommand")
            run.remove(items[len(items) // 2])

        check_edited(work, script, unpatched, largest, "gap", remove_middle)

        # Windows Setup reads an order with leading zeros as a decimal number.
        def pad_orders(component):
            items = component.findall(f"{U}RunSynchronous/{U}RunSynchronousCommand")
            for index, item in enumerate(items):
                item.find(f"{U}Order").text = f"{index + 8:02d}"

        check_edited(work, script, unpatched, largest, "padded", pad_orders)

        # A component without a command list gets a list with the clock command.
        bare = Path(work) / "bare.xml"
        edited(
            largest,
            bare,
            lambda component: component.remove(component.find(f"{U}RunSynchronous")),
        )
        assert write(script, bare, name) == 0
        assert commands(bare) == [(1, COMMAND)], commands(bare)
        assert clock_actions(bare) == ["add"]


if __name__ == "__main__":
    main()
