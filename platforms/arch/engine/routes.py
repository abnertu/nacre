"""Converge and withdraw Tailscale Serve routes."""

from __future__ import annotations

import json
from typing import TypedDict, cast

from nix_adapter import Change, Conflict

from engine.schema import Group, Route
from engine.store import Store


class Site(TypedDict):
    Handlers: dict[str, dict[str, str]]


class ServeStatus(TypedDict, total=False):
    """The fields that Nacre reads; Tailscale omits an empty one."""

    TCP: dict[str, object] | None
    Web: dict[str, Site] | None
    Services: dict[str, object] | None
    Foreground: dict[str, object] | None


# A port and what it serves; the target is empty unless it is one local proxy.
type Served = tuple[int, str]


def parse_routes(text: str) -> set[Served]:
    """The routes in the output of `tailscale serve status --json`."""
    try:
        status = cast(ServeStatus, json.loads(text or "{}") or {})
        # Port 0 stands for the routes of a service or a foreground session,
        # which are never Nacre's.
        other = status.get("Services") or status.get("Foreground")
        served: set[Served] = {(0, "")} if other else set()
        for port in status.get("TCP") or {}:
            handlers = [
                handler
                for site, web in (status.get("Web") or {}).items()
                if site.endswith(f":{port}")
                for handler in web["Handlers"].values()
            ]
            targets = [handler.get("Proxy", "") for handler in handlers] or [""]
            served |= {(int(port), target) for target in targets}
    except (ValueError, TypeError, AttributeError, KeyError):
        raise Conflict("cannot read the Tailscale Serve status") from None

    return served


class Routes(Store[Group]):
    def served(self) -> set[Served] | None:
        """The current routes, or None while Tailscale does not answer."""
        if not self.native.available("tailscale"):
            return None

        query = self.run("tailscale", "serve", "status", "--json", check=False)
        return parse_routes(query.stdout) if query.returncode == 0 else None

    def withdrawn_routes(self, *, purge: bool = False) -> list[str]:
        """The keys of the recorded routes that the group no longer declares."""
        declared = [] if purge else self.desired["serve"]
        return [
            key
            for key, record in self.state_records.items()
            if record["kind"] == "serve"
            and {"port": record["port"], "target": record["target"]} not in declared
        ]

    def missing_routes(self, served: set[Served]) -> list[Route]:
        """The declared routes that Tailscale does not serve.

        Raise `Conflict` if one is missing beside a route that is not Nacre's.
        """
        missing = [
            route
            for route in self.desired["serve"]
            if (route["port"], route["target"]) not in served
        ]
        own = {(route["port"], route["target"]) for route in self.desired["serve"]} | {
            (record["port"], record["target"])
            for record in self.state_records.values()
            if record["kind"] == "serve"
        }
        if missing and served - own:
            raise Conflict(
                "existing Tailscale Serve configuration requires explicit adoption"
            )

        return missing

    def check_routes(self) -> None:
        """Raise `Conflict` at a foreign route, when Tailscale already answers."""
        if self.desired["serve"] and (served := self.served()) is not None:
            self.missing_routes(served)

    def converge_routes(self) -> None:
        for route in self.desired["serve"]:
            served = self.served()
            if served is None:
                raise Conflict("cannot read the Tailscale Serve status")

            missing = route in self.missing_routes(served)
            # Record first: a stop after the change still leaves its record.
            self.record_state(
                f"serve:{route['port']}",
                {"kind": "serve", "name": str(route["port"]), **route},
            )
            if missing:
                self.serve(route)

    def serve(self, route: Route) -> None:
        port, target = route["port"], route["target"]
        self.run("tailscale", "serve", "--bg", f"--https={port}", target)
        self.actions += 1
        if (port, target) not in (self.served() or set()):
            raise Conflict(f"Tailscale Serve route on port {port} did not converge")

        print(f"added the Tailscale Serve route on port {port}")

    def withdraw_routes(self, *, purge: bool = False) -> None:
        for key in self.withdrawn_routes(purge=purge):
            record = self.state_records[key]
            served = self.served()
            if served is None:
                raise Conflict(
                    "cannot read the Tailscale Serve status to remove the route; "
                    "start tailscaled and rerun, or run "
                    f"`nacre forget {self.forget_prefix}{key}`"
                )

            if (record["port"], record["target"]) in served:
                self.run("tailscale", "serve", f"--https={record['port']}", "off")
                self.actions += 1
                print(f"removed the Tailscale Serve route on port {record['port']}")

            self.drop_state(key)

    def plan_routes(self) -> list[Change]:
        changes = [
            Change(
                "~",
                "withdraw the Tailscale Serve route on port "
                f"{self.state_records[key]['port']}",
            )
            for key in self.withdrawn_routes()
        ]
        served = self.served() if self.desired["serve"] else set[Served]()
        missing = (
            self.desired["serve"] if served is None else self.missing_routes(served)
        )
        return changes + [
            Change("+", f"Tailscale Serve route on port {route['port']}")
            for route in missing
        ]
