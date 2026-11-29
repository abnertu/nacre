# pyright: standard
"""Parse each shipped profile with the native compositor, without a session."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify(sandbox, config, runtime, state, entry):
    result = subprocess.run(
        ["hyprland", "--verify-config", "--config", str(entry)],
        check=False,
        cwd=sandbox,
        env={
            "HOME": str(sandbox),
            "PATH": os.environ["PATH"],
            "XDG_CONFIG_HOME": str(sandbox),
            "XDG_RUNTIME_DIR": str(runtime),
            "HYPR_CONFIG_DIR": str(config),
            "HYPR_STATE_DIR": str(state),
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode:
        raise AssertionError(f"{entry.name}:\n{result.stdout}\n{result.stderr}")


def verify_profile(sandbox, config, runtime, category, profile):
    state = sandbox / "state"
    shutil.rmtree(state, ignore_errors=True)
    selected = state / "profiles/selected" / category
    selected.parent.mkdir(parents=True)
    selected.write_text(profile.stem)
    wrapper = config / "verify.lua"
    wrapper.write_text(
        f'dofile("{config}/hyprland.lua")\n'
        f'assert(require("hyprconf.profiles").loaded.{category} == "{profile.stem}", '
        '"selected profile did not load")\n'
    )
    verify(sandbox, config, runtime, state, wrapper)


def main():
    with tempfile.TemporaryDirectory(prefix="hypr-profiles-") as directory:
        sandbox = Path(directory)
        config = sandbox / "config"
        shutil.copytree(ROOT / "config", config)
        runtime = sandbox / "runtime"
        runtime.mkdir(mode=0o700)
        if sys.argv[1:] == ["default"]:
            verify(sandbox, config, runtime, sandbox / "state", config / "hyprland.lua")
            print("The default configuration passed native verification")
            return
        (sandbox / "hypr").mkdir()
        shutil.copyfile(
            ROOT / "tests/fixtures/noctalia.lua", sandbox / "hypr/noctalia.lua"
        )
        for category in ("animation", "monitor"):
            for profile in sorted((config / "profiles" / category).glob("*.lua")):
                verify_profile(sandbox, config, runtime, category, profile)
    print("All shipped profiles passed native configuration parsing")


if __name__ == "__main__":
    main()
