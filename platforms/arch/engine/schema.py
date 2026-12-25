"""The resources that Nix declares and the engine converges."""

from __future__ import annotations

from typing import TypedDict


class EtcEntry(TypedDict):
    """One enabled environment.etc entry."""

    name: str
    path: str
    # Exactly one of text, source (a store file) and target (a symlink).
    text: str | None
    source: str | None
    target: str | None
    mode: str
    group: str
    adopt: bool
    # The unit whose file this is: a whole unit, or a drop-in when `dropin`.
    unit: str | None
    dropin: bool
    restartIfChanged: bool


class UnitEntry(TypedDict):
    """An enabled unit that is not a drop-in."""

    name: str
    package: str | None
    # Enable and keep active: packaged units, and authored units that a target wants.
    start: bool
    # sha256 of restartTriggers, or None without triggers.
    triggers: str | None
    # sha256 of reloadTriggers, or None without them.
    reloads: str | None
    # False keeps the running unit through an upgrade of its package.
    restartIfChanged: bool


class Resources(TypedDict):
    """The files and units of one manifest."""

    etc: list[EtcEntry]
    units: list[UnitEntry]
