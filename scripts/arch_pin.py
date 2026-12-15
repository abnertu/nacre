"""The Arch Linux base that the Arch containers of the tests and CI use.

checks/arch.json locks an Arch Linux Archive date and an archlinux image
digest, so a test result changes only with the code or with this file.

  arch_pin.py image        print the locked image reference
  arch_pin.py snapshot     print the locked archive date
  arch_pin.py mirrorlist   print a pacman mirrorlist of the locked date
  arch_pin.py update       move the lock to yesterday and the image before it
"""

import datetime
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import TypedDict, cast

LOCK = Path(__file__).resolve().parent.parent / "checks" / "arch.json"
REPOSITORY = "docker.io/archlinux/archlinux"
TAGS = (
    "https://hub.docker.com/v2/repositories/archlinux/archlinux/tags"
    "?name=base-&ordering=last_updated&page_size=100"
)
# The Arch Linux Archive and its official mirror. pacman tries the next server
# when one fails, so either serves each archive date.
ARCHIVES = (
    "https://archive.archlinux.org/repos",
    "https://umea.archive.pkgbuild.com/repos",
)


class Lock(TypedDict):
    snapshot: str
    image: str
    # Serves the package files that it still has; the archive date serves the rest.
    mirror: str


class Tag(TypedDict):
    name: str
    digest: str


def load() -> Lock:
    lock = cast(Lock, json.loads(LOCK.read_text()))
    if set(lock) != set(Lock.__annotations__):
        raise SystemExit(f"{LOCK}: expected the keys {', '.join(Lock.__annotations__)}")
    datetime.date.fromisoformat(lock["snapshot"])
    return lock


def mirrorlist(lock: Lock) -> str:
    """The mirrorlist that `arch.snapshot` and `arch.mirrors` write for the lock."""
    date = lock["snapshot"].replace("-", "/")
    servers = "".join(
        f"Server = {archive}/{date}/$repo/os/$arch\n" for archive in ARCHIVES
    )
    return f"CacheServer = {lock['mirror']}\n{servers}"


def image_before(snapshot: datetime.date) -> str:
    """The newest image built before the archive date, by digest.

    An image of the same day can hold packages newer than the archive date.
    """
    with urllib.request.urlopen(TAGS, timeout=60) as response:
        tags = cast(list[Tag], json.load(response)["results"])
    for tag in tags:
        # base-YYYYMMDD.0.BUILD; base-devel and the moving tags do not match.
        match = re.fullmatch(r"base-(\d{8})\.\d+\.\d+", tag["name"])
        if match and datetime.datetime.strptime(match[1], "%Y%m%d").date() < snapshot:
            return f"{REPOSITORY}@{tag['digest']}"
    raise SystemExit("no archlinux image before the archive date")


def update() -> None:
    snapshot = datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=1)
    lock = load()
    lock.update(snapshot=snapshot.isoformat(), image=image_before(snapshot))
    LOCK.write_text(json.dumps(lock, indent=2) + "\n")


def main() -> None:
    match sys.argv[1:]:
        case ["image"]:
            print(load()["image"])
        case ["snapshot"]:
            print(load()["snapshot"])
        case ["mirrorlist"]:
            sys.stdout.write(mirrorlist(load()))
        case ["update"]:
            update()
        case _:
            raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
