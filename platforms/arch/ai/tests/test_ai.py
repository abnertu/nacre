# pyright: standard
"""Run the engine on the AI group that Nix generates.

The rules of a group have their own tests in ../../engine/tests. These cases
check what the AI group declares: `test_ai.py ENGINE GROUP CHANGED
WITHOUT_PROXY UNDECLARED PACKAGE_CADDYFILE`.
"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

ENGINE, PROXY, CHANGED, ROUTER, UNDECLARED, PACKAGE = map(Path, sys.argv[1:7])
del sys.argv[1:]
sys.path[:0] = [str(ENGINE.parent), str(ENGINE / "tests")]

from fakes import Machine  # noqa: E402

GROUP, OTHER, ROUTER_ONLY, EMPTY = (
    json.loads(path.read_text()) for path in (PROXY, CHANGED, ROUTER, UNDECLARED)
)
SITE = "caddy/conf.d/nix-config-llama.caddy"
ROUTE = {443: "http://127.0.0.1:11435"}
# What `nacre plan` lists for each change of the declaration.
INSTALL = [
    "+ /etc/llama-swap/config.yaml",
    "+ /etc/systemd/system/llama-swap.service",
    f"+ /etc/{SITE}",
    "~ /etc/caddy/Caddyfile (adopt, save original)",
    "+ enable and start llama-swap.service",
    "~ enable caddy.service",
    "~ start caddy.service",
    "+ Tailscale Serve route on port 443",
]
PROXY_WITHDRAWAL = [
    "~ withdraw the Tailscale Serve route on port 443",
    "~ disable caddy.service, as before Nacre",
    "~ stop caddy.service, as before Nacre",
    f"~ /etc/{SITE} (withdrawn, remove)",
    f"~ /etc/caddy/Caddyfile (restore original from {date.today()})",
]
WITHDRAWAL = [
    *PROXY_WITHDRAWAL,
    "~ /etc/llama-swap/config.yaml (withdrawn, remove)",
    "~ /etc/systemd/system/llama-swap.service (withdrawn, stop, disable and remove)",
]
CHANGE = [
    "~ /etc/llama-swap/config.yaml (content differs)",
    "~ restart llama-swap.service (triggers changed)",
    "~ withdraw the Tailscale Serve route on port 443",
    "+ Tailscale Serve route on port 8443",
]


class AITests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.machine = Machine(
            root,
            GROUP,
            {
                "llama-swap.service": ["/etc/llama-swap/config.yaml"],
                "caddy.service": ["/etc/caddy/Caddyfile", f"/etc/{SITE}"],
            },
        )
        self.host = self.machine.host
        (root / "etc/caddy").mkdir()
        (root / "etc/caddy/Caddyfile").write_text(PACKAGE.read_text())
        self.host.systemctl("daemon-reload")

    def plan(self, manifest):
        return [
            f"{change.kind} {change.text}"
            for change in self.machine.adapter(manifest).plan()
            if change.kind != "="
        ]

    def assert_deploys(self, manifest, planned):
        """The plan lists `planned`, and nothing is left to do afterwards."""
        self.assertEqual(sorted(self.plan(manifest)), sorted(planned))
        self.machine.deploy(manifest)
        self.assertEqual(self.plan(manifest), [])
        settled = self.machine.native_state()
        self.host.calls.clear()
        self.machine.deploy(manifest)
        self.assertEqual(self.machine.native_state(), settled)
        self.assertFalse(
            [
                call
                for call in self.host.calls
                if call[1:2] in (("restart",), ("reload",), ("start",), ("enable",))
            ]
        )

    def test_group_converges_as_planned_and_goes_away_as_planned(self):
        before = self.machine.native_state()
        self.assert_deploys(GROUP, INSTALL)
        state = self.machine.native_state()
        self.assertEqual(state["enabled"], {"llama-swap.service", "caddy.service"})
        self.assertEqual(set(state["running"]), state["enabled"])
        self.assertEqual(state["serve"], ROUTE)
        checked = [call[-1] for call in self.host.calls if call[0] == "curl"]
        self.assertEqual(
            checked,
            ["http://127.0.0.1:11434/v1/models", "http://127.0.0.1:11435/v1/models"],
        )
        self.assert_deploys(EMPTY, WITHDRAWAL)
        self.assertEqual(self.machine.native_state(), before)
        # The prepared assets stay, so the group can come back.
        self.assertTrue(self.machine.adapter(GROUP).preflight())

    def test_uninstall_returns_the_host_to_its_state_before_nacre(self):
        before = self.machine.native_state()
        self.machine.deploy(GROUP)
        self.host.calls.clear()
        self.machine.uninstall(GROUP)
        self.assertEqual(self.machine.native_state(), before)
        changes = [c for c in self.host.calls if c[-1] == "off" or "disable" in c]
        self.assertEqual(changes[0][0], "tailscale")

    def test_withdrawn_proxy_keeps_the_router(self):
        self.machine.deploy(GROUP)
        self.assert_deploys(ROUTER_ONLY, PROXY_WITHDRAWAL)
        state = self.machine.native_state()
        self.assertEqual(set(state["running"]), {"llama-swap.service"})
        self.assertEqual(state["serve"], {})
        self.assertEqual(state["files"]["caddy/Caddyfile"], PACKAGE.read_text())
        self.assertNotIn(SITE, state["files"])

    def test_caddy_that_ran_before_nacre_keeps_running_without_the_site(self):
        self.host.systemctl("enable", "caddy.service")
        self.host.systemctl("start", "caddy.service")
        before = self.machine.native_state()
        self.machine.deploy(GROUP)
        self.assert_files_loaded()
        self.machine.deploy(EMPTY)
        self.assertEqual(self.machine.native_state(), before)

    def assert_files_loaded(self):
        """Each service runs with the files that are on the disk now."""
        for name, (_, *files) in self.host.running.items():
            self.assertEqual(files, self.host.files(name), name)

    def test_changed_policy_reaches_the_running_services(self):
        self.machine.deploy(GROUP)
        self.assert_deploys(OTHER, CHANGE)
        self.assert_files_loaded()
        self.assertEqual(self.host.serve, {8443: "http://127.0.0.1:11435"})


if __name__ == "__main__":
    unittest.main()
