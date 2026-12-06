"""Build WinBoat's host-to-Windows time zone map from CLDR and IANA links."""

import json
import sys
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree


def main() -> None:
    cldr, iana, output = map(Path, sys.argv[1:])
    links: dict[str, str] = {}
    for line in iana.read_text().splitlines():
        if line.startswith("L "):
            _, target, alias = line.split()
            links[alias] = target

    zones: dict[str, str] = {}
    for row in ElementTree.parse(cldr).iter("mapZone"):
        for zone in row.attrib["type"].split():
            zones[zone] = row.attrib["other"]

    # Some IANA links join territories with different Windows identifiers.
    # Keep CLDR's explicit entries and infer only unambiguous zones.
    candidates: defaultdict[str, set[str]] = defaultdict(set)
    for zone, windows_zone in zones.items():
        candidates[links.get(zone, zone)].add(windows_zone)
    for zone, matches in candidates.items():
        if len(matches) == 1:
            zones.setdefault(zone, next(iter(matches)))
    for alias, target in links.items():
        if target in zones:
            zones.setdefault(alias, zones[target])

    output.write_text(json.dumps(zones, sort_keys=True))


if __name__ == "__main__":
    main()
