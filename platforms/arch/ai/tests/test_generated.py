# pyright: standard
"""Pass generated routing policy through the real pinned native router."""

import concurrent.futures
import configparser
import importlib.util
import json
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

MANIFEST = Path(sys.argv.pop(1))
BINARY = Path(sys.argv.pop(1))
FIXTURE = Path(sys.argv.pop(1))
EXPECTED = json.loads(Path(sys.argv.pop(1)).read_text())
SPEC = importlib.util.spec_from_file_location("router_fixture", FIXTURE)
assert SPEC is not None and SPEC.loader is not None
fixture = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fixture)


def text_of(manifest, path):
    """The content of the file `path` in a generated group."""
    return next(entry["text"] for entry in manifest["etc"] if entry["path"] == path)


def running(pid):
    try:
        state = Path(f"/proc/{pid}/stat").read_text().split(") ", 1)[1]
    except FileNotFoundError:
        return False
    return state.split()[0] != "Z"


class GeneratedRoutingTests(unittest.TestCase):
    def test_generated_startup_command_enforces_fixture_policy(self):
        manifest = json.loads(MANIFEST.read_text())
        unit = configparser.RawConfigParser()
        unit.read_string(text_of(manifest, "/etc/systemd/system/llama-swap.service"))
        command = shlex.split(unit["Service"]["ExecStartPre"])
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            hierarchy = root / "sys/fs/cgroup"
            group = hierarchy / "system.slice/llama-swap.service"
            group.mkdir(parents=True)
            (root / "proc/self").mkdir(parents=True)
            (root / "proc/self/cgroup").write_text(
                "0::/system.slice/llama-swap.service\n"
            )
            for ancestor in (hierarchy, group.parent):
                (ancestor / "cgroup.controllers").write_text("dmem\n")
                (ancestor / "cgroup.subtree_control").write_text("dmem\n")
            region = "drm/0000:03:00.0/vram"
            (group / "dmem.current").write_text(f"{region} 0\n")
            (group / "dmem.max").write_text(f"{region} max\n")
            result = subprocess.run(
                [*command, "--root", str(root)], capture_output=True, text=True
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            # The independently declared fixture supplies 173 MiB, not a default.
            self.assertEqual(
                (group / "dmem.max").read_text(), f"{region} {173 * 1024**2}\n"
            )

    def test_router_proxy_and_model_servers_listen_only_on_this_host(self):
        manifest = json.loads(MANIFEST.read_text())
        router = text_of(manifest, "/etc/systemd/system/llama-swap.service")
        models = json.loads(text_of(manifest, "/etc/llama-swap/config.yaml"))["models"]
        site = text_of(manifest, "/etc/caddy/conf.d/nix-config-llama.caddy")
        self.assertGreater(len(models), 1)
        for model in models.values():
            self.assertEqual(re.findall(r"--host (\S+)", model["cmd"]), ["127.0.0.1"])

        self.assertEqual(re.findall(r"--listen (\S+):\d+", router), ["127.0.0.1"])
        self.assertEqual(re.findall(r"^\s*bind (.+)$", site, re.M), ["127.0.0.1"])

    def start_generated_router(self, manifest_path):
        harness = fixture.RouterIntegrationTests(methodName="runTest")
        harness.setUp()
        self.addCleanup(harness.doCleanups)
        manifest = json.loads(Path(manifest_path).read_text())
        config = json.loads(text_of(manifest, "/etc/llama-swap/config.yaml"))
        count = len(config["models"])
        config["startPort"] = fixture.unused_port_range(count)
        while config["startPort"] <= harness.router_port < config["startPort"] + count:
            config["startPort"] = fixture.unused_port_range(count)
        for model_id, model in config["models"].items():
            # Replace only the unavailable native inference binary. Retain its
            # generated arguments, aliases, filters and model concurrency policy.
            native = shlex.split(model["cmd"])
            model["cmd"] = (
                shlex.join(
                    [
                        sys.executable,
                        str(FIXTURE),
                        "--child",
                        "--child-model",
                        model_id,
                        "--request-file",
                        str(harness.root / f"{model_id}.requests.jsonl"),
                        "--child-port",
                    ]
                )
                + " ${PORT} "
                + shlex.join(native[1:]).replace("'${PORT}'", "${PORT}")
            )
        harness.config_path.write_text(json.dumps(config))
        harness.start_router(BINARY)
        return harness, config

    def test_aliases_share_backends_and_force_declared_sampling(self):
        harness, config = self.start_generated_router(MANIFEST)
        initial_pids = {}
        for model_id, model in config["models"].items():
            initial_pid = None
            for alias, expected in model["filters"]["setParamsByID"].items():
                response = fixture.post(
                    f"http://127.0.0.1:{harness.router_port}/v1/chat/completions",
                    {
                        "model": alias,
                        "messages": [{"role": "user", "content": "fixture"}],
                        "temperature": 1.111,
                        "top_k": 987,
                        "chat_template_kwargs": {"fixture_override": True},
                    },
                )
                harness.child_pids.add(response["pid"])
                if initial_pid is None:
                    initial_pid = response["pid"]
                    initial_pids[model_id] = initial_pid
                self.assertEqual(response["pid"], initial_pid)
                self.assertEqual(response["fixture_model"], model_id)
                for parameter, value in expected.items():
                    self.assertEqual(response["request"][parameter], value)
                if model_id == EXPECTED["baselineId"]:
                    arguments = response["native_arguments"]
                    self.assertEqual(arguments[arguments.index("--cache-ram") + 1], "0")
                    self.assertEqual(
                        int(arguments[arguments.index("--batch-size") + 1]),
                        EXPECTED["batch"],
                    )
                    self.assertEqual(
                        int(arguments[arguments.index("--ubatch-size") + 1]),
                        EXPECTED["microBatch"],
                    )
                    self.assertEqual(
                        int(arguments[arguments.index("--threads") + 1]), 3
                    )
                    self.assertEqual(
                        int(arguments[arguments.index("--threads-batch") + 1]), 5
                    )
        preserved = fixture.post(
            f"http://127.0.0.1:{harness.router_port}/v1/chat/completions",
            {
                "model": EXPECTED["baselineId"] + ":preserved-thinking",
                "messages": [{"role": "user", "content": "fixture"}],
            },
        )
        self.assertEqual(
            preserved["request"]["chat_template_kwargs"],
            {"enable_thinking": True, "preserve_thinking": True},
        )
        instruct = fixture.post(
            f"http://127.0.0.1:{harness.router_port}/v1/chat/completions",
            {
                "model": EXPECTED["baselineId"] + ":instruct",
                "messages": [{"role": "user", "content": "fixture"}],
                "temperature": 1.111,
                "chat_template_kwargs": {"enable_thinking": True},
            },
        )
        self.assertEqual(instruct["request"]["temperature"], 0.42)
        self.assertFalse(instruct["request"]["chat_template_kwargs"]["enable_thinking"])
        if EXPECTED["concurrent"]:
            models = list(config["models"])[:2]

            def delayed(model):
                return fixture.post(
                    f"http://127.0.0.1:{harness.router_port}/v1/completions",
                    {"model": model, "prompt": "fixture", "fixture_delay": 0.5},
                )

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(delayed, models))
            for model, response in zip(models, responses, strict=True):
                self.assertEqual(response["pid"], initial_pids[model])
            self.assertLess(
                max(r["started"] for r in responses), min(r["ended"] for r in responses)
            )

    def test_declared_split_model_reaches_the_router_and_the_preparation(self):
        harness, _ = self.start_generated_router(EXPECTED["declaredManifest"])
        response = fixture.post(
            f"http://127.0.0.1:{harness.router_port}/v1/chat/completions",
            {
                "model": "synthetic:Q4",
                "messages": [{"role": "user", "content": "fixture"}],
            },
        )
        harness.child_pids.add(response["pid"])
        arguments = response["native_arguments"]
        directory = "/var/lib/llama/models/synthetic/Q4"
        self.assertEqual(
            arguments[arguments.index("--model") + 1],
            f"{directory}/synthetic-00001-of-00002.gguf",
        )
        prepared = json.loads(Path(EXPECTED["declaredPrepare"]).read_text())
        self.assertEqual(
            {file["path"]: file["sha256"] for file in prepared["models"]},
            {
                f"{directory}/synthetic-00001-of-00002.gguf": "b" * 64,
                f"{directory}/synthetic-00002-of-00002.gguf": "c" * 64,
            },
        )

    def test_idle_backend_stops_and_the_next_request_starts_it(self):
        harness, _ = self.start_generated_router(EXPECTED["declaredManifest"])

        def request():
            response = fixture.post(
                f"http://127.0.0.1:{harness.router_port}/v1/chat/completions",
                {
                    "model": "synthetic:Q4",
                    "messages": [{"role": "user", "content": "fixture"}],
                },
            )
            harness.child_pids.add(response["pid"])
            return response

        first = request()
        arguments = first["native_arguments"]
        self.assertEqual(arguments[arguments.index("--cache-ram") + 1], "173")
        self.assertEqual(arguments[arguments.index("--spec-type") + 1], "draft-mtp")
        self.assertEqual(arguments[arguments.index("--spec-draft-n-max") + 1], "3")
        deadline = time.monotonic() + 15
        while running(first["pid"]) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertFalse(running(first["pid"]))
        self.assertNotEqual(request()["pid"], first["pid"])

    def test_exclusive_routes_release_backends_and_use_target_presets(self):
        harness, _ = self.start_generated_router(EXPECTED["exclusiveManifest"])

        def request(model):
            response = fixture.post(
                f"http://127.0.0.1:{harness.router_port}/v1/chat/completions",
                {"model": model, "messages": [{"role": "user", "content": "fixture"}]},
            )
            harness.child_pids.add(response["pid"])
            return response

        first = request(EXPECTED["exclusiveDefaultId"])
        second = request(EXPECTED["exclusiveTargetId"] + ":thinking-general")
        self.assertFalse(running(first["pid"]))
        self.assertEqual(second["fixture_model"], EXPECTED["exclusiveTargetId"])
        # The target has no prediction layers, so its command must not draft.
        self.assertNotIn("--spec-type", second["native_arguments"])
        # The selected older model has no thinking template. The default
        # model's preset must not inject an unsupported mode into its request.
        self.assertNotIn("chat_template_kwargs", second["request"])
        restarted = request(EXPECTED["exclusiveDefaultId"])
        self.assertFalse(running(second["pid"]))
        self.assertNotEqual(first["pid"], restarted["pid"])


if __name__ == "__main__":
    unittest.main()
