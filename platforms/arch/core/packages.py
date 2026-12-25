"""Record, mark and withdraw the packages that Nacre installs."""

from __future__ import annotations

from engine.receipts import STATE
from engine.store import upgrade_action
from nix_adapter import Change, Conflict
from store import NOLOGIN, CoreStore

# The pending action of an AUR build; arch-switch reads its marker
# (switch.py AUR_MARKER).
AUR_ACTION = "aurbuild-"


def aur_action(name: str) -> str:
    """The pending action that queues the AUR build of `name`."""
    return f"{AUR_ACTION}{name}"


# Packages: `nacre upgrade system` records each declared package before
# its transaction, and withdraws the packages that Nacre installed after it.
class Packages(CoreStore):
    def package_dependency(self, name: str) -> bool:
        """Whether `name` is installed as a dependency of another package."""
        return self.run("pacman", "-Qqd", name, check=False).returncode == 0

    def withdrawn_dependencies(self, purge: bool) -> list[str]:
        """The dependency records whose package is no longer declared."""
        return self.state_withdrawn("dependency", set(self.desired["packages"]), purge)

    def installed_of(self, keys: list[str]) -> set[str]:
        """The names of the records `keys` whose package is installed."""
        return {
            self.state_records[key]["name"]
            for key in keys
            if self.package_installed(self.state_records[key]["name"])
        }

    def requirers(self, name: str) -> set[str]:
        """The installed packages that depend on `name`."""
        info = self.run("pacman", "-Qi", name).stdout
        for line in info.splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "Required By":
                return set() if value.strip() == "None" else set(value.split())
        return set()

    def removal(self, names: set[str]) -> tuple[set[str], set[str]]:
        """Split `names` into packages to remove and packages that stay as dependencies.

        A package stays when a package outside the removal still requires it.
        """
        required = {name: self.requirers(name) for name in names}
        remove = set(names)
        while kept := {n for n in remove if required[n] - remove}:
            remove -= kept
        return remove, names - remove

    def record_packages(self) -> None:
        """Record each declared package before the transaction installs it.

        Also record the version of each package that supplies a unit, so
        finish can restart the unit after an upgrade. A retry keeps the
        version before the first transaction.
        """
        for name in self.desired["packages"]:
            key = f"package:{name}"
            if key not in self.state_records:
                created = not self.package_installed(name)
                self.record_state(
                    key, {"kind": "package", "name": name, "created": created}
                )
            # A declared package that pacman holds as a dependency would go
            # with its last requirer in a -Rs; mark it explicit while declared.
            key = f"dependency:{name}"
            if key not in self.state_records and self.package_dependency(name):
                self.record_state(key, {"kind": "dependency", "name": name})
                self.run("pacman", "-D", "--asexplicit", name)
        for unit in self.desired["units"]:
            action = upgrade_action(unit["name"])
            if (
                unit["package"] is not None
                and unit["restartIfChanged"]
                and not self.pending(action)
            ):
                version = self.package_version(unit["package"], unit["name"])
                self.files.write(self.marker(action), version + "\n")

    def login_shell_packages(self) -> set[str]:
        """The packages that own a login shell of an account: purge keeps them."""
        shells = {
            fields[6]
            for fields in self.database("passwd").values()
            if len(fields) > 6 and fields[6] and fields[6] != NOLOGIN
        }
        owners: set[str] = set()
        for shell in shells:
            owner = self.run("pacman", "-Qqo", shell, check=False)
            if owner.returncode == 0:
                owners.add(owner.stdout.strip())
        return owners

    def withdrawn_packages(
        self, purge: bool, report: bool = True
    ) -> tuple[list[str], set[str]]:
        """The withdrawn package records, and the installed packages that Nacre created."""
        declared = set(self.desired["packages"])
        keys = self.state_withdrawn("package", declared, purge)
        shells: set[str] = self.login_shell_packages() if purge else set()
        created: set[str] = set()
        for key in keys:
            record = self.state_records[key]
            name = record["name"]
            if name in shells:
                if report:
                    print(f"kept package {name}: it owns the login shell of an account")
            elif record["created"] and self.package_installed(name):
                created.add(name)
        return keys, created

    def withdraw_packages(self, purge: bool = False) -> None:
        """Remove withdrawn packages that Nacre installed, in one transaction.

        A package that another package needs stays as a dependency. Purge
        withdraws every package, but keeps the owner of a login shell.
        """
        keys, created = self.withdrawn_packages(purge)
        remove, keep = self.removal(created)
        if keep:
            self.run("pacman", "-D", "--asdeps", *sorted(keep))
            print("kept as dependencies: " + " ".join(sorted(keep)))
        if remove:
            self.run("pacman", "-Rs", "--noconfirm", *sorted(remove))
            print("removed packages: " + " ".join(sorted(remove)))
        self.actions += bool(keep) + bool(remove)
        for key in keys:
            self.drop_state(key)
        # A package that was a dependency before Nacre becomes one again.
        dependencies = self.withdrawn_dependencies(purge)
        restore = sorted(
            {self.state_records[key]["name"] for key in dependencies}
            & self.installed_of(dependencies)
        )
        if restore:
            self.run("pacman", "-D", "--asdeps", *restore)
            print("marked as dependencies: " + " ".join(restore))
            self.actions += 1
        for key in dependencies:
            self.drop_state(key)
        self.withdraw_aur(purge)

    # AUR builds: arch-switch builds each queued package from its locked
    # commit, then the record phase notes the commit and version it installed.
    def aur_queue(self) -> list[str]:
        """The declared AUR packages whose locked build is not installed."""
        queue: list[str] = []
        for name, entry in sorted(self.desired["aurLock"].items()):
            query = self.run("pacman", "-Q", name, check=False)
            installed = query.stdout.split()[1] if query.returncode == 0 else None
            # A held package keeps its installed build.
            if entry["hold"] and installed is not None:
                continue
            record = self.state_records.get(f"aurbuild:{name}")
            if (
                record is None
                or record["commit"] != entry["commit"]
                or installed != entry["version"]
            ):
                queue.append(name)
        return queue

    def queue_aur(self) -> None:
        """Mark each AUR package that needs a build, before any native change."""
        queue = set(self.aur_queue())
        for name in self.desired["aurLock"]:
            if name in queue:
                self.mark(aur_action(name))
            elif self.pending(aur_action(name)):
                self.clear(aur_action(name))

    def record_aur(self) -> None:
        """Record the build of each queued package after its installation."""
        for name, entry in sorted(self.desired["aurLock"].items()):
            if not self.pending(aur_action(name)):
                continue
            installed = self.run("pacman", "-Q", name).stdout.split()[1]
            if installed != entry["version"]:
                raise Conflict(
                    f"AUR package {name} is {installed}, not the locked {entry['version']}"
                )
            self.record_state(
                f"aurbuild:{name}",
                {
                    "kind": "aurbuild",
                    "name": name,
                    "commit": entry["commit"],
                    "version": entry["version"],
                },
            )
            self.clear(aur_action(name))

    def withdraw_aur(self, purge: bool) -> None:
        """Drop the build record and marker of each withdrawn AUR package."""
        for key in self.state_withdrawn(
            "aurbuild", set(self.desired["aurLock"]), purge
        ):
            self.clear(aur_action(self.state_records[key]["name"]))
            self.drop_state(key)
        # A first build that failed left a marker and no record.
        for marker in self.files.path(STATE).glob(f"{AUR_ACTION}*.pending"):
            name = marker.name.removeprefix(AUR_ACTION).removesuffix(".pending")
            if purge or name not in self.desired["aurLock"]:
                self.clear(aur_action(name))

    def plan_aur(self) -> list[Change]:
        lock = self.desired["aurLock"]
        return [
            Change(
                "~",
                f"build AUR package {name} {lock[name]['version']} "
                f"({lock[name]['commit'][:12]}) (by nacre upgrade system)",
            )
            for name in self.aur_queue()
        ]

    # Patched packages: arch-switch builds them from a rendered PKGBUILD and
    # installs them over the repository package, which withdrawal restores.
    def record_patched(self) -> None:
        """Record each declared patched package and its state before Nacre."""
        for name in self.desired["patched"]:
            key = f"patchedpackage:{name}"
            if key not in self.state_records:
                query = self.run("pacman", "-Q", name, check=False)
                before = query.stdout.strip() if query.returncode == 0 else None
                self.record_state(
                    key, {"kind": "patchedpackage", "name": name, "before": before}
                )

    def drop_unpatched(self) -> None:
        """Drop the record of each patched package whose build went back to the repository."""
        for key, record in list(self.state_records.items()):
            if record["kind"] != "patchedpackage":
                continue
            marker = self.root / "usr/share" / record["name"] / "nacre-source"
            if not marker.exists():
                self.drop_state(key)

    def patched_restores(self, purge: bool) -> tuple[list[str], list[str]]:
        """The withdrawn patched records, and the packages that go back to the repository.

        A package that stays declared, or existed before Nacre, returns to the
        repository build; package withdrawal removes one that Nacre created.
        """
        keys = self.state_withdrawn(
            "patchedpackage", set(self.desired["patched"]), purge
        )
        declared: set[str] = set() if purge else set(self.desired["packages"])
        _, removable = self.withdrawn_packages(purge, report=False)
        # A created package that another package needs stays as a dependency.
        _, kept = self.removal(removable)
        restore: list[str] = []
        for key in keys:
            name = self.state_records[key]["name"]
            package = self.state_records.get(f"package:{name}")
            created = bool(package and package["created"])
            stays = name in declared or not created or name in kept
            if self.package_installed(name) and stays:
                restore.append(name)
        return keys, restore

    def withdraw_patched(self, purge: bool = False) -> None:
        """Reinstall the repository build of each withdrawn patched package."""
        keys, restore = self.patched_restores(purge)
        if restore:
            self.run("pacman", "-S", "--noconfirm", *restore)
            print("restored repository packages: " + " ".join(restore))
            self.actions += 1
        for key in keys:
            self.drop_state(key)

    def plan_packages(self) -> list[Change]:
        _, restore = self.patched_restores(purge=False)
        _, created = self.withdrawn_packages(purge=False)
        remove, keep = self.removal(created)
        return (
            self.plan_aur()
            + [
                Change(
                    "~", f"restore repository package {name} (by nacre upgrade system)"
                )
                for name in restore
            ]
            + [
                Change("~", f"remove package {name} (by nacre upgrade system)")
                for name in sorted(remove)
            ]
            + [
                Change(
                    "~",
                    f"keep package {name} as a dependency (by nacre upgrade system)",
                )
                for name in sorted(keep)
            ]
            + [
                Change(
                    "~",
                    f"mark package {name} as a dependency (by nacre upgrade system)",
                )
                for name in sorted(
                    self.installed_of(self.withdrawn_dependencies(purge=False))
                )
            ]
        )
