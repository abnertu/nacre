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
    # sha256 of each unmanaged content that the entry may replace without `adopt`.
    replaces: list[str]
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


class Selector(TypedDict):
    """The symlink that a completed preparation leaves."""

    path: str
    target: str


class AssetFile(TypedDict):
    """A prepared file, with its exact text when Nix knows it."""

    path: str
    text: str | None


class StampedFile(TypedDict):
    """A prepared file whose receipt holds `lines` and the file's fingerprint."""

    path: str
    receipt: str
    lines: list[str]


class Assets(TypedDict):
    """What an operator prepares and Nacre only verifies."""

    selector: Selector
    files: list[AssetFile]
    stamped: list[StampedFile]


class Check(TypedDict):
    """An address that answers while the units run."""

    name: str
    url: str


class Route(TypedDict):
    """A Tailscale Serve route from a tailnet HTTPS port to a local address."""

    port: int
    target: str


class Group(Resources):
    """Resources that become ready, converge and go away together."""

    group: str
    label: str
    assets: Assets | None
    checks: list[Check]
    serve: list[Route]


class GroupRequest(Group, total=False):
    """The group, plus the record that `arch-switch --forget` drops."""

    forget: str
