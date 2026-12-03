"""Render the local report using Firefox headless and an isolated workspace profile."""

import json
import subprocess
import tempfile
from html.parser import HTMLParser
from pathlib import Path


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []
        self.links = []
        self.tables = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "img":
            self.images.append(attrs["src"])
        if tag == "a":
            self.links.append(attrs["href"])
        if tag == "table":
            self.tables += 1


def main():
    root = Path("/home/sgwon/MD/analysis_code/IBD")
    report = Path("/home/sgwon/MD/results/ibd/gui/S08/day4_export/report.html")
    parser = Document()
    parser.feed(report.read_text())
    assert len(parser.images) == 8 and parser.tables == 4
    assert all((report.parent / path).is_file() for path in parser.images + parser.links)
    # Use a visible workspace directory; the system Firefox could not access a /tmp profile.
    parent = root / "cache/S08"
    parent.mkdir(parents=True, exist_ok=True)
    profile = Path(tempfile.mkdtemp(prefix="browser-profile-", dir=parent))
    command = [
        "firefox",
        "--headless",
        "--no-remote",
        "--profile",
        str(profile),
        "--screenshot",
        str(root / "docs/validation/S08_firefox_report.png"),
        "--window-size",
        "1450,1100",
        report.as_uri(),
    ]
    evidence = {
        "command": command,
        "platform": "headless",
        "engine": "Firefox",
        "images": len(parser.images),
        "tables": parser.tables,
        "links_verified": len(parser.links),
        "isolated_profile": str(profile),
    }
    with (root / "docs/validation/S08_firefox_report.log").open("w") as log:
        result = subprocess.run(command, stdout=log, stderr=log, timeout=50)
    evidence["exit_code"] = result.returncode
    assert result.returncode == 0
    assert (root / "docs/validation/S08_firefox_report.png").is_file()
    evidence["status"] = "pass"
    (root / "docs/validation/S08_firefox_report.json").write_text(json.dumps(evidence, indent=2))
    print(json.dumps(evidence))


if __name__ == "__main__":
    main()
