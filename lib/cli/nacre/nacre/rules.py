"""Rules that the CLI and the ISO bootstrap share.

The ISO bundle carries this module without the package, so it imports only
the standard library.
"""

from __future__ import annotations

import datetime
import re

# A user or host name that useradd and hostnamectl both accept.
NAME = re.compile(r"[a-z][a-z0-9_-]{0,31}")
# The literal `arch.snapshot` line of configuration.nix. A date update keeps
# the rest of the line, such as a trailing comment.
SNAPSHOT = re.compile(r'^(\s*arch\.snapshot\s*=\s*")(\d{4}-\d{2}-\d{2})(";)', re.M)


def valid_date(text: str) -> bool:
    """Whether `text` is a calendar date in the form YYYY-MM-DD."""
    try:
        return datetime.date.fromisoformat(text).isoformat() == text
    except ValueError:
        return False


def newest_snapshot() -> str:
    """Yesterday in UTC: the newest date that the Arch Linux Archive has completed."""
    return (
        datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=1)
    ).isoformat()
