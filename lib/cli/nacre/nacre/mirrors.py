"""Read the mirrors of a pacman mirrorlist that `arch.mirrors` accepts.

The ISO bootstrap bundles this module next to hardware.py, so the bootstrap
cache servers and the first machine's `arch.mirrors` come from one parser.
"""

import re
from pathlib import Path

# A pacman `Server` line whose URL `arch.mirrors` accepts. The character set
# keeps the URL a literal Nix string: no quote, backslash or `${`.
MIRROR = re.compile(r"\s*Server\s*=\s*(https://[A-Za-z0-9._~:/?#@!&'()*+,;=%$-]+)\s*")
# The Arch Linux Archive and its official mirror serve one date;
# `arch.snapshot` adds them itself.
ARCHIVE_HOSTS = (
    "https://archive.archlinux.org/",
    "https://umea.archive.pkgbuild.com/",
)


def live_mirrors(mirrorlist: Path, limit: int = 5) -> list[str]:
    """The first `limit` https mirrors of a mirrorlist that `arch.mirrors` accepts."""
    try:
        lines = mirrorlist.read_text().splitlines()
    except FileNotFoundError:
        return []
    found = [match[1] for line in lines if (match := MIRROR.fullmatch(line))]
    return [
        url
        for url in found
        if "$repo" in url
        and "$arch" in url
        and not url.lower().startswith(ARCHIVE_HOSTS)
    ][:limit]
