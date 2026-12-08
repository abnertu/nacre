"""Build the self-contained install.sh release asset from tagged sources."""

import argparse
import base64
import io
import json
import subprocess
import zipfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
MARKER = "iso_payload=''"
# The flake of Nacre (lib/cli/nacre/nacre/releases.py URL).
SOURCE = "github:abnertu/nacre"


def build(output: Path, ref: str, machine_input: str) -> None:
    shell = (SCRIPTS / "install.sh").read_text()
    if shell.count(MARKER) != 1:
        raise ValueError("install.sh must contain one ISO payload marker")
    contents = io.BytesIO()
    with zipfile.ZipFile(contents, mode="w") as archive:
        for name, path in (
            ("__main__.py", SCRIPTS / "install_iso.py"),
            ("iso_bootstrap.py", SCRIPTS / "iso_bootstrap.py"),
            ("hardware.py", SCRIPTS.parent / "lib/cli/nacre/nacre/hardware.py"),
            ("mirrors.py", SCRIPTS.parent / "lib/cli/nacre/nacre/mirrors.py"),
            ("rules.py", SCRIPTS.parent / "lib/cli/nacre/nacre/rules.py"),
            ("installed.sh", SCRIPTS / "install.sh"),
        ):
            archive.writestr(zipfile.ZipInfo(name), path.read_bytes())
        archive.writestr(
            zipfile.ZipInfo("release.json"),
            json.dumps({"flake": ref, "machineInput": machine_input}),
        )
    payload = base64.b64encode(contents.getvalue()).decode("ascii")
    output.write_text(shell.replace(MARKER, f"iso_payload='{payload}'"))
    output.chmod(0o755)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ref", help="core reference to embed in a test asset")
    args = parser.parse_args()
    ref: str | None = args.ref
    machine_input = ref
    if ref is None:
        commit = subprocess.check_output(
            ["git", "-C", SCRIPTS.parent, "rev-parse", "HEAD"], text=True
        ).strip()
        ref = f"{SOURCE}/{commit}"
        version = (SCRIPTS.parent / "VERSION").read_text().strip()
        machine_input = f"{SOURCE}/v{version}"
    output: Path = args.output
    build(output, ref, machine_input or ref)


if __name__ == "__main__":
    main()
