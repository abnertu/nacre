"""One group of resources: its phases and their order."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any, cast

from nix_adapter import (
    AdapterContext,
    Change,
    Conflict,
    Files,
    Native,
    NotReady,
)

from engine.assets import AssetChecks
from engine.routes import Routes
from engine.schema import Check, Group, GroupRequest

# A service can load for a while before it answers.
CHECK_TRIES = 10
CHECK_DELAY = 2.0
# A service that accepts a connection and never answers fails the check.
CHECK_TIMEOUT = 10


class GroupAdapter(Routes, AssetChecks[Group]):
    # The path of a group file is reserved, so no declaration can adopt it.
    unmanaged_hint = "move it away, then deploy again"

    def __init__(
        self,
        desired: Mapping[str, Any],
        files: Files | None = None,
        native: Native | None = None,
        context: AdapterContext | None = None,
    ):
        super().__init__(desired, files, native, context)
        name = self.desired["group"]
        self.receipt_name = f"group-{name}"
        self.marker_prefix = f"{name}-"
        self.forget_prefix = f"{name}:"

    @property
    def phases(self) -> dict[str, Callable[[], None]]:
        """The extra phases of arch-switch."""
        return {
            "withdraw": self.withdraw_undeclared,
            "purgecheck": self.purge_check,
            "forget": self.forget,
        }

    def forget(self) -> None:
        """Drop one record and its original; leave the native state as it is."""
        record = cast("GroupRequest", self.desired).get("forget", "")
        key = record.removeprefix(self.forget_prefix)
        if key in self.records:
            self.drop(key)
        elif key in self.state_records:
            self.drop_state(key)
        else:
            raise Conflict(f"Nacre has no record {record}")

        print(f"forgot {record}; the native state stays as it is, unmanaged")

    def recorded_before(self) -> bool:
        """Whether an earlier deployment changed anything for this group."""
        return bool(self.records or self.state_records or self.intent())

    def preflight(self) -> bool:
        """Whether the group can converge, or has nothing to prepare.

        Return False while preparation never completed. Raise `Conflict` at
        wrong assets and at native state that is not Nacre's.
        """
        assets = self.desired["assets"]
        if assets is not None:
            if not self.selected(assets):
                if self.recorded_before():
                    raise Conflict(
                        f"prepared selector {assets['selector']['path']} is missing"
                    )
                return False

            self.check_assets(assets)

        self.check_etc(converging=False)
        self.check_routes()
        return True

    def check_native(self) -> None:
        """Raise `Conflict` if a command or packaged unit is missing."""
        commands = {"systemctl"}
        if self.desired["checks"]:
            commands.add("curl")
        if self.desired["serve"]:
            commands.add("tailscale")

        missing = sorted(c for c in commands if not self.native.available(c))
        if missing:
            raise Conflict("required native commands are missing: " + " ".join(missing))

        for unit in self.desired["units"]:
            if self.packaged(unit["name"]):
                self.ready_unit(unit["name"])

    def purge_check(self) -> None:
        """Check every record for drift before purge changes anything."""
        self.check_etc(converging=False, purge=True)

    def withdraw_undeclared(self) -> None:
        """Withdraw each record that the group no longer declares."""
        self.recover_intent()
        self.check_etc(converging=False)
        self.withdraw_all(purge=False)

    def purge(self) -> None:
        """Withdraw every record. Prepared assets and packages stay."""
        self.recover_intent()
        self.purge_check()
        self.withdraw_all(purge=True)
        print(f"{self.desired['label']} withdrawn; prepared assets were kept.")

    def withdraw_all(self, *, purge: bool) -> None:
        """Withdraw in the opposite order of `converge`: routes, units, files."""
        units = [] if purge else self.desired["units"]
        self.withdraw_routes(purge=purge)

        started = {unit["name"] for unit in units if unit["start"]}
        for key in self.state_withdrawn("unit", started, purge=purge):
            self.restore_unit(key)

        for record in self.withdrawn(purge):
            self.withdraw(record)

        self.reload_systemd()
        self.reload_withdrawn({unit["name"] for unit in units})
        self.forget_withdrawn_units({unit["name"]: unit for unit in units})

    def reload_systemd(self) -> None:
        if self.pending("units"):
            self.systemd.daemon_reload()
            self.clear("units")
            self.actions += 1

    def converge(self) -> None:
        if not self.preflight():
            raise NotReady("preparation never completed")

        self.check_native()
        self.recover_intent()
        self.check_etc(converging=True)
        for entry in self.desired["etc"]:
            self.write_entry(entry)

        self.reload_systemd()
        for unit in self.desired["units"]:
            if unit["start"]:
                self.start_unit(unit)

        self.restart_units()
        for check in self.desired["checks"]:
            self.await_answer(check)

        self.converge_routes()
        print(
            f"{self.desired['label']} converged: {self.updates} files updated, "
            f"{self.actions} runtime actions."
        )

    def await_answer(self, check: Check) -> None:
        """Raise `Conflict` unless the address answers within its tries."""
        for attempt in range(1, CHECK_TRIES + 1):
            try:
                self.run(
                    "curl",
                    "--fail",
                    "--silent",
                    "--show-error",
                    "--max-time",
                    str(CHECK_TIMEOUT),
                    check["url"],
                )
                return
            except Conflict as error:
                if attempt == CHECK_TRIES:
                    raise Conflict(
                        f"{check['name']} does not answer at {check['url']}: {error}"
                    ) from None

                time.sleep(CHECK_DELAY)

    def plan(self) -> list[Change]:
        """What withdraw and converge would change; nothing is changed."""
        if not self.preflight():
            raise NotReady("preparation never completed")

        changes = self.plan_etc()
        if self.pending("units"):
            changes.append(Change("~", "reload systemd units"))
        for unit in self.desired["units"]:
            changes += self.plan_restart(unit)

        return changes + self.plan_withdrawn_units() + self.plan_routes()
