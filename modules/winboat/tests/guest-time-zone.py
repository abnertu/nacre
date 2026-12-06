# pyright: standard
"""Exercise the answer writer on synthetic Windows setup files."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

UNATTEND = "urn:schemas-microsoft-com:unattend"
ANSWER = f"""<unattend xmlns="{UNATTEND}">
  <settings pass="specialize">
    <component name="Microsoft-Windows-Shell-Setup">
      <TimeZone>Pacific Standard Time</TimeZone>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-Shell-Setup">
      <TimeZone>Central Standard Time</TimeZone>
    </component>
    <component name="Microsoft-Windows-International-Core">
      <UserLocale>en-US</UserLocale>
      <InputLocale>en-US</InputLocale>
      <UILanguage>en-US</UILanguage>
    </component>
  </settings>
</unattend>"""


def render_answer(script, answer, template, selected):
    answer.write_text(template)
    subprocess.run(
        [
            "bash",
            "-c",
            'source "$1"; getLanguage() { printf en-US; }; updateLocaleXML "$2" English',
            "winboat-answer-test",
            script,
            str(answer),
        ],
        env={**os.environ, "NACRE_WINBOAT_TIME_ZONE": selected},
        check=True,
    )
    return ET.parse(answer).getroot()


def main():
    script, windows_zones = sys.argv[1:]
    zones = json.loads(Path(windows_zones).read_text())
    cases = [
        ("Asia/Taipei", "Taipei Standard Time"),
        ("America/New_York", "Eastern Standard Time"),
        ("UTC", "UTC"),
        ("Asia/Kolkata", "India Standard Time"),
        ("Unmapped/Example", None),
    ]
    with tempfile.TemporaryDirectory() as work:
        answer = Path(work) / "unattend.xml"
        for host_zone, windows_zone in cases:
            selected = zones.get(host_zone, "")
            assert selected == (windows_zone or ""), host_zone
            root = render_answer(script, answer, ANSWER, selected)
            variants = [
                item.text for item in root.findall(f".//{{{UNATTEND}}}TimeZone")
            ]
            expected = (
                [windows_zone, windows_zone]
                if windows_zone
                else ["Pacific Standard Time", "Central Standard Time"]
            )
            assert variants == expected, (host_zone, variants)
            for setting in ("UserLocale", "InputLocale", "UILanguage"):
                assert root.findtext(f".//{{{UNATTEND}}}{setting}") == "en-US"

        template = ANSWER.replace("<TimeZone>Central Standard Time</TimeZone>", "")
        root = render_answer(script, answer, template, zones["Asia/Taipei"])
        oobe = root.find(f"./{{{UNATTEND}}}settings[@pass='oobeSystem']")
        assert oobe is not None
        assert oobe.findtext(f".//{{{UNATTEND}}}TimeZone") == "Taipei Standard Time"


if __name__ == "__main__":
    main()
