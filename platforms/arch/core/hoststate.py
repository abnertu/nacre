"""Converge and withdraw groups, kernel modules, sysctl values and capabilities."""

from __future__ import annotations

import os
from pathlib import Path

from nix_adapter import Change, Conflict
from receipts import (
    SYSCTL_DIRS,
)
from store import CoreStore


# Runtime state: groups, capabilities, sysctl keys, modules and the
# repository, recorded when Nacre changes them.
class HostState(CoreStore):
    def check_runtime(self, purge: bool = False) -> None:
        """Raise `Conflict` if withdrawn runtime state changed since Nacre set it."""
        d = self.desired
        for key in self.state_withdrawn("sysctl", set(d["sysctl"]), purge):
            record = self.state_records[key]
            query = self.run("sysctl", "-n", record["name"], check=False)
            # A missing key, the value before Nacre or the boot value is no edit.
            expected = {
                record["applied"],
                record["previous"],
                self.boot_value(record["name"]),
            }
            if query.returncode == 0 and query.stdout.strip() not in expected:
                raise Conflict(
                    f"sysctl {record['name']} changed since Nacre set it; restore it, "
                    f"or run `nacre forget {key}` to leave it unmanaged"
                )
        declared = {entry["path"] for entry in d["fileCapabilities"]}
        for key in self.state_withdrawn("capability", declared, purge):
            record = self.state_records[key]
            current = self.run("getcap", record["target"]).stdout.strip()
            if current and current != f"{record['target']} {record['capability']}":
                raise Conflict(
                    f"the capability of {record['target']} changed since Nacre set "
                    f"it; run `nacre forget {key}` to leave it unmanaged"
                )

    def boot_value(self, key: str) -> str | None:
        """The value that the sysctl.d files give `key` at boot, if any.

        A file that the manifest declares counts with its declared text, so a
        plan sees the file that convergence writes.
        """
        declared = {
            entry["path"]: entry["text"]
            for entry in self.desired["etc"]
            if entry["text"] is not None
        }
        chosen: dict[str, str] = {}
        for directory in reversed(SYSCTL_DIRS):  # Higher precedence overrides.
            path = self.files.path(directory)
            if path.is_dir():
                for file in sorted(path.glob("*.conf")):
                    chosen[file.name] = self.files.system_name(file)
        value = None
        for name in sorted(chosen):
            text = declared.get(chosen[name])
            if text is None:
                text = self.files.read(chosen[name])
            for line in text.splitlines():
                setting, separator, assigned = line.partition("=")
                setting = setting.strip().lstrip("-")
                if separator and setting == key:
                    value = assigned.strip()
        return value

    def withdraw_groups(self, purge: bool = False) -> None:
        user = self.desired["user"]
        current = set(self.run("id", "-nG", user).stdout.split())
        for key in self.state_withdrawn("group", set(self.desired["groups"]), purge):
            group = self.state_records[key]["name"]
            # wheel keeps the deployment user an administrator: never remove it.
            if group != "wheel" and group in current:
                self.run("gpasswd", "--delete", user, group)
                self.actions += 1
            self.drop_state(key)

    def withdraw_runtime(self, purge: bool = False) -> None:
        """Withdraw capabilities, sysctl keys and modules that Nacre set."""
        d = self.desired
        declared = {entry["path"] for entry in d["fileCapabilities"]}
        for key in self.state_withdrawn("capability", declared, purge):
            target = self.state_records[key]["target"]
            if self.run("getcap", target).stdout.strip():
                self.run("setcap", "-r", target)
                self.actions += 1
            self.drop_state(key)
        for key in self.state_withdrawn("sysctl", set(d["sysctl"]), purge):
            record = self.state_records[key]
            query = self.run("sysctl", "-n", record["name"], check=False)
            value = self.boot_value(record["name"]) or record["previous"]
            if query.returncode == 0 and value not in (None, query.stdout.strip()):
                self.run("sysctl", "-w", f"{record['name']}={value}")
                self.actions += 1
            self.drop_state(key)
        for key in self.state_withdrawn("module", set(d["kernelModules"]), purge):
            self.withdraw_module(key)

    def withdraw_module(self, key: str) -> None:
        """Unload a module that Nacre loaded, unless something still uses it."""
        module = self.state_records[key]["name"]
        directory = self.root / "sys/module" / module
        refcnt = directory / "refcnt"
        users = refcnt.read_text().strip() if refcnt.is_file() else "0"
        if not directory.is_dir():
            self.drop_state(key)
        elif users == "0":
            self.run("modprobe", "-r", module)
            self.actions += 1
            self.drop_state(key)
        else:
            print(
                f"kernel module {module} is in use; {module} stays loaded until reboot"
            )

    def groups(self) -> bool:
        user = self.desired["user"]
        current = set(self.run("id", "-nG", user).stdout.split())
        changed = False
        for group in self.desired["groups"]:
            if group not in current:
                # Record first: a crash after the change still leaves its record.
                self.record_state(f"group:{group}", {"kind": "group", "name": group})
                self.run("gpasswd", "--add", user, group)
                changed = True
        return changed

    def converge_modules(self) -> None:
        """Load declared modules before the services that use them."""
        for module in self.desired["kernelModules"]:
            if not (self.root / "sys/module" / module).is_dir():
                self.record_state(
                    f"module:{module}", {"kind": "module", "name": module}
                )
                self.run("modprobe", module)
                self.actions += 1

    def converge_sysctl(self) -> None:
        """Record each runtime setting before writing it."""
        for key, value in self.desired["sysctl"].items():
            current = self.run("sysctl", "-n", key).stdout.strip()
            record = self.state_records.get(f"sysctl:{key}")
            if current != value or record is not None:
                previous = record["previous"] if record else current
                self.record_state(
                    f"sysctl:{key}",
                    {
                        "kind": "sysctl",
                        "name": key,
                        "applied": value,
                        "previous": previous,
                    },
                )
            if current != value:
                self.run("sysctl", "-w", f"{key}={value}")
                self.actions += 1

    def converge_capabilities(self) -> None:
        """Set the declared file capabilities, each recorded before its change."""
        d = self.desired
        for entry in d["fileCapabilities"]:
            target = self.resolve(entry["path"])
            expected = f"{target} {entry['capability']}"
            if self.run("getcap", target).stdout.strip() != expected:
                self.record_state(
                    f"capability:{entry['path']}",
                    {
                        "kind": "capability",
                        "name": entry["path"],
                        "target": target,
                        "capability": entry["capability"],
                    },
                )
                self.run("setcap", entry["capability"].replace("=", "+"), target)
                self.actions += 1

    def resolve(self, name: str) -> str:
        real = Path(os.path.realpath(self.root / name.lstrip("/")))
        if not real.is_relative_to(self.root) or not real.is_file():
            raise Conflict(f"executable is missing: {name}")
        return "/" + str(real.relative_to(self.root))

    def plan_kernel(self) -> list[Change]:
        """The kernel modules to load and the sysctl values to set."""
        d = self.desired
        pending = [
            module
            for module in d["kernelModules"]
            if not (self.root / "sys/module" / module).is_dir()
        ]
        changes = [Change("~", f"load kernel module {module}") for module in pending]
        for key, value in d["sysctl"].items():
            module = d["sysctlModules"].get(key)
            if (
                module in pending
                and not (self.root / "proc/sys" / key.replace(".", "/")).exists()
            ):
                changes.append(
                    Change("~", f"sysctl {key}: set to {value} after loading {module}")
                )
                continue
            current = self.run("sysctl", "-n", key).stdout.strip()
            if current != value:
                changes.append(Change("~", f"sysctl {key}: {current} -> {value}"))
        return changes

    def plan_capabilities(self) -> list[Change]:
        """The file capabilities to set."""
        changes: list[Change] = []
        for entry in self.desired["fileCapabilities"]:
            path, capability, package = (
                entry["path"],
                entry["capability"],
                entry["package"],
            )
            if not self.files.path(path).exists(
                follow_symlinks=False
            ) and self.package_missing(package):
                changes.append(
                    Change(
                        "+", f"set {capability} on {path} after installing {package}"
                    )
                )
                continue
            target = self.resolve(path)
            if self.run("getcap", target).stdout.strip() != f"{target} {capability}":
                changes.append(Change("~", f"set {capability} on {target}"))
        return changes
