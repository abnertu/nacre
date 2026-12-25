"""The core manifest that platforms/arch/core/default.nix generates."""

from __future__ import annotations

from typing import TypedDict

from engine.schema import Resources


class Block(TypedDict):
    path: str
    name: str
    text: str
    action: str
    create: bool


class Repository(TypedDict):
    name: str
    path: str
    text: str
    source: str
    include: str


class Restart(TypedDict):
    action: str
    unit: str


class FileCapability(TypedDict):
    path: str
    capability: str
    package: str


class Extension(TypedDict):
    """A feature or machine adapter, as its last deployment ran it."""

    name: str
    adapter: str
    manifest: str
    python: str
    # Whether the adapter has a purge phase that withdraws its state.
    purge: bool


class SystemUser(TypedDict):
    """A system account that systemd-sysusers creates."""

    name: str
    group: str
    description: str
    home: str


class AurEntry(TypedDict):
    """The aur.lock entry of a declared AUR package, with its hold state."""

    base: str
    commit: str
    version: str
    maintainer: str | None
    hold: bool


class CoreManifest(Resources):
    user: str
    repository: Repository | None
    packages: list[str]
    # Packages that arch-switch builds from a rendered PKGBUILD.
    patched: list[str]
    aurLock: dict[str, AurEntry]
    blocks: list[Block]
    initramfsImages: list[str]
    groups: list[str]
    restarts: list[Restart]
    kernelModules: list[str]
    grubKernelParams: list[str]
    sysctl: dict[str, str]
    sysctlModules: dict[str, str]
    fileCapabilities: list[FileCapability]
    extensions: list[Extension]
    systemUsers: list[SystemUser]
    systemGroups: list[str]


class CoreRequest(CoreManifest, total=False):
    """The manifest, plus the record that `arch-switch --forget` drops."""

    forget: str
