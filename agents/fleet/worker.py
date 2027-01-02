"""Long-lived role worker: claim, execute in an isolated worktree, record result.

The worker owns no cross-run orchestration. It claims one task at a time for its
role, extends the lease with a heartbeat thread, and finishes the task with a
result dictionary. If the process is killed, the supervisor reaps the expired
lease and starts a replacement worker.
"""

from __future__ import annotations

import argparse
import os
import signal
import threading
import time
import traceback
from pathlib import Path
from typing import Any

from . import config
from .gitutil import make_worktree
from .queue import Queue
from .roles import (
    RoleContext,
    architect_run,
    coder_run,
    qa_run,
    reviewer_run,
    security_run,
)
from .util import utc_now, write_json


ROLE_RUNNERS = {
    "architect": architect_run,
    "coder": coder_run,
    "reviewer": reviewer_run,
    "qa": qa_run,
    "security": security_run,
}


def _execute_task(task: dict[str, Any], run: dict[str, Any], repo: Path, lease_ttl: float, worker_id: str) -> dict[str, Any]:
    role = task["role"]
    run_id = task["run_id"]
    attempt = int(task.get("attempts") or 1)
    base_commit = str(task.get("input", {}).get("base_commit") or run.get("base_commit") or "")
    evidence_dir = config.evidence_dir(run_id)
    run_dir = config.run_dir(run_id)
    worktree = None
    if role != "architect":
        worktree_path = config.WORKTREE_ROOT / run_id / f"{task['id']}-a{attempt}"
        try:
            wt = make_worktree(base_commit, worktree_path, task["id"], attempt, repo)
            worktree = wt.path
        except Exception as exc:  # noqa: BLE001
            return {
                "kind": role,
                "verdict": "fail",
                "summary": f"could not create isolated worktree: {exc}",
                "error": str(exc),
            }
    ctx = RoleContext(
        role=role,
        task=task,
        run=run,
        run_dir=run_dir,
        evidence_dir=evidence_dir,
        repo=repo,
        base_commit=base_commit,
        worktree=worktree,
    )
    runner = ROLE_RUNNERS.get(role)
    if runner is None:
        return {"kind": role, "verdict": "fail", "summary": f"no runner for role {role}"}
    try:
        result = runner(ctx)
    except Exception as exc:  # noqa: BLE001
        result = {
            "kind": role,
            "verdict": "fail",
            "summary": f"{role} raised {type(exc).__name__}: {exc}",
            "error": str(exc),
            "traceback": traceback.format_exc(limit=8),
        }
    # Record the attempt/worktree in the result for audit.
    result["worktree"] = str(worktree) if worktree else None
    result["attempt"] = attempt
    result["worker"] = worker_id
    return result


def run_worker(
    role: str,
    *,
    db_path: Path,
    repo: Path,
    lease_ttl: float,
    idle_s: float,
    stop: threading.Event | None = None,
    once: bool = False,
) -> int:
    stop = stop or threading.Event()
    q = Queue(db_path)
    worker_id = f"{role}-{os.getpid()}"
    q.heartbeat_worker(worker_id, role, os.getpid())
    print(f"[worker] {worker_id} ready role={role} pid={os.getpid()}", flush=True)
    try:
        while not stop.is_set():
            if q.get_bot_state("paused") == "1":
                stop.wait(idle_s)
                continue
            q.block_blocked_tasks()
            task = q.claim(role, worker_id, lease_ttl)
            if task is None:
                stop.wait(idle_s)
                continue
            run = q.get_run(task["run_id"]) or {"run_id": task["run_id"], "base_commit": task["input"].get("base_commit", "")}
            if run.get("status") in ("completed", "failed", "blocked", "cancelled"):
                # The run is already terminal; release the claim and wait.
                q.finish_task(
                    task["id"],
                    worker_id,
                    status="failed",
                    error="run was already terminal when the task was claimed",
                    result={"kind": role, "verdict": "fail", "summary": "run terminal"},
                )
                continue
            stop_hb = threading.Event()
            # Separate connection for the heartbeat thread: SQLite connections
            # are not shared safely across threads, and a dead heartbeat thread
            # would let the lease expire during a long full suite/boot.
            q_hb = Queue(db_path, check_same_thread=False)

            def heartbeat() -> None:
                while not stop_hb.is_set():
                    if not q_hb.heartbeat(task["id"], worker_id, lease_ttl):
                        return
                    stop_hb.wait(config.HEARTBEAT_S)

            hb = threading.Thread(target=heartbeat, daemon=True)
            hb.start()
            try:
                result = _execute_task(task, run, repo, lease_ttl, worker_id)
                verdict = str(result.get("verdict", "fail"))
                status = "succeeded" if verdict == "pass" else "failed"
                q.finish_task(
                    task["id"],
                    worker_id,
                    status=status,
                    result=result,
                    patch_path=result.get("patch_path"),
                    worktree=result.get("worktree"),
                )
                print(
                    f"[worker] {worker_id} finished {task['id']} {status} ({result.get('summary', '')[:160]})",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001
                result = {
                    "kind": role,
                    "verdict": "fail",
                    "summary": f"worker execution failed: {type(exc).__name__}: {exc}",
                    "error": str(exc),
                    "traceback": traceback.format_exc(limit=10),
                }
                q.finish_task(
                    task["id"],
                    worker_id,
                    status="failed",
                    result=result,
                    error=str(exc),
                    worktree=result.get("worktree"),
                )
                print(f"[worker] {worker_id} error {task['id']}: {exc}", flush=True)
            finally:
                stop_hb.set()
                hb.join(timeout=2)
                q_hb.close()
            if once:
                break
    finally:
        q.set_worker_status(worker_id, "dead")
        q.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SAMCROS fleet role worker")
    parser.add_argument("--role", required=True, choices=sorted(ROLE_RUNNERS))
    parser.add_argument("--db", default=str(config.DB_PATH))
    parser.add_argument("--repo", default=str(config.REPO))
    parser.add_argument("--lease-ttl", type=float, default=config.LEASE_TTL_S)
    parser.add_argument("--idle", type=float, default=config.WORKER_IDLE_S)
    parser.add_argument("--once", action="store_true", help="claim and run one task, then exit")
    args = parser.parse_args(argv)
    return run_worker(
        args.role,
        db_path=Path(args.db),
        repo=Path(args.repo),
        lease_ttl=args.lease_ttl,
        idle_s=args.idle,
        once=args.once,
    )


if __name__ == "__main__":
    raise SystemExit(main())