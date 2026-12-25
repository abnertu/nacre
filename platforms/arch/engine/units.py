"""Converge, restart and withdraw systemd units."""

from __future__ import annotations

import json
import os
from typing import Any, Literal, cast

from nix_adapter import Change, Conflict

from engine.etc import Etc
from engine.receipts import STATE, load_receipt
from engine.schema import EtcEntry, Resources, UnitEntry
from engine.store import reload_action, restart_action, upgrade_action

# Units that carry the deploying session; purge stops them last.
NETWORK_UNITS = frozenset({"NetworkManager.service", "tailscaled.service"})


class Units[R: Resources](Etc[R]):
    def start_unit(self, unit: UnitEntry) -> None:
        """Enable and start a unit; a unit started now needs no trigger restart."""
        name = unit["name"]
        running = self.systemctl_ok("is-active", "--quiet", name)
        key = f"unit:{name}"
        if self.packaged(name) and key not in self.state_records:
            # Record its state before Nacre, which withdrawal restores.
            enabled = self.systemctl_ok("is-enabled", "--quiet", name)
            self.record_state(
                key,
                {"kind": "unit", "name": name, "enabled": enabled, "active": running},
            )
        self.converge_unit(name)
        # A socket restart that stopped after its stops still has units to start.
        if not running and self.saved_triggered(name) is None:
            self.settle(unit)

    def restart_units(self) -> None:
        """Restart or reload running units whose file, triggers or package changed.

        A restart also applies changed reload triggers. Record the applied
        hashes and clear the markers before a restart: systemd finishes a
        restart job even when it ends the session that runs the deployment,
        such as SSH over Tailscale, so a rerun must not restart again. A
        restart that fails stays pending.
        """
        declared = {unit["name"]: unit for unit in self.desired["units"]}
        for name, unit in declared.items():
            restart = (
                self.changed("triggers", name, unit["triggers"])
                or self.pending(restart_action(name))
                or self.upgraded(unit)
            )
            reload = self.changed("reloads", name, unit["reloads"])
            running = self.systemctl_ok("is-active", "--quiet", name)
            saved = self.saved_triggered(name)
            if saved is not None:
                self.start_socket(name, saved)
                self.actions += 1
            elif restart and running:
                self.restart_and_settle(unit)
                self.actions += 1
                continue
            elif (reload or self.pending(reload_action(name))) and running:
                # Before the reload: a run that stops after it leaves a unit whose
                # loaded files are unknown, so the next run reloads it again.
                self.mark(reload_action(name))
                self.systemd.reload(name)
                self.actions += 1
            self.settle(unit)
        self.forget_withdrawn_units(declared)

    def restart_and_settle(self, unit: UnitEntry) -> None:
        """Settle before restarting and restore the reason if the command fails."""
        name = unit["name"]
        triggers = self.receipt["triggers"].get(name)
        reloads = self.receipt["reloads"].get(name)
        markers = {
            action: self.files.read(self.marker(action))
            for action in (
                restart_action(name),
                reload_action(name),
                upgrade_action(name),
            )
            if self.pending(action)
        }
        self.settle(unit)
        try:
            self.restart_unit(name)
        except Conflict:
            for action, contents in markers.items():
                # A socket restart can leave a newer list of units to start.
                if not self.pending(action):
                    self.files.write(self.marker(action), contents)
            self.apply("triggers", name, triggers)
            self.apply("reloads", name, reloads)
            raise
        self.clear(restart_action(name))

    def forget_withdrawn_units(self, declared: dict[str, UnitEntry]) -> None:
        """Withdrawn units keep no hashes and have nothing left to restart or reload."""
        for name in set(self.receipt["triggers"]) | set(self.receipt["reloads"]):
            if name not in declared:
                self.apply("triggers", name, None)
                self.apply("reloads", name, None)
        for action in ("restart-", "reload-", "upgrade-"):
            prefix = f"{self.marker_prefix}{action}"
            for marker in self.files.path(STATE).glob(f"{prefix}*.pending"):
                unit = marker.name.removeprefix(prefix).removesuffix(".pending")
                if unit not in declared:
                    marker.unlink()

    def settle(self, unit: UnitEntry) -> None:
        """Record the hashes of `unit` and clear its pending markers."""
        name = unit["name"]
        self.apply("triggers", name, unit["triggers"])
        self.apply("reloads", name, unit["reloads"])
        self.clear(restart_action(name))
        self.clear(reload_action(name))
        self.clear(upgrade_action(name))

    def changed(
        self, kind: Literal["triggers", "reloads"], name: str, wanted: str | None
    ) -> bool:
        return wanted is not None and self.receipt[kind].get(name) != wanted

    def apply(
        self, kind: Literal["triggers", "reloads"], name: str, wanted: str | None
    ) -> None:
        """Record the applied trigger hash of `name`, or drop it without triggers."""
        applied = self.receipt[kind]
        if applied.get(name) == wanted:
            return
        if wanted is None:
            del applied[name]
        else:
            applied[name] = wanted
        self.save_receipt()

    def stopping_triggers(self, name: str) -> list[str] | None:
        """The units that a restart of `name` must stop, or None for a plain restart.

        systemd refuses to restart an Accept=no socket while its service
        runs. An Accept=yes socket restarts and keeps its connections.
        """
        if not name.endswith(".socket"):
            return None
        props = self.systemd.show(name, properties=["Accept", "Triggers"])
        if props.get("Accept") == "yes":
            return None
        return props.get("Triggers", "").split()

    def restart_unit(self, name: str) -> None:
        triggered = self.stopping_triggers(name)
        if triggered is None:
            self.systemd.restart(name)
            return
        active = [
            unit
            for unit in triggered
            if self.systemctl_ok("is-active", "--quiet", unit)
        ]
        # Record the units to start again before the first stop.
        self.files.write(self.marker(restart_action(name)), json.dumps(active) + "\n")
        self.systemd.stop(name)
        for unit in triggered:
            self.systemd.stop(unit)
        self.start_socket(name, active)

    def saved_triggered(self, name: str) -> list[str] | None:
        """The units that an interrupted socket restart still has to start."""
        text = self.files.read(self.marker(restart_action(name))).strip()
        if not text:
            return None
        try:
            saved = json.loads(text)
        except json.JSONDecodeError:
            saved = None
        if not isinstance(saved, list) or not all(
            isinstance(unit, str) for unit in cast(list[Any], saved)
        ):
            raise Conflict(f"invalid restart marker of {name}")
        return cast(list[str], saved)

    def start_socket(self, name: str, triggered: list[str]) -> None:
        self.systemd.start(name)
        for unit in triggered:
            self.systemd.start(unit)

    def upgraded(self, unit: UnitEntry) -> bool:
        """Whether the package of `unit` changed since its upgrade marker."""
        package = unit["package"]
        action = upgrade_action(unit["name"])
        if package is None or not unit["restartIfChanged"] or not self.pending(action):
            return False
        before = self.files.read(self.marker(action)).strip()
        return before != self.package_version(package, unit["name"])

    def plan_restart(self, unit: UnitEntry) -> list[Change]:
        """The start, enable and restart changes of one unit."""
        name = unit["name"]
        authored = self.unit_file(name)
        if authored is not None and self.state(authored["path"]) is None:
            # systemd cannot know a unit whose file convergence writes first.
            return [Change("+", f"enable and start {name}")] if unit["start"] else []

        if takeover := self.plan_takeover(unit):
            return takeover

        if (
            unit["start"]
            and (package := unit["package"])
            and self.package_missing(package)
        ):
            state = self.unit(name)
            if state.get("LoadState") == "not-found" and not state.get(
                "UnitFileState", ""
            ).startswith("masked"):
                return [
                    Change("+", f"enable and start {name} after installing {package}")
                ]
        changes = self.plan_unit(name) if unit["start"] else []
        if not self.systemctl_ok("is-active", "--quiet", name):
            return changes
        if reason := self.restart_reason(unit, authored):
            changes.append(Change("~", f"{self.restart_label(name)} ({reason})"))
        elif reason := self.reload_reason(unit, authored):
            changes.append(Change("~", f"reload {name} ({reason})"))

        return changes

    def plan_takeover(self, unit: UnitEntry) -> list[Change]:
        """The start of a packaged unit that its earlier owner stops first.

        Core and each group converge apart, and one owner declares a unit at a
        time. So another owner that still has a record of it withdraws the unit
        in the same deployment, before this owner converges.
        """
        name = unit["name"]
        if not unit["start"] or not self.packaged(name):
            return []

        directory = os.path.dirname(self.receipt_path)
        groups = self.files.path(directory).glob("group-*.json")
        others = ["core.json", *sorted(path.name for path in groups)]
        for other in others:
            path = f"{directory}/{other}"
            receipt = load_receipt(self.files, path)
            if receipt is None or path == self.receipt_path:
                continue

            # An authored unit file stops its unit before it goes away.
            authored = any(
                record["unit"] == name and not record["dropin"]
                for record in receipt["records"].values()
            )
            before = {"enabled": False, "active": False}
            before = before if authored else receipt["state"].get(f"unit:{name}")
            if before is None or (before["enabled"] and before["active"]):
                continue

            enabled = before["enabled"] and self.systemctl_ok(
                "is-enabled", "--quiet", name
            )
            active = before["active"] and self.systemctl_ok(
                "is-active", "--quiet", name
            )
            verbs = ["enable"] * (not enabled) + ["start"] * (not active)
            return [
                Change("~", f"{' and '.join(verbs)} {name} after its earlier owner")
            ]

        return []

    def restart_reason(self, unit: UnitEntry, authored: EtcEntry | None) -> str | None:
        """Why convergence restarts a running unit, or None."""
        name = unit["name"]
        if self.pending(restart_action(name)):
            return "pending"

        if self.changed("triggers", name, unit["triggers"]):
            return "triggers changed"

        if authored and authored["restartIfChanged"] and self.rewritten(authored):
            return "unit file changed"

        if self.upgraded(unit):
            return f"after the upgrade of {unit['package']}"

        return None

    def reload_reason(self, unit: UnitEntry, authored: EtcEntry | None) -> str | None:
        """Why convergence reloads a running unit that it does not restart, or None."""
        name = unit["name"]
        if self.pending(reload_action(name)):
            return "pending"

        if self.changed("reloads", name, unit["reloads"]):
            return "reload triggers changed"

        if authored and unit["reloads"] is not None and self.rewritten(authored):
            return "unit file changed"

        return None

    def restart_label(self, name: str) -> str:
        triggered = self.stopping_triggers(name) or []
        if any(self.systemctl_ok("is-active", "--quiet", unit) for unit in triggered):
            return f"restart {name} and its service"
        return f"restart {name}"

    def purge_units(self, network: bool) -> None:
        """Disable the authored units of one group; restore its packaged units."""
        d = self.desired
        for unit in d["units"]:
            name = unit["name"]
            if (
                unit["start"]
                and not self.packaged(name)
                and (name in NETWORK_UNITS) == network
                and self.systemctl_ok("is-enabled", "--quiet", name)
            ):
                self.systemd.disable(name, now=True)
        for key in self.state_withdrawn("unit", set(), purge=True):
            if (self.state_records[key]["name"] in NETWORK_UNITS) == network:
                self.restore_unit(key)

    def unit_file(self, name: str) -> EtcEntry | None:
        """The declared entry of the whole unit file of `name`, or None."""
        return next(
            (
                entry
                for entry in self.desired["etc"]
                if entry["unit"] == name and not entry["dropin"]
            ),
            None,
        )

    def packaged(self, name: str) -> bool:
        """Whether a package supplies the whole unit file of `name`."""
        return self.unit_file(name) is None

    def unit_changes(self, key: str) -> list[str]:
        """The systemctl verbs that return a packaged unit to its state before Nacre."""
        record = self.state_records[key]
        name = record["name"]
        verbs: list[str] = []
        if not record["enabled"] and self.systemctl_ok("is-enabled", "--quiet", name):
            verbs.append("disable")
        if not record["active"] and self.systemctl_ok("is-active", "--quiet", name):
            verbs.append("stop")
        return verbs

    def restore_unit(self, key: str) -> None:
        name = self.state_records[key]["name"]
        for verb in self.unit_changes(key):
            if verb == "disable":
                self.systemd.disable(name)
            else:
                self.systemd.stop(name)
            self.actions += 1
            print(
                f"{verb}d {name}, as before Nacre"
                if verb == "disable"
                else f"stopped {name}, as before Nacre"
            )
        self.drop_state(key)

    def withdraw_units(self) -> None:
        """Return each withdrawn packaged unit to its state before Nacre."""
        declared = {unit["name"] for unit in self.desired["units"] if unit["start"]}
        for key in self.state_withdrawn("unit", declared, purge=False):
            self.restore_unit(key)

    def plan_withdrawn_units(self) -> list[Change]:
        """The changes of `withdraw_units` and `reload_withdrawn`."""
        units = self.desired["units"]
        started = {unit["name"] for unit in units if unit["start"]}
        changes = [
            Change("~", f"{verb} {self.state_records[key]['name']}, as before Nacre")
            for key in self.state_withdrawn("unit", started, purge=False)
            for verb in self.unit_changes(key)
        ]
        return changes + [
            Change("~", f"reload {name}, as before Nacre")
            for name in self.reloads_withdrawn({unit["name"] for unit in units})
        ]

    def reloads_withdrawn(self, declared: set[str]) -> list[str]:
        """The withdrawn packaged units with reload triggers that keep running."""
        return [
            name
            for name in sorted(self.receipt["reloads"].keys() | self.reload_markers())
            if name not in declared
            # An authored unit file stops before it goes away.
            and not any(
                record["unit"] == name and not record["dropin"]
                for record in self.records.values()
            )
            and self.systemctl_ok("is-active", "--quiet", name)
            and (
                f"unit:{name}" not in self.state_records
                or "stop" not in self.unit_changes(f"unit:{name}")
            )
        ]

    def reload_markers(self) -> set[str]:
        """The units with a pending reload."""
        prefix = f"{self.marker_prefix}{reload_action('')}"
        return {
            marker.name.removeprefix(prefix).removesuffix(".pending")
            for marker in self.files.path(STATE).glob(f"{prefix}*.pending")
        }

    def reload_withdrawn(self, declared: set[str]) -> None:
        """Reload each withdrawn unit that keeps running, after its files went.

        It then drops the configuration that Nacre withdrew. A unit without
        reload triggers is never reloaded.
        """
        for name in self.reloads_withdrawn(declared):
            # As in restart_units: a run that stops here can declare it again.
            self.mark(reload_action(name))
            self.systemd.reload(name)
            self.actions += 1
            print(f"reloaded {name}, as before Nacre")
        for name in set(self.receipt["reloads"]) - declared:
            self.apply("reloads", name, None)
