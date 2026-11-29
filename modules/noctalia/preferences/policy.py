"""Parse, filter and merge Noctalia preference documents."""

import re
import sys
from pathlib import Path
from typing import Any, cast

from nix_adapter import dump_toml, parse_toml

# A parsed TOML document.
Settings = dict[str, Any]

# Capture only reviewed sections. Within them, declared values own individual keys.
SECTIONS = frozenset(
    {
        "theme",
        "wallpaper",
        "bar",
        "widget",
        "dock",
        "desktop",
        "desktop_widgets",
        "shell",
        "osd",
        "notification",
        "audio",
        "brightness",
        "battery",
        "control_center",
        "accessibility",
        "night_light",
    }
)
REVIEW = re.compile(
    r"password|secret|token|credential|account|command|exec|script|hook|action|keybind|url",
    re.IGNORECASE,
)


def require(ok: object, message: str) -> None:
    if not ok:
        raise RuntimeError(message)


def encode(data: Settings) -> bytes:
    return dump_toml(data).encode()


def parse(raw: bytes | str) -> Settings:
    return parse_toml(raw)


def needs_review(value: object) -> bool:
    if isinstance(value, dict):
        return any(
            (REVIEW.search(str(key)) and bool(item)) or needs_review(item)
            for key, item in cast("dict[object, object]", value).items()
        )
    if isinstance(value, list):
        return any(needs_review(item) for item in cast("list[object]", value))
    return False


def without_review_keys(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: without_review_keys(item)
            for key, item in cast(Settings, value).items()
            if not REVIEW.search(key)
        }
    if isinstance(value, list):
        return [without_review_keys(item) for item in cast(list[object], value)]
    return value


def select(data: Settings) -> tuple[Settings, list[str]]:
    selected = {
        key: without_review_keys(value)
        for key, value in data.items()
        if key in SECTIONS and not needs_review(value)
    }
    return selected, sorted(set(data) - set(selected))


def merge(base: Settings, override: Settings) -> Settings:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = merge(result[key], cast(Settings, value))
        else:
            result[key] = value
    return result


def validated(raw: bytes) -> Settings:
    try:
        document = parse(raw)
    except (ValueError, UnicodeError):
        raise RuntimeError("Malformed Noctalia preferences") from None
    eligible, excluded = select(document)
    require(
        not excluded and eligible == document,
        "Noctalia preferences contain unreviewed sections or keys",
    )
    return document


def difference(base: Settings, desired: Settings) -> Settings:
    """Return the values that overlay a base with the declared changes."""
    changed: Settings = {}
    for key, value in desired.items():
        previous = base.get(key)
        if isinstance(value, dict) and isinstance(previous, dict):
            nested = difference(cast(Settings, previous), cast(Settings, value))
            if nested:
                changed[key] = nested
        elif key not in base or value != previous:
            changed[key] = value
    return changed


def without_conflicts(overrides: Settings, wanted: Settings) -> Settings:
    """Drop conflicting declared keys and preserve other GUI preferences."""
    result = dict(overrides)
    for key in overrides.keys() & wanted.keys():
        old, new = overrides[key], wanted[key]
        if isinstance(old, dict) and isinstance(new, dict):
            remaining = without_conflicts(cast(Settings, old), cast(Settings, new))
            if not remaining and old:
                del result[key]
            else:
                result[key] = remaining
        elif old != new:
            del result[key]
    return result


def main() -> int:
    defaults, output, *overlays = map(Path, sys.argv[1:])
    try:
        wanted = validated(defaults.read_bytes())
        for overlay in overlays:
            wanted = merge(wanted, validated(overlay.read_bytes()))
        output.write_bytes(encode(wanted))
    except RuntimeError as error:
        print(str(error), file=sys.stderr)
        return 1
    except (OSError, ValueError, TypeError):
        print("Could not generate Noctalia preferences", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
