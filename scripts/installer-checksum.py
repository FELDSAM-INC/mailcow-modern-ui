#!/usr/bin/env python3
"""Print the SHA-256 of install.sh, or write it into the documents that quote it.

The installation guide, the README, the release notes and the project site tell readers
to check the downloaded installer against this value. Run with --write after changing install.sh,
which includes setting its RELEASE for a new version.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
QUOTED = re.compile(r"\b[0-9a-f]{64}\b(?=  install-modern-ui\.sh)")


def main():
    digest = hashlib.sha256((SOURCE / "install.sh").read_bytes()).hexdigest()
    if sys.argv[1:] != ["--write"]:
        print(digest)
        return 0
    version = json.loads((SOURCE / "deploy/release.json").read_text())["version"]
    for document in ("README.md", "docs/installation.md", "docs/index.html", "docs/releases/" + version + ".md"):
        path = SOURCE / document
        text = path.read_text()
        updated, count = QUOTED.subn(digest, text)
        if not count:
            print(document + " quotes no installer checksum.", file=sys.stderr)
            return 1
        if updated != text:
            path.write_text(updated)
            print("Updated " + document)
    return 0


if __name__ == "__main__":
    sys.exit(main())
