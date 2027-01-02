#!/usr/bin/env python3
"""Verify the SAMCROS evidence index, manifests, and file hashes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.evidence import verify_evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="agents/evidence", help="evidence root")
    args = parser.parse_args()
    report = verify_evidence(Path(args.root))
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())