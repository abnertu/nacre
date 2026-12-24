# pyright: standard
"""Isolated contract tests for the native llama.cpp adapter."""

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from nix_adapter import FakeNative, FakeProcess, Files


def load_program(variable: str, name: str, root: Path):
    """Load the program file that the check passes in `variable`, on `root`."""
    with patch.dict(os.environ, {"NACRE_ROOT": str(root)}):
        spec = importlib.util.spec_from_file_location(name, os.environ[variable])
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


SOURCE = Path(sys.argv.pop()).resolve()
PACKAGE_CADDY = Path(sys.argv.pop()).resolve()
sys.path.insert(0, str(SOURCE.parent))
spec = importlib.util.spec_from_file_location("ai_runtime", SOURCE)
assert spec is not None and spec.loader is not None
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class Native(FakeNative):
    def __init__(self):
        super().__init__()
        self.services = {
            "llama-swap.service": {
                "LoadState": "loaded",
                "ActiveState": "inactive",
                "UnitFileState": "disabled",
            },
            "caddy.service": {
                "LoadState": "loaded",
                "ActiveState": "inactive",
                "UnitFileState": "disabled",
            },
        }
        self.serve = "{}"
        self.serve_down = False

    def run(self, *args, check=True, **kwargs):
        self.calls.append(args)
        if args[:2] == ("systemctl", "show"):
            return FakeProcess(
                "\n".join(f"{k}={v}" for k, v in self.services[args[2]].items())
            )
        if args[:2] in (
            ("systemctl", "enable"),
            ("systemctl", "start"),
            ("systemctl", "restart"),
        ):
            key = "UnitFileState" if args[1] == "enable" else "ActiveState"
            self.services[args[2]][key] = (
                "enabled" if key == "UnitFileState" else "active"
            )
        if args[:4] == ("tailscale", "serve", "status", "--json"):
            return FakeProcess(self.serve, returncode=1 if self.serve_down else 0)
        if args[:2] == ("stat", "--format=%a:%U:%G"):
            return FakeProcess("750:caddy:caddy\n")
        if args[:2] == ("stat", "--format=%F"):
            return FakeProcess("socket\n")
        if args[:3] == ("tailscale", "serve", "--bg"):
            self.serve = json.dumps({"443": "http://127.0.0.1:11435"})
        if args[:3] == ("tailscale", "serve", "--https=443") and args[-1] == "off":
            self.serve = "{}"
        if args[:3] == ("systemctl", "disable", "--now"):
            self.services[args[3]].update(
                UnitFileState="disabled", ActiveState="inactive"
            )
        return FakeProcess()


class AITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in (
            "etc/caddy/conf.d",
            "etc/llama-swap",
            "etc/llama/server",
            "etc/systemd/system/llama-server.service.d",
            "var/lib/nix-config/arch",
            "var/lib/llama/models",
            "opt/llama/revisions/deadbeef-20000/bin",
        ):
            (self.root / name).mkdir(parents=True)
        (self.root / "opt/llama/revisions/deadbeef-20000/bin/llama-server").write_text(
            "binary"
        )
        (self.root / "opt/llama/revisions/deadbeef-20000/nix-config-build").write_text(
            "deadbeef 20000\n"
        )
        (self.root / "opt/llama/current").symlink_to("revisions/deadbeef-20000")
        (self.root / "var/lib/llama/models/model.gguf").write_text("model")
        self.files = Files(
            self.root,
            (os.getuid(), os.getgid()),
            pending_template="/var/lib/nix-config/arch/ai-{action}.pending",
        )
        self.native = Native()
        self.desired = {
            "llama": True,
            "proxy": True,
            "paths": {
                "switcherConfig": "/etc/llama-swap/config.yaml",
                "switcherUnit": "/etc/systemd/system/llama-swap.service",
                "caddyMain": "/etc/caddy/Caddyfile",
                "caddySite": "/etc/caddy/conf.d/nix-config-llama.caddy",
            },
            "localPort": 11435,
            "httpsPort": 443,
            "source": {
                "installPrefix": "/opt/llama",
                "revision": "deadbeef",
                "grammarRepetitionThreshold": 20000,
            },
            "server": {"host": "127.0.0.1", "port": 11434},
            "model": {
                "id": "agent",
                "path": "/var/lib/llama/models/model.gguf",
                "device": "ROCm0",
                "contextSize": 98304,
                "fitTarget": 1024,
                "cacheTypeK": "q8_0",
                "cacheTypeV": "q8_0",
                "batchSize": 2048,
                "microBatchSize": 512,
                "parallel": 1,
                "enableThinking": True,
                "temperature": 1.0,
                "topP": 0.95,
                "topK": 20,
                "minP": 0.0,
                "presencePenalty": 0.0,
                "repetitionPenalty": 1.0,
            },
            "models": {
                "qwen": {
                    "id": "agent",
                    "repository": "fixture/model",
                    "revision": "deadbeef",
                    "path": "/var/lib/llama/models/model.gguf",
                    "files": [
                        {
                            "file": "model.gguf",
                            "path": "/var/lib/llama/models/model.gguf",
                            "sha256": hashlib.sha256(b"model").hexdigest(),
                        }
                    ],
                }
            },
            "switcher": {
                "binary": "/nix/store/llama-swap/bin/llama-swap",
                "listen": "127.0.0.1:11434",
                "startPort": 12434,
                "includeAliasesInList": True,
                "groups": {
                    "default": {
                        "swap": True,
                        "exclusive": True,
                        "members": ["agent"],
                    }
                },
                "models": {
                    "agent": {
                        "cmd": "/opt/llama/current/bin/llama-server --model /var/lib/llama/models/model.gguf --port ${PORT}",
                        "proxy": "http://127.0.0.1:${PORT}",
                        "checkEndpoint": "/health",
                        "aliases": ["agent", "agent:coding"],
                        "filters": {
                            "setParamsByID": {
                                "agent": {
                                    "temperature": 1.0,
                                    "top_p": 0.95,
                                    "top_k": 20,
                                    "min_p": 0.0,
                                    "presence_penalty": 0.0,
                                    "repetition_penalty": 1.0,
                                },
                                "agent:coding": {
                                    "temperature": 0.6,
                                    "top_p": 0.95,
                                    "top_k": 20,
                                    "min_p": 0.0,
                                    "presence_penalty": 0.0,
                                    "repetition_penalty": 1.0,
                                    "chat_template_kwargs": {"enable_thinking": True},
                                },
                            }
                        },
                    }
                },
            },
        }
        site = ":11435 {\n    bind 127.0.0.1\n    @api path /health /v1/*\n    handle @api { reverse_proxy 127.0.0.1:11434 }\n    respond 404\n}\n"
        package_caddy = PACKAGE_CADDY.read_text()
        self.desired["generated"] = {
            "switcherConfig": json.dumps(self.desired["switcher"]),
            "switcherUnit": "[Unit]\nDescription=Nix-config llama-swap model router\n[Service]\nEnvironment=LD_LIBRARY_PATH=/opt/llama/current/lib:/opt/llama/current/lib64\nExecStart=/nix/store/llama-swap/bin/llama-swap --config /etc/llama-swap/config.yaml --listen 127.0.0.1:11434\n",
            "caddyMain": '{\n    admin "unix//run/caddy/admin.socket"\n}\nimport /etc/caddy/conf.d/*\n',
            "caddySite": site,
            "packageCaddy": package_caddy,
        }
        self.generated = cast(dict[str, Any], self.desired["generated"])
        model = self.root / "var/lib/llama/models/model.gguf"
        receipt = self.root / "var/lib/llama/models/model.gguf.nix-config-receipt"
        declaration = self.desired["models"]["qwen"]
        receipt.write_text(
            runtime.AI.model_receipt(model, declaration, declaration["files"][0])
        )

    def ai(self):
        return runtime.AI(self.desired, self.files, self.native)

    def test_pending_action_reaches_the_cli(self):
        ai = runtime.AI(
            self.desired, Files(self.root, (os.getuid(), os.getgid())), self.native
        )
        ai.files.mark("probe")
        common = load_program("COMMON_SOURCE", "nacre_common", self.root)
        self.assertIn("ai-probe", common.pending_work())

    def test_converges_model_router_and_proxy(self):
        self.ai().converge()
        config = json.loads((self.root / "etc/llama-swap/config.yaml").read_text())
        self.assertEqual(
            config["models"]["agent"]["aliases"], ["agent", "agent:coding"]
        )
        self.assertEqual(
            config["models"]["agent"]["filters"]["setParamsByID"]["agent:coding"][
                "temperature"
            ],
            0.6,
        )
        unit = (self.root / "etc/systemd/system/llama-swap.service").read_text()
        self.assertIn(
            "Environment=LD_LIBRARY_PATH=/opt/llama/current/lib:/opt/llama/current/lib64",
            unit,
        )
        self.assertIn("--config /etc/llama-swap/config.yaml", unit)
        self.assertIn("--listen 127.0.0.1:11434", unit)
        self.assertTrue(any(c[:2] == ("caddy", "reload") for c in self.native.calls))
        self.assertFalse(
            list((self.root / "var/lib/nix-config/arch").glob("*.pending"))
        )

    def test_plan_reports_router_and_proxy_work_then_agrees_after_converge(self):
        before = sorted(str(p) for p in self.root.rglob("*"))
        lines = [f"{c.kind} {c.text}" for c in self.ai().plan()]
        for expected in (
            "+ /etc/llama-swap/config.yaml",
            "+ /etc/systemd/system/llama-swap.service",
            "~ restart llama-swap.service",
            "+ /etc/caddy/conf.d/nix-config-llama.caddy",
            "~ reload caddy.service",
        ):
            self.assertIn(expected, lines)
        self.assertEqual(sorted(str(p) for p in self.root.rglob("*")), before)
        self.assertFalse(
            [
                c
                for c in self.native.calls
                if c[:2] in (("caddy", "reload"),) or "--bg" in c
            ]
        )
        self.ai().converge()
        lines = [f"{c.kind} {c.text}" for c in self.ai().plan()]
        self.assertTrue(all(line.startswith("=") for line in lines), lines)

    def test_repeat_repairs_no_files_and_performs_no_reload(self):
        self.ai().converge()
        self.native.calls.clear()
        result = self.ai()
        result.converge()
        self.assertEqual(result.updates, 0)
        self.assertFalse(any(c[:2] == ("caddy", "reload") for c in self.native.calls))

    def test_purge_withdraws_route_site_and_router_but_keeps_assets(self):
        (self.root / "etc/caddy/Caddyfile").write_text(self.generated["packageCaddy"])
        self.ai().converge()
        self.native.calls.clear()
        self.ai().purge()
        self.assertEqual(self.native.serve, "{}")
        self.assertFalse(
            (self.root / "etc/caddy/conf.d/nix-config-llama.caddy").exists()
        )
        self.assertEqual(
            (self.root / "etc/caddy/Caddyfile").read_text(),
            self.generated["packageCaddy"],
        )
        self.assertEqual(
            self.native.services["caddy.service"]["UnitFileState"], "disabled"
        )
        self.assertEqual(
            self.native.services["llama-swap.service"]["UnitFileState"], "disabled"
        )
        self.assertFalse((self.root / "etc/systemd/system/llama-swap.service").exists())
        self.assertFalse((self.root / "etc/llama-swap/config.yaml").exists())
        self.assertTrue((self.root / "var/lib/llama/models/model.gguf").exists())
        self.assertTrue((self.root / "opt/llama/current").exists())

    def receipt(self):
        path = self.root / "var/lib/nix-config/arch/receipts/ai.json"
        return json.loads(path.read_text())["records"] if path.exists() else {}

    def test_withdrawn_ai_returns_the_host_to_its_state_before_nacre(self):
        (self.root / "etc/caddy/Caddyfile").write_text(self.generated["packageCaddy"])
        self.ai().converge()
        self.assertEqual(set(self.receipt()), {"router", "caddy", "serve"})
        self.desired = {"llama": False}
        self.assertTrue(self.ai().preflight(installed=True))
        self.native.calls.clear()
        self.ai().converge()
        self.assertEqual(self.native.serve, "{}")
        self.assertFalse(
            (self.root / "etc/caddy/conf.d/nix-config-llama.caddy").exists()
        )
        self.assertEqual(
            (self.root / "etc/caddy/Caddyfile").read_text(),
            self.generated["packageCaddy"],
        )
        for unit in ("caddy.service", "llama-swap.service"):
            self.assertEqual(
                self.native.services[unit]["UnitFileState"], "disabled", unit
            )
        self.assertFalse((self.root / "etc/systemd/system/llama-swap.service").exists())
        self.assertFalse((self.root / "etc/llama-swap/config.yaml").exists())
        self.assertIn(("systemctl", "daemon-reload"), self.native.calls)
        self.assertTrue((self.root / "var/lib/llama/models/model.gguf").exists())
        self.assertEqual(self.receipt(), {})
        self.assertFalse(self.ai().preflight(installed=True))

    def test_plan_names_the_withdrawals(self):
        self.ai().converge()
        self.desired["proxy"] = False
        lines = [f"{c.kind} {c.text}" for c in self.ai().plan()]
        self.assertIn("~ withdraw the Tailscale Serve route on port 443", lines)
        self.assertIn("~ withdraw the Caddy site and restore the Caddyfile", lines)
        self.desired = {"llama": False}
        lines = [f"{c.kind} {c.text}" for c in self.ai().plan()]
        self.assertIn("~ withdraw llama-swap.service and its configuration", lines)

    def test_edited_caddyfile_stops_withdrawal_and_forget_recovers(self):
        self.ai().converge()
        (self.root / "etc/caddy/Caddyfile").write_text("operator edit\n")
        self.desired["proxy"] = False
        with self.assertRaisesRegex(runtime.Conflict, "nacre forget ai:caddy"):
            self.ai().converge()
        self.assertEqual(
            (self.root / "etc/caddy/Caddyfile").read_text(), "operator edit\n"
        )
        runtime.AI(
            dict(self.desired, forget="ai:caddy"), self.files, self.native
        ).forget()
        self.ai().converge()
        self.assertEqual(
            (self.root / "etc/caddy/Caddyfile").read_text(), "operator edit\n"
        )
        self.assertNotIn("caddy", self.receipt())

    def test_unreadable_serve_status_keeps_the_route_record(self):
        self.ai().converge()
        self.native.serve_down = True
        self.desired["proxy"] = False
        with self.assertRaisesRegex(runtime.Conflict, "nacre forget ai:serve"):
            self.ai().converge()
        self.assertIn("serve", self.receipt())

    def test_withdrawn_proxy_keeps_the_router(self):
        self.ai().converge()
        self.desired["proxy"] = False
        self.ai().converge()
        self.assertEqual(self.native.serve, "{}")
        self.assertFalse(
            (self.root / "etc/caddy/conf.d/nix-config-llama.caddy").exists()
        )
        self.assertFalse((self.root / "etc/caddy/Caddyfile").exists())
        self.assertTrue((self.root / "etc/systemd/system/llama-swap.service").exists())
        self.assertEqual(set(self.receipt()), {"router"})

    def test_caddy_that_ran_before_nacre_keeps_running(self):
        self.native.services["caddy.service"].update(
            UnitFileState="enabled", ActiveState="active"
        )
        self.ai().converge()
        self.desired["proxy"] = False
        self.native.calls.clear()
        self.ai().converge()
        self.assertEqual(self.native.services["caddy.service"]["ActiveState"], "active")
        self.assertTrue(any(c[:2] == ("caddy", "reload") for c in self.native.calls))

    def test_disabled_preserves_state(self):
        path = self.root / "etc/llama-swap/config.yaml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("existing")
        marker = self.root / "var/lib/nix-config/arch/ai-llama.pending"
        marker.write_text("")
        self.desired = {"llama": False}
        self.ai().converge()
        self.assertEqual(path.read_text(), "existing")
        self.assertTrue(marker.exists())
        self.assertEqual(self.native.calls, [])

    def assert_stops_off_loopback(self, value: str) -> None:
        with self.assertRaisesRegex(runtime.Conflict, f"loopback.*{value}"):
            self.ai().preflight()
        self.assertEqual(self.native.calls, [])

    def test_server_off_loopback_stops_preflight(self):
        cast(dict[str, Any], self.desired["server"])["host"] = "0.0.0.0"
        self.assert_stops_off_loopback("0.0.0.0")

    def test_switcher_off_loopback_stops_preflight(self):
        cast(dict[str, Any], self.desired["switcher"])["listen"] = "0.0.0.0:11434"
        self.assert_stops_off_loopback("0.0.0.0")

    def test_proxy_off_loopback_stops_preflight(self):
        self.generated["caddySite"] = self.generated["caddySite"].replace(
            "bind 127.0.0.1", "bind 0.0.0.0"
        )
        self.assert_stops_off_loopback("0.0.0.0")

    def test_missing_prepared_assets_fail_after_selector_exists(self):
        (self.root / "opt/llama/current/bin/llama-server").unlink()
        result = self.ai()
        with self.assertRaisesRegex(runtime.Conflict, "assets are incomplete"):
            result.converge()
        self.assertEqual(result.updates, 0)
        self.assertEqual(self.native.calls, [])

    def test_model_metadata_drift_invalidates_preparation_receipt(self):
        model = self.root / "var/lib/llama/models/model.gguf"
        model.write_text("changed")
        with self.assertRaisesRegex(runtime.Conflict, "model receipt"):
            self.ai().preflight(installed=True)

    def add_completion_model(self):
        models = cast(dict[str, dict[str, Any]], self.desired["models"])
        declaration = dict(models["qwen"])
        first = declaration["files"][0]
        # A split model below a repository directory.
        declaration["files"] = [
            first
            | {
                "file": f"Q4/part-{part}.gguf",
                "path": f"/var/lib/llama/models/completion/Q4/part-{part}.gguf",
            }
            for part in (1, 2)
        ]
        declaration["path"] = declaration["files"][0]["path"]
        models["completion"] = declaration
        return declaration

    def prepare_part(self, declaration, part):
        file = declaration["files"][part]
        path = self.root / file["path"].lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic completion")
        Path(str(path) + ".nix-config-receipt").write_text(
            runtime.AI.model_receipt(path, declaration, file)
        )
        return path

    def test_second_model_must_exist_before_any_convergence(self):
        self.prepare_part(self.add_completion_model(), 0)
        with self.assertRaisesRegex(runtime.Conflict, "assets are incomplete"):
            self.ai().converge()
        self.assertEqual(self.native.calls, [])

    def test_second_model_receipt_is_independently_verified(self):
        declaration = self.add_completion_model()
        self.prepare_part(declaration, 0)
        model = self.prepare_part(declaration, 1)
        self.assertTrue(self.ai().preflight(installed=True))
        self.native.calls.clear()
        model.write_text("drift")
        with self.assertRaisesRegex(runtime.Conflict, "model receipt"):
            self.ai().preflight(installed=True)
        self.assertEqual(self.native.calls, [])

    def test_pending_restarts_then_clears(self):
        self.files.mark("llama")
        self.ai().converge()
        self.assertIn(("systemctl", "restart", "llama-swap.service"), self.native.calls)
        self.assertFalse(self.files.pending("llama"))
        self.assertIn(("systemctl", "daemon-reload"), self.native.calls)

    def test_changed_unit_restarts_the_router_as_planned(self):
        self.ai().converge()
        self.native.calls.clear()
        self.generated["switcherUnit"] += "# A new router binary\n"
        lines = [f"{c.kind} {c.text}" for c in self.ai().plan()]
        self.ai().converge()
        self.assertIn(("systemctl", "restart", "llama-swap.service"), self.native.calls)
        self.assertIn("~ restart llama-swap.service", lines)

    def test_rejects_mismatched_prepared_receipt(self):
        (self.root / "opt/llama/current/nix-config-build").write_text("other 20000\n")
        with self.assertRaises(runtime.Conflict):
            self.ai().preflight(installed=True)

    def test_rejects_unowned_prepared_selector(self):
        (self.root / "opt/llama/current").unlink()
        (self.root / "opt/llama/current").symlink_to("revisions/other-20000")
        with self.assertRaises(runtime.Conflict):
            self.ai().preflight(installed=True)

    def test_rejects_custom_caddy_and_serve_conflicts(self):
        (self.root / "etc/caddy/Caddyfile").write_text("example.com { respond ok }\n")
        with self.assertRaises(runtime.Conflict):
            self.ai().preflight()
        (self.root / "etc/caddy/Caddyfile").unlink()
        self.native.serve = '{"443":"http://127.0.0.1:9000"}'
        with self.assertRaises(runtime.Conflict):
            self.ai().converge()

    def test_adopts_exact_package_caddyfile(self):
        path = self.root / "etc/caddy/Caddyfile"
        path.write_text(self.generated["packageCaddy"])
        self.assertEqual(self.ai().caddy_main(), self.generated["caddyMain"])


if __name__ == "__main__":
    unittest.main()
