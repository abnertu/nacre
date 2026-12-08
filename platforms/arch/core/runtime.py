"""The core Arch adapter: its phases and their order.

Each resource kind lives in its own mixin module: store, etc, boot,
repositories, units, accounts, packages, hoststate and extensions.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable

from accounts import SYSUSERS, Accounts
from boot import Boot
from etc import PACMAN_CONF
from extensions import Extensions
from hoststate import HostState
from nix_adapter import Change, Conflict
from packages import Packages
from receipts import (
    KINDS,
    STATE,
    load_receipt,
)
from repositories import Repositories
from units import Units

# The profile whose generations are the deployments (platforms/arch/deployment/package.nix).
SYSTEM_PROFILE = "nix-config-system"


class Core(Boot, Repositories, Units, Accounts, Packages, HostState, Extensions):
    @property
    def phases(self) -> dict[str, Callable[[], None]]:
        """The extra phases arch-switch runs around package installation."""
        return {
            "repositories": self.repositories,
            "finish": self.finish,
            "forget": self.forget,
            "purgecheck": self.purge_check,
            "extensions": self.purge_extensions,
            "packages": self.record_packages,
            "withdrawpackages": self.withdraw_packages,
            "patchedrecord": self.record_patched,
            "patchedwithdraw": self.withdraw_patched,
            "patcheddrop": self.drop_unpatched,
            "aurqueue": self.queue_aur,
            "aurrecord": self.record_aur,
        }

    def purge_check(self) -> None:
        """Check every record for drift before purge changes anything."""
        self.check_host()
        self.check_etc(converging=False, purge=True)
        self.check_runtime(purge=True)
        self.check_grub(purge=True)

    def purge_extensions(self) -> None:
        """Run the recorded purge phase of each removed extension."""
        self.withdraw_extensions(purge=True)

    def forget(self) -> None:
        """Drop one record and its original; leave the native state as it is."""
        record = self.desired.get("forget", "")
        kind, _, name = record.partition(":")
        if kind not in KINDS or not name:
            raise Conflict(f"unknown record {record}; see `nacre forget` in the guide")
        if kind == "extension" and record in self.receipt["state"]:
            self.drop_extension(record)
        elif kind != "file" and record in self.receipt["state"]:
            self.drop_state(record)
        elif kind == "file" and record in self.records:
            self.drop(record)
        else:
            raise Conflict(f"Nacre has no record {record}")
        print(f"forgot {record}; the native state stays as it is, unmanaged")

    def required_commands(self) -> set[str]:
        d = self.desired
        commands = {"systemctl", "sysctl", "gpasswd", "id", "modprobe", "pacman"}
        if d["initramfsImages"]:
            commands.add("mkinitcpio")
        if d["fileCapabilities"]:
            commands |= {"getcap", "setcap"}
        if d["repository"]:
            commands.add("pacman-conf")
        if d["systemUsers"] or d["systemGroups"]:
            commands.add("systemd-sysusers")
        accounts = [r for r in self.state_records.values() if r["kind"] == "account"]
        if d["systemUsers"] or accounts:
            commands.add("usermod")
        return commands

    def preflight(self) -> bool:
        d = self.desired
        missing = sorted(
            c for c in self.required_commands() if not self.native.available(c)
        )
        if missing:
            raise Conflict(
                "required native core commands are missing: " + " ".join(missing)
            )
        self.check_etc(converging=False)
        self.check_runtime()
        self.check_grub()
        self.check_accounts()
        for block in d["blocks"]:
            self.without_block(block)
        repository = d["repository"]
        if repository:
            self.files.read(repository["path"])
            included = (
                repository["include"] in self.files.read(PACMAN_CONF).splitlines()
            )
            if not included and self.repository_server() is not None:
                raise Conflict(
                    f"an unmanaged [{repository['name']}] repository already exists in pacman.conf"
                )
        return True

    def converge(self) -> None:
        d = self.desired
        self.recover_intent()
        self.check_etc(converging=True)
        self.check_grub()
        if load_receipt(self.files) is None:
            # Before any other change: an interrupted first run is then a
            # lost-receipt host, never a fresh one.
            self.save_receipt()
        self.withdraw_extensions()
        for record in self.withdrawn():
            self.withdraw(record)
        # Before the etc entries, which may name a system group.
        self.converge_accounts()
        for entry in d["etc"]:
            self.write_entry(entry)
        for block in d["blocks"]:
            self.put(block["path"], self.with_block(block), block["action"])
        self.initramfs()
        self.regenerate_grub()
        groups_changed = self.groups()
        self.withdraw_groups()
        self.record_extensions()
        if self.pending("units"):
            self.systemd.daemon_reload()
            self.clear("units")
            self.actions += 1
        self.converge_modules()
        self.withdraw_units()
        self.reload_withdrawn({unit["name"] for unit in d["units"]})
        for unit in d["units"]:
            if unit["start"]:
                self.start_unit(unit)
        print(
            f"Core converged: {self.updates} files updated, {self.actions} runtime actions."
        )
        if groups_changed:
            print("Group membership changed; log out and back in.")

    def finish(self) -> None:
        d = self.desired
        for restart in d["restarts"]:
            if not self.pending(restart["action"]):
                continue
            self.systemd.restart(restart["unit"])
            self.clear(restart["action"])
            self.actions += 1
        # Compare runtime values too: unchanged files must not conceal drift.
        self.converge_sysctl()
        self.converge_capabilities()
        self.withdraw_runtime()
        # Last: a restart of a network service can end the session.
        self.restart_units()
        print(
            f"Core runtime converged: 0 files updated, {self.actions} runtime actions."
        )

    def plan(self) -> list[Change]:
        """What converge and finish would change; nothing is changed."""
        self.preflight()
        return (
            self.plan_files()
            + self.plan_accounts()
            + self.plan_runtime()
            + self.plan_packages()
        )

    def plan_runtime(self) -> list[Change]:
        """The initramfs, group, unit, kernel and capability changes."""
        d = self.desired
        changes: list[Change] = []
        images = d["initramfsImages"]
        if images and (
            self.pending("initramfs") or not all(map(self.nonempty, images))
        ):
            changes.append(Change("~", "rebuild initramfs images"))
        if self.pending("grub"):
            changes.append(Change("~", "regenerate the GRUB menu (pending)"))
        current = set(self.run("id", "-nG", d["user"]).stdout.split())
        changes += [
            Change("~", f"add {d['user']} to group {g}")
            for g in d["groups"]
            if g not in current
        ]
        if self.pending("units"):
            changes.append(Change("~", "reload systemd units"))
        for unit in d["units"]:
            changes += self.plan_restart(unit)
        changes += [
            Change("~", f"restart {restart['unit']} (pending)")
            for restart in d["restarts"]
            if self.pending(restart["action"])
        ]
        return (
            changes
            + self.plan_kernel()
            + self.plan_capabilities()
            + self.plan_runtime_withdrawals()
        )

    def plan_runtime_withdrawals(self) -> list[Change]:
        """The runtime state that withdrawal returns to its state before Nacre."""
        d = self.desired
        changes: list[Change] = []
        for key in self.state_withdrawn("group", set(d["groups"]), purge=False):
            group = self.state_records[key]["name"]
            if group != "wheel":
                changes.append(Change("~", f"remove {d['user']} from group {group}"))
        declared = {entry["path"] for entry in d["fileCapabilities"]}
        for key in self.state_withdrawn("capability", declared, purge=False):
            record = self.state_records[key]
            note = f"clear {record['capability']} on {record['target']}"
            changes.append(Change("~", note))
        for key in self.state_withdrawn("sysctl", set(d["sysctl"]), purge=False):
            record = self.state_records[key]
            value = self.boot_value(record["name"]) or record["previous"]
            if value is not None and value != record["applied"]:
                note = f"sysctl {record['name']}: {record['applied']} -> {value}"
                changes.append(Change("~", note))
        for key in self.state_withdrawn("module", set(d["kernelModules"]), purge=False):
            changes.append(
                Change("~", f"unload kernel module {self.state_records[key]['name']}")
            )
        started = {unit["name"] for unit in d["units"] if unit["start"]}
        for key in self.state_withdrawn("unit", started, purge=False):
            name = self.state_records[key]["name"]
            changes += [
                Change("~", f"{verb} {name}, as before Nacre")
                for verb in self.unit_changes(key)
            ]
        changes += [
            Change("~", f"reload {name}, as before Nacre")
            for name in self.reloads_withdrawn({unit["name"] for unit in d["units"]})
        ]
        declared_extensions = {extension["name"] for extension in d["extensions"]}
        for key in self.state_withdrawn("extension", declared_extensions, purge=False):
            record = self.state_records[key]
            action = "run the purge phase of" if record["purge"] else "forget"
            changes.append(Change("~", f"{action} removed extension {record['name']}"))
        if d["repository"] is None:
            changes += [
                Change("~", f"remove repository {self.state_records[key]['name']}")
                for key in self.state_withdrawn("repository", set(), purge=True)
            ]
        return changes

    def purge(self) -> None:
        """Uninstall: withdraw every record, then Nacre's own prerequisite state.

        Every record is checked for drift before any change. Units other than
        network units stop first. Recorded files, runtime state
        and the repository are withdrawn, then the nix.conf and initramfs
        blocks, with a rebuild of the images. systemd reloads after unit files
        went away. Network units stop last, so a purge over SSH completes its
        boot work first. Packages that Nacre installed go last. System accounts
        are disabled. Accounts and mutable data stay.
        """
        self.recover_intent()
        self.check_etc(converging=False, purge=True)
        self.check_runtime(purge=True)
        self.check_grub(purge=True)
        self.withdraw_extensions(purge=True)
        self.purge_units(network=False)
        # Before the mirrorlist returns: the databases of the locked date name
        # the repository files that the restore downloads.
        self.withdraw_patched(purge=True)
        self.withdraw_repository()
        for record in self.withdrawn(purge=True):
            self.withdraw(record)
        self.withdraw_groups(purge=True)
        self.withdraw_runtime(purge=True)
        # Uninstall removes the initramfs block too, then rebuilds the images.
        for block in self.desired["blocks"]:
            self.purge_block(block)
        self.regenerate_grub()
        if self.pending("units"):
            self.systemd.daemon_reload()
        self.reload_withdrawn(set())
        self.purge_units(network=True)
        # Last: removing a package can remove the network that a session uses.
        self.withdraw_packages(purge=True)
        self.withdraw_accounts(set(), set(), purge=True)
        if self.remove(SYSUSERS):
            print(f"removed {SYSUSERS}; system accounts are disabled and stay")
        # The system generations are Nacre's too; their GC roots go with them.
        profiles = self.root / "nix/var/nix/profiles"
        for link in profiles.glob(f"{SYSTEM_PROFILE}*"):
            if link.is_symlink():
                link.unlink()
        state = self.files.path(STATE)
        if state.exists():
            shutil.rmtree(state)
        print(
            "Nacre is uninstalled; packages from before Nacre, accounts and user data stay."
        )
