"""What core adds to the engine: host marks, managed blocks and native queries."""

from __future__ import annotations

import grub
from engine.etc import FileState
from engine.receipts import Receipt
from engine.schema import EtcEntry
from engine.units import Units
from nix_adapter import Change, Conflict
from receipts import INSTALL_LINE, NIX_CONF, RECEIPT_LINE
from schema import Block, CoreRequest

# The shell of every system account that Nacre declares.
NOLOGIN = "/usr/bin/nologin"
# The pacman configuration that a repository Include goes into.
PACMAN_CONF = "/etc/pacman.conf"


class CoreStore(Units[CoreRequest]):
    receipt_name = "core"
    # A host whose nix.conf block marks receipts but whose receipt is gone.
    lost_receipt = False

    def load_receipt(self) -> Receipt | None:
        loaded = super().load_receipt()
        if loaded is None:
            self.lost_receipt = RECEIPT_LINE in self.files.read(NIX_CONF).splitlines()
        return loaded

    def check_host(self) -> None:
        """Refuse a host that a Nacre version without receipts deployed."""
        if super().load_receipt() is not None:
            return
        lines = self.files.read(NIX_CONF).splitlines()
        if (
            "# BEGIN nix-config settings" in lines
            and RECEIPT_LINE not in lines
            and INSTALL_LINE not in lines
        ):
            raise Conflict(
                "this host was deployed by an older Nacre without receipts; "
                "run `nacre uninstall` with that version, then deploy this one"
            )

    def before_change(self, path: str) -> None:
        if path == grub.DROPIN:
            self.mark("grub")

    def nacre_created(self, entry: EtcEntry, current: FileState) -> bool:
        """Also a file identical to its declaration, on a lost-receipt host."""
        return super().nacre_created(entry, current) or (
            self.lost_receipt and current[0] == self.desired_content(entry)
        )

    def put(self, name: str, text: str, action: str | None = None) -> None:
        if self.files.matches(name, text):
            return
        self.mark(action)
        self.files.write(name, text)
        self.updates += 1
        print(f"updated {name}")

    def database(self, name: str) -> dict[str, list[str]]:
        """The entries of /etc/passwd or /etc/group in the target root, by name."""
        entries: dict[str, list[str]] = {}
        for line in self.files.read(f"/etc/{name}").splitlines():
            fields = line.split(":")
            if len(fields) >= 3 and fields[2].isdigit():
                entries[fields[0]] = fields
        return entries

    def nonempty(self, name: str) -> bool:
        path = self.files.path(name)
        return path.is_file() and path.stat().st_size > 0

    def package_installed(self, name: str) -> bool:
        return self.run("pacman", "-Q", name, check=False).returncode == 0

    def plan_files(self) -> list[Change]:
        """The managed file, managed block and repository changes."""
        d = self.desired
        changes = self.plan_etc()
        changes += [
            self.plan_file(block["path"], self.with_block(block))
            for block in d["blocks"]
        ]
        if repository := d["repository"]:
            changes.append(self.plan_file(repository["path"], repository["text"]))
            if repository["include"] not in self.files.read(PACMAN_CONF).splitlines():
                changes.append(Change("~", "/etc/pacman.conf (add repository Include)"))
        return changes

    @staticmethod
    def block_lines(name: str) -> tuple[str, str]:
        return f"# BEGIN nix-config {name}", f"# END nix-config {name}"

    def without_block(self, block: Block) -> str | None:
        """Return the file without its managed block, or None if it is absent."""
        path = self.files.path(block["path"])
        if not path.exists():
            if block["create"]:
                return None
            raise Conflict(f"required configuration is missing: {block['path']}")
        begin, end = self.block_lines(block["name"])
        kept: list[str] = []
        inside = False
        for line in self.files.read(block["path"]).splitlines(keepends=True):
            stripped = line.rstrip("\n")
            if stripped == begin:
                if inside:
                    raise Conflict(f"nested managed block in {block['path']}")
                inside = True
            elif stripped == end:
                if not inside:
                    raise Conflict(f"unmatched managed block end in {block['path']}")
                inside = False
            elif not inside:
                kept.append(line)
        if inside:
            raise Conflict(f"unterminated managed block in {block['path']}")
        return "".join(kept)

    def with_block(self, block: Block) -> str:
        begin, end = self.block_lines(block["name"])
        return (self.without_block(block) or "") + f"{begin}\n{block['text']}{end}\n"
