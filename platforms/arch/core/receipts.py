"""The names that mark a Nacre host and the record kinds of core."""

from __future__ import annotations

# The file of the settings block; core/default.nix nixBlock.path names it too.
NIX_CONF = "/etc/nix/nix.conf"
# Written into the nix.conf settings block: a host with the block but without
# this line was deployed by a Nacre version without receipts.
RECEIPT_LINE = "# nix-config receipts 1"
# Written by install.sh into the block of a host that no deployment has
# touched yet. Unlike RECEIPT_LINE, it does not mean lost receipts.
INSTALL_LINE = "# nix-config install 1"
# Record kinds of the core adapter, which `nacre forget` routes here.
KINDS = (
    "file",
    "repository",
    "group",
    "capability",
    "sysctl",
    "module",
    "extension",
    "account",
    "system-group",
    "package",
    "dependency",
    "patchedpackage",
    "aurbuild",
    "unit",
)
GCROOTS = "/nix/var/nix/gcroots/nacre"
SYSCTL_DIRS = (
    "/etc/sysctl.d",
    "/run/sysctl.d",
    "/usr/local/lib/sysctl.d",
    "/usr/lib/sysctl.d",
)
