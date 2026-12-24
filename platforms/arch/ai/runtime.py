"""Converge Arch-owned llama.cpp, Caddy and Tailscale Serve policy."""

import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from nix_adapter import AdapterContext, BaseAdapter, Change, Conflict, Files, Native
from schema import AIManifest, Model, ModelFile, Unmanaged

STATE = "/var/lib/nix-config/arch"
RECEIPT = f"{STATE}/receipts/ai.json"
ADOPTED = f"{STATE}/adopted"
# The Caddy admin socket. Withdrawal runs without `paths`, so it stays a
# constant here; platforms/arch/ai/default.nix writes the same socket.
CADDY_SOCKET = "/run/caddy/admin.socket"
CADDY_ADMIN = f"unix/{CADDY_SOCKET}"
# The packaged runtime directory of the socket, and its tmpfiles rule.
CADDY_RUNTIME_OWNER = "750:caddy:caddy"
CADDY_TMPFILES = "/usr/lib/tmpfiles.d/caddy.conf"
# The unit file name of paths.nix switcherUnit; adapter-manifests checks it.
SWITCHER_UNIT = "llama-swap.service"
CADDY_UNIT = "caddy.service"
# The only address that llama-server, llama-swap and Caddy may bind.
LOOPBACK = "127.0.0.1"
# The readiness probe of the router and the proxy.
READY_ENDPOINT = "/v1/models"
READY_RETRIES = 10
READY_DELAY = 2.0


class AI(BaseAdapter[AIManifest | Unmanaged]):
    pending_template = f"{STATE}/ai-{{action}}.pending"

    def __init__(
        self,
        desired: Mapping[str, Any],
        files: Files | None = None,
        native: Native | None = None,
        context: AdapterContext | None = None,
    ):
        root = files.root if files else Path("/")
        super().__init__(
            desired=cast(AIManifest | Unmanaged, desired),
            root=root,
            native=native,
            files=files,
            context=context,
        )
        self._records: dict[str, dict[str, Any]] | None = None

    @property
    def phases(self) -> dict[str, Callable[[], None]]:
        return {"forget": self.forget}

    def forget(self) -> None:
        """Drop one record and its saved original; the native state stays."""
        request = cast("dict[str, Any]", self.desired).get("forget", "")
        kind, _, name = str(request).partition(":")
        if kind != "ai" or name not in self.records:
            raise Conflict(f"Nacre has no record {request}; AI records are ai:<name>")
        if isinstance(original := self.records[name].get("original"), str):
            self.remove(original)
        del self.records[name]
        self.save_records()
        print(f"forgot {request}; the native state stays as it is, unmanaged")

    @staticmethod
    def digest(text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()

    def check_unchanged(self, key: str, record: dict[str, Any]) -> None:
        """Raise `Conflict` if a file that Nacre wrote changed since then."""
        for path, digest in record.get("sha256", {}).items():
            if (
                self.files.path(path).exists()
                and self.digest(self.files.read(path)) != digest
            ):
                raise Conflict(
                    f"{path} changed since Nacre wrote it; restore it, "
                    f"or run `nacre forget ai:{key}` to leave it unmanaged"
                )

    def remember_written(self, key: str, paths: list[str]) -> None:
        """Record the checksums of the files that `key` just wrote."""
        record = dict(self.records[key])
        record["sha256"] = {path: self.digest(self.files.read(path)) for path in paths}
        self.record(key, record)

    # The receipt records what this adapter wrote and changed: the router
    # files, the Caddy site with the Caddyfile before Nacre and whether Caddy
    # ran then, and the Serve route. Withdrawal returns each one.

    @property
    def records(self) -> dict[str, dict[str, Any]]:
        if self._records is None:
            text = self.files.read(RECEIPT)
            try:
                value: object = (
                    json.loads(text) if text else {"version": 1, "records": {}}
                )
            except ValueError:
                raise Conflict(f"receipt {RECEIPT} is corrupt") from None
            data = cast("dict[str, object]", value) if isinstance(value, dict) else {}
            if data.get("version") != 1 or not isinstance(data.get("records"), dict):
                raise Conflict(f"receipt {RECEIPT} has an unknown format")
            self._records = cast("dict[str, dict[str, Any]]", data["records"])
        return self._records

    def record(self, key: str, value: dict[str, Any]) -> None:
        if self.records.get(key) != value:
            self.records[key] = dict(value)
            self.save_records()

    def save_records(self) -> None:
        receipt = {"version": 1, "records": self.records}
        self.files.write(
            RECEIPT, json.dumps(receipt, indent=2, sort_keys=True) + "\n", 0o600
        )

    def withdraw(self, keep: set[str]) -> None:
        """Withdraw each record outside `keep`: the route, then Caddy, then the router."""
        for key in ("serve", "caddy", "router"):
            if key in self.records and key not in keep:
                self.check_unchanged(key, self.records[key])
        for key in ("serve", "caddy", "router"):
            if key in self.records and key not in keep:
                getattr(self, f"withdraw_{key}")(self.records[key])
                del self.records[key]
                self.save_records()
                self.actions += 1

    def plan_withdrawals(self, keep: set[str]) -> list[Change]:
        """The withdrawal of each record outside `keep`."""
        return [
            Change("~", "withdraw " + self.withdrawal_note(key))
            for key in ("serve", "caddy", "router")
            if key in self.records and key not in keep
        ]

    def withdrawal_note(self, key: str) -> str:
        if key == "serve":
            return f"the Tailscale Serve route on port {self.records[key]['port']}"
        if key == "caddy":
            return "the Caddy site and restore the Caddyfile"
        return f"{SWITCHER_UNIT} and its configuration"

    def withdraw_serve(self, record: dict[str, Any]) -> None:
        query = self.run("tailscale", "serve", "status", "--json", check=False)
        if query.returncode != 0:
            raise Conflict(
                "cannot read the Tailscale Serve status to remove the route; start "
                "tailscaled and rerun, or run `nacre forget ai:serve`"
            )
        status = query.stdout
        if record["target"] in status and record["port"] in status:
            self.run("tailscale", "serve", f"--https={record['port']}", "off")

    def withdraw_caddy(self, record: dict[str, Any]) -> None:
        """Remove the site and restore the Caddyfile; stop Caddy if Nacre started it."""
        self.remove(record["site"])
        caddyfile = record["caddyfile"]
        if record["original"] is not None:
            original = json.loads(self.files.read(record["original"]))
            self.files.write(caddyfile, original["text"])
            self.remove(record["original"])
        else:
            self.remove(caddyfile)
        state = self.unit(CADDY_UNIT)
        running = state.get("ActiveState") == "active"
        if not (record["wasEnabled"] or record["wasActive"]):
            if running or state.get("UnitFileState") == "enabled":
                self.systemd.disable(CADDY_UNIT, now=True)
        elif running:
            self.run("caddy", "reload", "--config", caddyfile, "--address", CADDY_ADMIN)

    def withdraw_router(self, record: dict[str, Any]) -> None:
        state = self.unit(SWITCHER_UNIT)
        if (
            state.get("UnitFileState") == "enabled"
            or state.get("ActiveState") == "active"
        ):
            self.systemd.disable(SWITCHER_UNIT, now=True)
        unit = self.remove(record["unit"])
        self.remove(record["config"])
        if unit:
            self.systemd.daemon_reload()

    def save_caddy_original(self, caddyfile: str) -> str | None:
        """Save the Caddyfile before Nacre; it can hold secrets, so root only."""
        if not self.files.path(caddyfile).exists():
            return None
        saved = f"{ADOPTED}/{hashlib.sha256(caddyfile.encode()).hexdigest()}.json"
        text = self.files.read(caddyfile)
        self.files.write(
            saved, json.dumps({"path": caddyfile, "text": text}) + "\n", 0o600
        )
        return saved

    def managed(self) -> AIManifest:
        d = self.desired
        if d["llama"] is True:
            return d
        raise Conflict("AI services are not managed")

    @staticmethod
    def model_receipt(path: Path, declaration: Model, file: ModelFile) -> str:
        info = path.stat()
        fingerprint = ":".join(
            str(value)
            for value in (
                info.st_dev,
                info.st_ino,
                info.st_size,
                int(info.st_mtime),
                int(info.st_ctime),
            )
        )
        return "\n".join(
            [
                declaration["repository"],
                declaration["revision"],
                file["file"],
                file["sha256"],
                fingerprint,
                "",
            ]
        )

    def caddy_main(self) -> str:
        generated = self.managed()["generated"]
        current = self.files.read(self.path_str("caddyMain"))
        if current == generated["caddyMain"]:
            return current
        if not current or current == generated["packageCaddy"]:
            return generated["caddyMain"]
        site_dir = os.path.dirname(self.path_str("caddySite"))
        if (
            f'admin "{CADDY_ADMIN}"' in current
            and f"import {site_dir}/*" in current
            and "http://" not in current
        ):
            return current
        raise Conflict("existing Caddyfile requires explicit adoption")

    def preflight(self, installed: bool = False) -> bool:
        """Whether the prepared llama.cpp build and models match the declaration.

        Return False while preparation never completed. Raise `Conflict` when
        prepared assets exist but do not match, or, with `installed`, when a
        native command or unit that convergence needs is missing.
        """
        if not self.desired["llama"]:
            # Ready only to withdraw what an earlier deployment left.
            return bool(self.records)
        d = self.managed()
        self.check_loopback(d)
        if any(
            not Path(path).is_absolute()
            for model in d["models"].values()
            for path in (model["path"], *(file["path"] for file in model["files"]))
        ):
            raise Conflict("model paths must be absolute")
        if not self.prepared(d, installed):
            return False
        self.check_receipts(d)
        self.check_owned_files(d)
        if installed:
            self.check_native(d)
        return True

    @staticmethod
    def check_loopback(d: AIManifest) -> None:
        """Raise `Conflict` unless the server, router and proxy bind only to loopback."""
        server = d["server"]["host"]
        if server != LOOPBACK:
            raise Conflict(
                f"llama-server must bind to loopback {LOOPBACK}, not {server}"
            )
        switcher = d["switcher"]["listen"].rpartition(":")[0]
        if switcher != LOOPBACK:
            raise Conflict(
                f"llama-swap must listen on loopback {LOOPBACK}, not {switcher}"
            )
        binds = [
            line.split()[1:]
            for line in d["generated"]["caddySite"].splitlines()
            if line.split()[:1] == ["bind"]
        ]
        if binds != [[LOOPBACK]]:
            shown = " ".join(" ".join(bind) for bind in binds) or "no bind"
            raise Conflict(f"Caddy must bind to loopback {LOOPBACK}, not {shown}")

    def prepared(self, d: AIManifest, installed: bool) -> bool:
        """Whether the selector points at a complete prepared revision.

        Raise `Conflict` on a selector or asset set that exists but is wrong.
        """
        f = self.files
        install_prefix = d["source"]["installPrefix"]
        current = f.path(install_prefix + "/current", symlink_leaf=True)
        desired_link = (
            f"revisions/{d['source']['revision']}-"
            f"{d['source']['grammarRepetitionThreshold']}"
        )
        if not current.exists() and not current.is_symlink():
            if installed and f.path(install_prefix).exists():
                raise Conflict("prepared llama-server selector is missing")
            return False
        if not current.is_symlink() or os.readlink(current) != desired_link:
            raise Conflict(
                "prepared llama-server selector does not match the declaration"
            )
        revision_prefix = install_prefix + "/" + desired_link
        executable = f.path(revision_prefix + "/bin/llama-server")
        receipt = f.read(revision_prefix + "/nix-config-build").strip()
        models = [
            f.path(file["path"])
            for model in d["models"].values()
            for file in model["files"]
        ]
        complete = executable.is_file() and all(model.is_file() for model in models)
        if not complete or not receipt:
            # The selector exists here, so the assets were prepared once.
            raise Conflict("prepared llama.cpp assets are incomplete")
        return True

    def check_receipts(self, d: AIManifest) -> None:
        """Raise `Conflict` unless the build and model receipts match the declaration."""
        f = self.files
        source = d["source"]
        revision_prefix = (
            f"{source['installPrefix']}/revisions/"
            f"{source['revision']}-{source['grammarRepetitionThreshold']}"
        )
        receipt = f.read(revision_prefix + "/nix-config-build").strip()
        if receipt != f"{source['revision']} {source['grammarRepetitionThreshold']}":
            raise Conflict(
                "prepared llama-server receipt does not match the declaration"
            )
        for declaration in d["models"].values():
            for file in declaration["files"]:
                receipt_path = file["path"] + ".nix-config-receipt"
                if not f.metadata_matches(receipt_path) or f.read(
                    receipt_path
                ) != self.model_receipt(f.path(file["path"]), declaration, file):
                    raise Conflict(
                        "prepared model receipt does not match the declaration: "
                        + file["path"]
                    )

    def check_owned_files(self, d: AIManifest) -> None:
        """Read the router and proxy files and their pending markers."""
        f = self.files
        f.read(self.path_str("switcherConfig"))
        f.read(self.path_str("switcherUnit"))
        f.pending("llama")
        if d["proxy"]:
            self.caddy_main()
            f.read(self.path_str("caddySite"))
            f.pending("caddy")
            f.pending("serve")

    def check_native(self, d: AIManifest) -> None:
        """Raise `Conflict` if a command or unit that convergence uses is missing."""
        required = {"systemctl", "curl"}
        if d["proxy"]:
            required |= {"caddy", "stat", "systemd-tmpfiles", "tailscale"}
        missing = sorted(c for c in required if not self.native.available(c))
        if missing:
            raise Conflict(
                "required native AI commands are missing: " + " ".join(missing)
            )
        if d["proxy"]:
            self.ready_unit(CADDY_UNIT)

    def ensure_service(self, name: str, action: str, restart: bool = False) -> None:
        self.converge_unit(
            name, restart=restart, before_change=lambda: self.files.mark(action)
        )

    def remove(self, name: str) -> bool:
        path = self.files.path(name)
        if not path.exists():
            return False
        if not path.is_file():
            raise Conflict(f"managed path is not a regular file: {name}")
        path.unlink()
        self.files.sync_dir(path.parent)
        return True

    def purge(self) -> None:
        """Withdraw the route, the Caddy site and the router from the receipt.

        Prepared binaries, models and receipts stay: they are mutable assets
        that are expensive to rebuild. Caddy itself stays installed.
        """
        self.withdraw(keep=set())
        print("AI services withdrawn; prepared binaries and models were kept.")

    def _curl_ready(
        self,
        port: int,
        endpoint: str = READY_ENDPOINT,
        retries: int = READY_RETRIES,
        delay: float = READY_DELAY,
    ) -> None:
        url = f"http://{LOOPBACK}:{port}{endpoint}"
        last_err = ""
        for attempt in range(1, retries + 1):
            try:
                self.run("curl", "--fail", "--silent", "--show-error", url)
                return
            except Conflict as exc:
                last_err = str(exc)
                if attempt < retries:
                    time.sleep(delay)
        raise Conflict(f"curl failed after {retries} retries; last: {last_err}")

    def plan(self) -> list[Change]:
        """What converge would change, judged the way converge judges it."""
        if not self.desired["llama"]:
            return self.plan_withdrawals(keep=set()) or [
                Change("=", "AI services unmanaged")
            ]
        d = self.managed()
        if not self.preflight(installed=True):
            return [Change("-", "AI preparation never completed; run nacre ai prepare")]
        keep = {"router", "caddy", "serve"} if d["proxy"] else {"router"}
        return self.plan_withdrawals(keep) + self.plan_converge(d)

    def plan_converge(self, d: AIManifest) -> list[Change]:
        """The router, proxy and route changes of a prepared, declared AI."""
        f = self.files
        generated = d["generated"]
        config = self.plan_file(
            self.path_str("switcherConfig"),
            generated["switcherConfig"],
        )
        unit = self.plan_file(
            self.path_str("switcherUnit"),
            generated["switcherUnit"],
        )
        changes = [config, unit, *self.plan_unit(SWITCHER_UNIT)]
        pending = f.pending("llama")
        if config.kind != "=" or unit.kind != "=" or pending:
            changes.append(Change("~", f"restart {SWITCHER_UNIT}"))
        if d["proxy"]:
            caddy = [
                self.plan_file(
                    self.path_str("caddyMain"),
                    self.caddy_main(),
                ),
                self.plan_file(
                    self.path_str("caddySite"),
                    generated["caddySite"],
                ),
            ]
            changes += [*caddy, *self.plan_unit(CADDY_UNIT)]
            if any(change.kind != "=" for change in caddy) or f.pending("caddy"):
                changes.append(Change("~", f"reload {CADDY_UNIT}"))
            status = self.run("tailscale", "serve", "status", "--json").stdout
            target = f"http://{LOOPBACK}:{d['localPort']}"
            port = str(d["httpsPort"])
            if target not in status or port not in status:
                changes.append(Change("+", f"tailscale serve --https={port} {target}"))
            else:
                changes.append(Change("=", f"tailscale serve --https={port}"))
        return changes

    def converge(self, preflighted: bool = False) -> None:
        """Converge llama-swap, then the Caddy proxy and the Tailscale Serve route.

        Skip with a message while preparation never completed.
        """
        if not self.desired["llama"]:
            self.withdraw(keep=set())
            print("AI services unmanaged.")
            return
        d = self.managed()
        if not preflighted and not self.preflight(installed=True):
            print("AI services skipped: selected model is not prepared.")
            return
        self.withdraw(keep={"router", "caddy", "serve"} if d["proxy"] else {"router"})
        self.converge_router(d)
        if d["proxy"]:
            self.converge_caddy(d)
            self.converge_serve(d)
        print(
            f"AI services converged: {self.updates} files updated, {self.actions} runtime actions."
        )

    def converge_router(self, d: AIManifest) -> None:
        """Install the llama-swap config and unit, and run it until it answers."""
        f = self.files
        generated = d["generated"]
        switcher_config = self.path_str("switcherConfig")
        switcher_unit = self.path_str("switcherUnit")
        # Record first (without checksums), so a crash still leaves a record.
        self.record("router", {"config": switcher_config, "unit": switcher_unit})
        config_changed = self.write(
            switcher_config, generated["switcherConfig"], "llama"
        )
        unit_changed = self.write(switcher_unit, generated["switcherUnit"], "llama")
        pending = f.pending("llama")
        if config_changed or unit_changed or pending:
            self.run("systemctl", "daemon-reload")
            self.actions += 1
        self.ensure_service(SWITCHER_UNIT, "llama", restart=pending or config_changed)
        self.remember_written("router", [switcher_config, switcher_unit])
        self._curl_ready(d["server"]["port"])
        f.clear("llama")

    def converge_caddy(self, d: AIManifest) -> None:
        """Install and validate the Caddy site, then reload Caddy when it changed.

        Raise `Conflict` unless Caddy's admin endpoint is a Unix socket.
        """
        f = self.files
        caddy_file = self.path_str("caddyMain")
        caddy_site = self.path_str("caddySite")
        if "caddy" not in self.records:
            state = self.unit(CADDY_UNIT)
            self.record(
                "caddy",
                {
                    "site": caddy_site,
                    "caddyfile": caddy_file,
                    "original": self.save_caddy_original(caddy_file),
                    "wasEnabled": state.get("UnitFileState") == "enabled",
                    "wasActive": state.get("ActiveState") == "active",
                },
            )
        # Drop the checksums while writing: a crash in between is no drift.
        self.record(
            "caddy", {k: v for k, v in self.records["caddy"].items() if k != "sha256"}
        )
        self.write(caddy_file, self.caddy_main(), "caddy")
        self.write(caddy_site, d["generated"]["caddySite"], "caddy")
        self.remember_written("caddy", [caddy_file, caddy_site])
        pending = f.pending("caddy")
        runtime_dir = self.run(
            "stat", "--format=%a:%U:%G", os.path.dirname(CADDY_SOCKET), check=False
        )
        if runtime_dir.returncode or runtime_dir.stdout.strip() != CADDY_RUNTIME_OWNER:
            self.run("systemd-tmpfiles", "--create", CADDY_TMPFILES)
        self.run("caddy", "validate", "--config", caddy_file, "--adapter", "caddyfile")
        state = self.ready_unit(CADDY_UNIT)
        self.ensure_service(
            CADDY_UNIT, "caddy", restart=state.get("ActiveState") != "active"
        )
        kind = self.run("stat", "--format=%F", CADDY_SOCKET).stdout.strip()
        if kind != "socket":
            raise Conflict("Caddy admin endpoint is not a Unix socket")
        if pending:
            self.run(
                "caddy",
                "reload",
                "--config",
                caddy_file,
                "--address",
                CADDY_ADMIN,
            )
            self.actions += 1
        f.clear("caddy")
        self._curl_ready(d["localPort"])

    def converge_serve(self, d: AIManifest) -> None:
        """Route the tailnet HTTPS port to the proxy with Tailscale Serve.

        Raise `Conflict` instead of replacing another Serve configuration.
        """
        f = self.files
        target = f"http://{LOOPBACK}:{d['localPort']}"
        port = str(d["httpsPort"])
        status = self.run("tailscale", "serve", "status", "--json").stdout
        if target not in status or port not in status:
            if status.strip() not in ("", "{}", "null"):
                raise Conflict(
                    "existing Tailscale Serve configuration requires explicit adoption"
                )
            f.mark("serve")
            # Record first: a crash after the change still leaves its record.
            self.record("serve", {"port": port, "target": target})
            self.run("tailscale", "serve", "--bg", f"--https={port}", target)
            self.actions += 1
            status = self.run("tailscale", "serve", "status", "--json").stdout
            if target not in status or port not in status:
                raise Conflict("Tailscale Serve route did not converge")
        self.record("serve", {"port": port, "target": target})
        f.clear("serve")
