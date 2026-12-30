#!/usr/bin/env python3
"""Fail if the declared version disagrees across profiles.json, CHANGELOG and README."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.compile(r"(\d+\.\d+\.\d+)")


def fail(message):
    print(f"version mismatch: {message}", file=sys.stderr)
    return 1


def main():
    declared = json.loads((ROOT / "system/profiles/profiles.json").read_text())["version"]

    changelog = (ROOT / "CHANGELOG.md").read_text()
    match = re.search(r"^##\s+v?(\d+\.\d+\.\d+)", changelog, re.MULTILINE)
    if not match:
        return fail("CHANGELOG.md has no version heading")
    if match.group(1) != declared:
        return fail(f"CHANGELOG top is {match.group(1)}, profiles.json says {declared}")

    readme = (ROOT / "README.md").read_text()
    marker = "badge/version-"
    if marker not in readme:
        return fail("README.md version badge not found")
    match = VERSION.search(readme.split(marker, 1)[1])
    if not match:
        return fail("README.md version badge is not a x.y.z string")
    if match.group(1) != declared:
        return fail(f"README badge is {match.group(1)}, profiles.json says {declared}")

    print(f"version ok: {declared}")
    return 0


if __name__ == "__main__":
    sys.exit(main())