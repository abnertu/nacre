"""Converge pacman repositories and the archive mirrorlist."""

from __future__ import annotations

from typing import cast

from etc import Etc
from nix_adapter import Conflict
from receipts import (
    file_key,
)
from schema import Repository

# The mirrorlist that a locked Arch Linux Archive date replaces.
MIRRORLIST = "/etc/pacman.d/mirrorlist"


class Repositories(Etc):
    def repository_server(self, *config: str) -> str | None:
        repository = self.desired["repository"]
        if repository is None:
            raise Conflict("no repository is declared")
        name = repository["name"]
        result = self.run("pacman-conf", *config, "--repo", name, "Server", check=False)
        return result.stdout.strip() if result.returncode == 0 else None

    def repositories(self) -> None:
        """The package sources, before a transaction: the mirrorlist and the repository."""
        self.converge_mirrorlist()
        repository = self.desired["repository"]
        if not repository:
            self.withdraw_repository()
            return
        self.record_state(
            f"repository:{repository['name']}",
            {
                "kind": "repository",
                "name": repository["name"],
                "path": repository["path"],
                "include": repository["include"],
            },
        )
        self.put(repository["path"], repository["text"])
        pacman = self.files.read("/etc/pacman.conf")
        if repository["include"] not in pacman.splitlines():
            self.put("/etc/pacman.conf", pacman + f"\n{repository['include']}\n")
        expected = self.repository_server("--config", repository["source"])
        if expected is None or self.repository_server() != expected:
            raise Conflict(
                f"managed [{repository['name']}] repository did not load as expected"
            )

    def converge_mirrorlist(self) -> None:
        """Write or withdraw the locked archive mirrorlist before any transaction."""
        entry = next((e for e in self.desired["etc"] if e["path"] == MIRRORLIST), None)
        record = self.records.get(file_key(MIRRORLIST.removeprefix("/etc/")))
        if entry is not None:
            self.write_entry(entry)
        elif record is not None:
            self.withdraw(record)

    def withdraw_repository(self) -> None:
        """Drop a repository that the manifest no longer declares."""
        for key in self.state_withdrawn("repository", set(), purge=True):
            record = self.state_records[key]
            self.purge_repository(cast(Repository, record))
            self.drop_state(key)

    def purge_repository(self, repository: Repository) -> None:
        """Drop the repository's Include, then its file."""
        # Drop the Include before its target: pacman cannot load a missing include.
        lines = self.files.read("/etc/pacman.conf").splitlines(keepends=True)
        kept = [line for line in lines if line.rstrip("\n") != repository["include"]]
        if kept != lines:
            self.files.write("/etc/pacman.conf", "".join(kept))
        self.remove(repository["path"])
