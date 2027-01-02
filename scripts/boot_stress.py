#!/usr/bin/env python3
"""Run repeated first-attempt CROW boots and report reliability.

This harness intentionally uses a single boot attempt per run. A pass means the
QA boot reached the CROW shell and all checks passed without falling back to a
second attempt. Logs and a JSON report are written under the output directory
(ignored by git by default); the script exits nonzero if any first attempt fails.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.agents.qa import QAAgent
from agents.evidence import EvidenceLog
from agents.models import Task
from agents.repo import Repository


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="SAMCROS repository root")
    parser.add_argument("--runs", type=int, default=10, help="number of first-attempt boots")
    parser.add_argument(
        "--out",
        default=None,
        help="output directory (default: agents/state/boot-stress/<timestamp>)",
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be >= 1")

    repo_root = Path(args.repo).resolve()
    if not (repo_root / "build" / "samcros-genesis-v0.5.iso").is_file():
        print(f"error: known-good ISO not found at {repo_root / 'build/samcros-genesis-v0.5.iso'}", file=sys.stderr)
        return 2

    if args.out:
        out_dir = Path(args.out).resolve()
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out_dir = repo_root / "agents" / "state" / "boot-stress" / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    repo = Repository(repo_root)
    results: list[dict] = []
    for run in range(1, args.runs + 1):
        run_dir = out_dir / f"run-{run:02d}"
        run_dir.mkdir(parents=True, exist_ok=True)
        log = EvidenceLog(run_dir / "evidence")
        agent = QAAgent(repo, log, run_dir)
        task = Task(
            id=f"stress-{run}",
            goal="boot CROW",
            agent="qa",
            depth=1,
            parent_id="root",
            input={"boot": True, "boot_attempts": 1},
        )
        info = agent._boot_attempts(task, 1)
        passed = bool(info.get("checks")) and all(check.passed for check in info["checks"])
        result = {
            "run": run,
            "passed": passed,
            "passed_attempt": info.get("passed_attempt"),
            "attempt_count": info.get("attempt_count"),
            "log": info.get("log"),
            "sha256": info.get("sha256"),
            "checks": [
                {"name": check.name, "passed": check.passed, "detail": check.detail}
                for check in info.get("checks", [])
            ],
            "findings": [finding.to_dict() for finding in info.get("findings", [])],
        }
        results.append(result)
        status = "PASS" if passed else "FAIL"
        print(f"run {run}/{args.runs}: {status} attempt={info.get('passed_attempt')} log={info.get('log')}")
        if not passed:
            for finding in info.get("findings", []):
                print(f"  {finding.severity}: {finding.title}: {finding.detail}")

    report = {
        "repo": str(repo_root),
        "runs": args.runs,
        "first_attempt_passes": sum(1 for result in results if result["passed"]),
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "results": results,
    }
    report_path = out_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"first-attempt passes: {report['first_attempt_passes']}/{args.runs}")
    print(f"report: {report_path}")
    return 0 if report["first_attempt_passes"] == args.runs else 1


if __name__ == "__main__":
    raise SystemExit(main())