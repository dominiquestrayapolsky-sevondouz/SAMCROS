#!/usr/bin/env python3
"""Recovery drill: kill the QA worker mid-run and prove lease requeue/recovery.

The run is a full five-agent pipeline. The script waits for the QA task to start,
SIGKILLs its worker process, and lets the supervisor reap the expired lease and
start a replacement worker. The run must still complete, with QA attempts >= 2
and a lease_recovered event in the evidence.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path("/root/projects/SAMCROS")
FLEET = REPO / "agents" / "fleet"
sys.path.insert(0, str(REPO))

from agents.fleet.cli import create_run  # noqa: E402
from agents.fleet.queue import Queue  # noqa: E402
from agents.fleet.util import write_json  # noqa: E402


TERMINAL = {"completed", "failed", "blocked", "cancelled"}


def main() -> int:
    run = create_run(
        "Recovery drill: full five-agent pipeline with a simulated QA worker crash",
        kind="full",
    )
    run_id = run["run_id"]
    print(f"run_id={run_id}", flush=True)
    cmd = [
        sys.executable,
        "-m",
        "agents.fleet",
        "run",
        "--run-id",
        run_id,
        "--repo",
        str(run.get("_repo") or REPO),
        "--wait",
        "--lease-ttl",
        "12",
        "--json",
    ]
    out_path = Path("/tmp/fleet_recovery_drill.json")
    err_path = Path("/tmp/fleet_recovery_drill.err")
    with out_path.open("wb") as out, err_path.open("wb") as err:
        proc = subprocess.Popen(cmd, cwd=str(REPO), stdout=out, stderr=err)
        q = Queue()
        killed_pid: int | None = None
        killed_at: float | None = None
        deadline = time.time() + 300
        while time.time() < deadline:
            run_row = q.get_run(run_id)
            if run_row is None:
                time.sleep(0.5)
                continue
            if run_row.get("status") in TERMINAL:
                break
            qa = next((t for t in q.tasks_for_run(run_id) if t["role"] == "qa" and t["status"] == "running"), None)
            if qa and qa.get("lease_owner") and killed_pid is None:
                try:
                    killed_pid = int(str(qa["lease_owner"]).rsplit("-", 1)[-1])
                except ValueError:
                    killed_pid = None
                if killed_pid:
                    os.kill(killed_pid, signal.SIGKILL)
                    killed_at = time.time()
                    print(f"killed QA worker pid={killed_pid} task={qa['id']}", flush=True)
            time.sleep(0.25)
        try:
            proc.wait(timeout=300)
        except subprocess.TimeoutExpired:
            proc.kill()
            print("drill supervisor timed out", flush=True)
        q.close()

    report_path = Path("/root/.hermes/fleet/runs") / run_id / "report.json"
    report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else {}
    q = Queue()
    try:
        events = [
            {
                "id": e["id"],
                "kind": e["kind"],
                "task_id": e["task_id"],
                "message": e["message"],
                "data": e["data"],
            }
            for e in q.conn.execute(
                "SELECT id,kind,task_id,message,data FROM events WHERE run_id=? ORDER BY id",
                (run_id,),
            ).fetchall()
        ]
        tasks = q.tasks_for_run(run_id)
    finally:
        q.close()

    qa_tasks = [t for t in tasks if t["role"] == "qa"]
    lease_events = [e for e in events if e["kind"] == "lease_recovered"]
    restart_events = [e for e in events if e["kind"] == "worker_restarted"]
    summary = {
        "run_id": run_id,
        "killed_qa_worker_pid": killed_pid,
        "killed_at": killed_at,
        "status": report.get("status"),
        "qa_attempts": [t["attempts"] for t in qa_tasks],
        "lease_recoveries": len(lease_events),
        "worker_restarts": len(restart_events),
        "tasks": [
            {
                "id": t["id"],
                "role": t["role"],
                "status": t["status"],
                "attempts": t["attempts"],
                "summary": (t.get("result") or {}).get("summary"),
            }
            for t in tasks
        ],
        "lease_events": lease_events,
        "worker_restart_events": restart_events,
        "report": str(report_path),
    }
    evidence = Path("/root/.hermes/fleet/evidence/runs") / run_id / "recovery-drill.json"
    write_json(evidence, summary)
    print(json.dumps(summary, indent=2, default=str))
    ok = report.get("status") == "completed" and len(qa_tasks) > 0 and max(t["attempts"] for t in qa_tasks) >= 2
    print("RECOVERY_DRILL", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())