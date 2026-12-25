"""Converge and withdraw system accounts and groups."""

from __future__ import annotations

from nix_adapter import Change, Conflict
from store import NOLOGIN, CoreStore

# Nacre's systemd-sysusers file: its nix-config name makes it Nacre's.
SYSUSERS = "/etc/sysusers.d/60-nix-config.conf"


# The shadow expiry day of a system account that withdrawal disabled.
DISABLED = "1"

# nobody and nogroup: system IDs above SYS_UID_MAX on every distribution.
NOBODY = 65534


# System accounts and groups: systemd-sysusers creates them from Nacre's
# own file; withdrawal keeps them.
class Accounts(CoreStore):
    def system_limits(self) -> tuple[int, int]:
        """SYS_UID_MAX and SYS_GID_MAX from /etc/login.defs, 999 by default."""
        limits = {"SYS_UID_MAX": 999, "SYS_GID_MAX": 999}
        for line in self.files.read("/etc/login.defs").splitlines():
            fields = line.split()
            if len(fields) == 2 and fields[0] in limits and fields[1].isdigit():
                limits[fields[0]] = int(fields[1])
        return limits["SYS_UID_MAX"], limits["SYS_GID_MAX"]

    def check_accounts(self) -> None:
        """Raise `Conflict` for a declared name that Nacre may not adopt.

        A name without a record must have a system ID if it exists. Every
        existing declared account must have its declared primary group.
        """
        d = self.desired
        users, groups = self.database("passwd"), self.database("group")
        uid_max, gid_max = self.system_limits()
        for name in d["systemGroups"]:
            found = groups.get(name)
            if found and f"system-group:{name}" not in self.state_records:
                gid = int(found[2])
                if gid > gid_max and gid != NOBODY:
                    raise Conflict(
                        f"system group {name} exists with GID {gid}, which is not a "
                        f"system ID (SYS_GID_MAX {gid_max}); rename the declaration"
                    )
        for user in d["systemUsers"]:
            name = user["name"]
            found = users.get(name)
            if not found:
                continue
            uid = int(found[2])
            if (
                f"account:{name}" not in self.state_records
                and uid > uid_max
                and uid != NOBODY
            ):
                raise Conflict(
                    f"system account {name} exists with UID {uid}, which is not a "
                    f"system ID (SYS_UID_MAX {uid_max}); rename the declaration"
                )
            primary = groups.get(user["group"])
            if primary is None or primary[2] != found[3]:
                raise Conflict(
                    f"system account {name} has another primary group than "
                    f"{user['group']}; fix the account or the declaration"
                )
            # systemd-sysusers never changes an existing account.
            declared = (user["description"], user["home"], NOLOGIN)
            fields = [*found, "", "", ""][4:7]
            differ = [
                f"{label} {actual or '(empty)'}, declared {wanted or '(empty)'}"
                for label, actual, wanted in zip(
                    ("description", "home", "shell"), fields, declared, strict=True
                )
                if actual != wanted
            ]
            if differ:
                raise Conflict(
                    f"system account {name} has {'; '.join(differ)}; "
                    "fix the account or the declaration"
                )

    def sysusers_text(self) -> str:
        """Nacre's sysusers.d file, or an empty string when nothing is declared."""
        d = self.desired
        lines = [f"g {name} -" for name in d["systemGroups"]]
        for user in d["systemUsers"]:
            description = f'"{user["description"]}"' if user["description"] else "-"
            lines.append(
                f"u {user['name']} -:{user['group']} {description} {user['home']} "
                f"{NOLOGIN}"
            )
        if not lines:
            return ""
        return (
            "# Managed by Nacre: system accounts and groups.\n"
            + "\n".join(lines)
            + "\n"
        )

    def account_expiry(self, name: str) -> str | None:
        """The shadow expiry field of `name`. Never read the password field."""
        for line in self.files.read("/etc/shadow").splitlines():
            fields = line.split(":")
            if fields[0] == name and len(fields) >= 8:
                return fields[7]
        return None

    def withdraw_accounts(
        self, users: set[str], groups: set[str], purge: bool = False
    ) -> None:
        """Disable withdrawn accounts and stop managing them and their groups.

        An account and its UID stay, so a later account never reuses the UID.
        """
        for key in self.state_withdrawn("account", users, purge):
            name = self.state_records[key]["name"]
            if (
                name in self.database("passwd")
                and self.account_expiry(name) != DISABLED
            ):
                self.run("usermod", "--expiredate", DISABLED, name)
                self.actions += 1
                print(f"disabled system account {name}; it stays")
            self.drop_state(key)
        for key in self.state_withdrawn("system-group", groups, purge):
            self.drop_state(key)

    def enable_accounts(self) -> None:
        """Enable a declared account that a withdrawal disabled."""
        for user in self.desired["systemUsers"]:
            name = user["name"]
            if self.account_expiry(name) == DISABLED:
                self.run("usermod", "--expiredate", "", name)
                self.actions += 1
                print(f"enabled system account {name}")

    def converge_accounts(self) -> None:
        """Record, then create the declared accounts and groups, then save their IDs."""
        d = self.desired
        users = {user["name"] for user in d["systemUsers"]}
        groups = set(d["systemGroups"])
        self.withdraw_accounts(users, groups)
        text = self.sysusers_text()
        if not text:
            if self.remove(SYSUSERS):
                self.updates += 1
                print(f"removed {SYSUSERS}")
            return
        # Again at convergence: package hooks can run after preflight.
        self.check_accounts()
        existing = {
            "account": self.database("passwd"),
            "system-group": self.database("group"),
        }
        wanted = [("system-group", name) for name in sorted(groups)] + [
            ("account", name) for name in sorted(users)
        ]
        # Record before the native change, as for every receipt record.
        for kind, name in wanted:
            key = f"{kind}:{name}"
            if key not in self.state_records:
                created = name not in existing[kind]
                self.record_state(
                    key, {"kind": kind, "name": name, "created": created, "id": None}
                )
        changed = self.files.write(SYSUSERS, text)
        if changed:
            self.updates += 1
            print(f"updated {SYSUSERS}")
        missing = [name for kind, name in wanted if name not in existing[kind]]
        if changed or missing:
            self.run("systemd-sysusers", SYSUSERS)
            self.actions += 1
        found = {
            "account": self.database("passwd"),
            "system-group": self.database("group"),
        }
        for kind, name in wanted:
            if name not in found[kind]:
                raise Conflict(
                    f"systemd-sysusers did not create {name}; another user database "
                    "may already define it"
                )
        self.check_accounts()
        for kind, name in wanted:
            key = f"{kind}:{name}"
            record = dict(self.state_records[key])
            record["id"] = int(found[kind][name][2])
            self.record_state(key, record)
        self.enable_accounts()

    def plan_accounts(self) -> list[Change]:
        """System accounts and groups to create, adopt or stop managing."""
        d = self.desired
        users, groups = self.database("passwd"), self.database("group")
        changes: list[Change] = []
        for kind, label, names, existing in (
            ("system-group", "system group", d["systemGroups"], groups),
            ("account", "system account", [u["name"] for u in d["systemUsers"]], users),
        ):
            for name in names:
                if kind == "account" and self.account_expiry(name) == DISABLED:
                    changes.append(Change("~", f"enable {label} {name}"))
                if f"{kind}:{name}" in self.state_records:
                    if name not in existing:
                        changes.append(Change("+", f"{label} {name} (recreate)"))
                    continue
                adopt = name in existing
                changes.append(
                    Change(
                        "~" if adopt else "+",
                        f"{'adopt ' if adopt else ''}{label} {name}",
                    )
                )
            for key in self.state_withdrawn(kind, set(names), purge=False):
                name = self.state_records[key]["name"]
                action = "disable" if kind == "account" else "stop managing"
                changes.append(Change("~", f"{action} {label} {name} (kept)"))
        text = self.sysusers_text()
        if text:
            changes.append(self.plan_file(SYSUSERS, text))
        elif self.files.path(SYSUSERS).exists():
            changes.append(Change("~", f"{SYSUSERS} (withdrawn, remove)"))
        return changes
