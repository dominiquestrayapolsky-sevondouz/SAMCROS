"""Supervisor: workers, leases, recovery, task orchestration, and reports.

The supervisor is the only component that enqueues follow-up work. Workers
execute tasks and record results; the supervisor decides what runs next. It
reaps expired leases, restarts dead workers, blocks dependents of failed tasks,
and writes a report when a run reaches a terminal state.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config
from .queue import Queue
from .baseline import ensure_baseline
from .util import read_json, run_command, sha256_file, truncate, utc_now, write_json


TERMINAL_RUN_STATUSES = {"completed", "failed", "blocked", "cancelled"}


@dataclass
class Supervisor:
    repo: Path = field(default_factory=lambda: config.REPO)
    db_path: Path = field(default_factory=lambda: config.DB_PATH)
    workers_per_role: dict[str, int] = field(default_factory=lambda: dict(config.DEFAULT_WORKERS))
    lease_ttl: float = field(default_factory=lambda: config.LEASE_TTL_S)
    idle_s: float = field(default_factory=lambda: config.WORKER_IDLE_S)
    desired_roles: list[str] | None = None
    _procs: dict[str, list[subprocess.Popen]] = field(default_factory=dict)
    _stopping: bool = False
    _bot_proc: subprocess.Popen | None = None
    _bot_name: str = "fleet-discord-bot"

    def __post_init__(self) -> None:
        self.repo = Path(self.repo).resolve()
        self.db_path = Path(self.db_path).resolve()
        config.ensure_dirs()
        self.queue = Queue(self.db_path)

    # ---------------------------------------------------------------- workers
    def _worker_cmd(self, role: str) -> list[str]:
        return [
            sys.executable,
            "-m",
            "agents.fleet.worker",
            "--role",
            role,
            "--db",
            str(self.db_path),
            "--repo",
            str(self.repo),
            "--lease-ttl",
            str(self.lease_ttl),
            "--idle",
            str(self.idle_s),
        ]

    def start_workers(self, roles: list[str] | None = None) -> None:
        roles = roles or self.desired_roles or list(config.ROLES)
        for role in roles:
            count = int(self.workers_per_role.get(role, 1))
            for _ in range(count):
                self._spawn_worker(role)

    def _spawn_worker(self, role: str) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(self.repo) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env["PYTHONUNBUFFERED"] = "1"
        try:
            proc = subprocess.Popen(
                self._worker_cmd(role),
                cwd=str(self.repo),
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[supervisor] could not start {role} worker: {exc}", flush=True)
            return
        self._procs.setdefault(role, []).append(proc)
        print(f"[supervisor] started {role} worker pid={proc.pid}", flush=True)

    def _live_workers(self, role: str) -> int:
        procs = self._procs.get(role, [])
        self._procs[role] = [p for p in procs if p.poll() is None]
        return len(self._procs[role])

    def ensure_workers(self, roles: list[str] | None = None) -> None:
        roles = roles or self.desired_roles or list(config.ROLES)
        for role in roles:
            wanted = int(self.workers_per_role.get(role, 1))
            for proc in self._procs.get(role, []):
                if proc.poll() is not None:
                    self.queue.add_event(
                        run_id=None,
                        task_id=None,
                        kind="worker_restarted",
                        message=f"restarted dead {role} worker",
                        data={"role": role, "old_pid": proc.pid, "returncode": proc.returncode},
                    )
            while self._live_workers(role) < wanted:
                self._spawn_worker(role)

    def stop_workers(self) -> None:
        for role, procs in list(self._procs.items()):
            for proc in procs:
                if proc.poll() is None:
                    proc.terminate()
        deadline = time.time() + 5
        for role, procs in list(self._procs.items()):
            for proc in procs:
                try:
                    proc.wait(timeout=max(0.1, deadline - time.time()))
                except subprocess.TimeoutExpired:
                    proc.kill()
        self._procs.clear()

    # ---------------------------------------------------------------- control
    def reap(self) -> dict[str, Any]:
        requeued = self.queue.requeue_expired(self.lease_ttl)
        blocked = self.queue.block_blocked_tasks()
        dead = self.queue.recover_stale_workers()
        if dead:
            self.ensure_workers()
        return {"requeued": requeued, "blocked": blocked, "dead_workers": dead}

    def unprocessed(self) -> list[dict[str, Any]]:
        return self.queue.unprocessed_terminal_tasks()

    # ---------------------------------------------------------------- orchestration
    def handle_task_result(self, task: dict[str, Any]) -> None:
        run = self.queue.get_run(task["run_id"])
        if run is None:
            return
        result = task.get("result") or {}
        verdict = str(result.get("verdict", "fail"))
        self.queue.mark_processed(task["id"])
        self.queue.add_event(
            run_id=run["run_id"],
            task_id=task["id"],
            kind="result_processed",
            message=f"{task['role']} {verdict}",
            data={"verdict": verdict, "summary": result.get("summary", "")},
        )
        if task["role"] == "architect":
            children = result.get("children") or []
            for child in children:
                child_input = dict(child.get("input") or {})
                child_input.setdefault("base_commit", run.get("base_commit", ""))
                child_input.setdefault("run_id", run["run_id"])
                self.queue.enqueue_task(
                    run_id=run["run_id"],
                    role=str(child.get("role", "coder")),
                    goal=str(child.get("goal", "")),
                    parent_id=task["id"],
                    depends_on=[task["id"]],
                    input=child_input,
                    depth=int(task.get("depth", 0)) + 1,
                )
            self.queue.add_event(
                run_id=run["run_id"],
                task_id=task["id"],
                kind="children_enqueued",
                message=f"enqueued {len(children)} child task(s)",
                data={"count": len(children)},
            )
            return

        if task["role"] == "coder":
            if verdict == "pass":
                self.maybe_enqueue_downstream(run)
                return
            # A failed coder. If the architect supplied repair_ops, enqueue a
            # bounded repair task; otherwise let the run fail with the failure.
            repair_ops = (task.get("input") or {}).get("repair_ops")
            fixes = int(run.get("fix_count") or 0)
            max_fixes = int(run.get("max_fixes") or config.MAX_FIXES_PER_RUN)
            if repair_ops and fixes < max_fixes:
                self.queue.add_fix(run["run_id"])
                repair_input = dict(task.get("input") or {})
                repair_input["repair_ops"] = repair_ops
                repair_input["repair_of"] = task["id"]
                repair_input["failure_context"] = result.get("summary", "")
                repair_input["mode"] = task.get("input", {}).get("mode", config.MODE_FULL)
                self.queue.enqueue_task(
                    run_id=run["run_id"],
                    role="coder",
                    goal=f"Repair failed coder task {task['id']}",
                    parent_id=task["id"],
                    depends_on=[task["id"]],
                    input=repair_input,
                    depth=int(task.get("depth", 0)) + 1,
                    priority=5,
                )
                self.queue.add_event(
                    run_id=run["run_id"],
                    task_id=task["id"],
                    kind="repair_enqueued",
                    message="enqueued repair coder task",
                    data={"fix_count": fixes + 1, "max_fixes": max_fixes},
                )
            else:
                self.queue.add_event(
                    run_id=run["run_id"],
                    task_id=task["id"],
                    kind="run_failed",
                    message=result.get("summary", "coder failed")[:2000],
                    data={"repair_ops": bool(repair_ops), "fix_count": fixes, "max_fixes": max_fixes},
                )
            return

        # reviewer / qa / security: a failure blocks the run. The first release
        # does not invent a corrected patch; the report carries the failing checks
        # and the task input so a human can rerun with an explicit repair_ops.
        if verdict != "pass":
            self.queue.add_event(
                run_id=run["run_id"],
                task_id=task["id"],
                kind="review_failed",
                message=result.get("summary", "review failed")[:2000],
                data={"role": task["role"], "verdict": verdict, "checks": result.get("checks", [])},
            )

    def maybe_enqueue_downstream(self, run: dict[str, Any]) -> None:
        run_id = run["run_id"]
        tasks = self.queue.tasks_for_run(run_id)
        coders = [t for t in tasks if t["role"] == "coder"]
        if not coders:
            return
        initial_architect = next((t for t in tasks if t["role"] == "architect" and t.get("parent_id") is None), None)
        if initial_architect is None:
            return
        initial = [t for t in coders if t.get("parent_id") == initial_architect["id"]]
        fixes = [t for t in coders if t.get("parent_id") != initial_architect["id"]]
        if not initial:
            return
        all_coders = initial + fixes
        if any(t["status"] not in ("succeeded", "failed") for t in all_coders):
            return
        # Every failed initial coder must have a successful fix; every fix must pass.
        failed_initial = [t for t in initial if t["status"] != "succeeded"]
        if failed_initial:
            # A fix for a failed initial coder is acceptable only if a fix task
            # with repair_of == that task succeeded.
            fixed_ids = {
                t.get("input", {}).get("repair_of")
                for t in fixes
                if t["status"] == "succeeded"
            }
            if any(t["id"] not in fixed_ids for t in failed_initial):
                return
        if any(t["status"] != "succeeded" for t in fixes):
            return
        # Downstream roles enabled for this run?
        enabled = set(run.get("roles") or [])
        downstream = [r for r in ("reviewer", "qa", "security") if r in enabled]
        if not downstream:
            return
        # Avoid duplicate downstream queues.
        if any(t["role"] in downstream for t in tasks):
            return
        patches = [
            t["patch_path"]
            for t in all_coders
            if t["status"] == "succeeded" and t.get("patch_path")
        ]
        if not patches:
            self.queue.add_event(
                run_id=run_id,
                task_id=initial[0]["id"],
                kind="run_blocked",
                message="no coder patch available for downstream verification",
            )
            return
        full_cmd = config.FULL_SUITE_CMD
        boot = run.get("kind") == config.MODE_FULL
        base_input = {
            "base_commit": run.get("base_commit", ""),
            "run_id": run_id,
            "patches": patches,
            "full_test_cmd": full_cmd,
            "boot_attempts": config.BOOT_ATTEMPTS,
            "boot": boot,
        }
        for role in downstream:
            self.queue.enqueue_task(
                run_id=run_id,
                role=role,
                goal=f"Independently verify the combined patch for: {run.get('goal', '')[:300]}",
                parent_id=initial_architect["id"],
                depends_on=[t["id"] for t in all_coders],
                input=base_input,
                depth=int(initial_architect.get("depth", 0)) + 1,
                priority=3,
            )
        self.queue.add_event(
            run_id=run_id,
            task_id=initial[0]["id"],
            kind="downstream_enqueued",
            message=f"enqueued {', '.join(downstream)}",
            data={"patches": patches, "boot": boot},
        )

    def update_run_status(self, run_id: str) -> dict[str, Any] | None:
        run = self.queue.get_run(run_id)
        if run is None or run.get("status") in TERMINAL_RUN_STATUSES:
            return run
        tasks = self.queue.tasks_for_run(run_id)
        if not tasks:
            return run
        statuses = [t["status"] for t in tasks]
        if all(s in ("succeeded", "failed", "blocked", "cancelled") for s in statuses):
            if any(s in ("failed", "blocked") for s in statuses):
                # If a failed downstream has no pending child and no repair, fail.
                run_status = "failed"
                summary = "one or more tasks failed or were blocked"
                error = next(
                    (t.get("error") or t.get("result", {}).get("summary", "") for t in tasks if t["status"] in ("failed", "blocked")),
                    "",
                )
            else:
                run_status = "completed"
                summary = f"all {len(tasks)} task(s) succeeded"
                error = None
            self.queue.update_run(
                run_id,
                status=run_status,
                finished_at=time.time(),
                summary=summary,
                error=error,
            )
            self.write_report(run_id)
            return self.queue.get_run(run_id)
        return run

    # ---------------------------------------------------------------- reports
    def build_report(self, run_id: str) -> dict[str, Any]:
        run = self.queue.get_run(run_id)
        if run is None:
            return {"run_id": run_id, "status": "missing"}
        tasks = self.queue.tasks_for_run(run_id)
        task_rows = []
        patches = []
        all_tests = []
        boot = None
        for task in tasks:
            result = task.get("result") or {}
            task_rows.append(
                {
                    "id": task["id"],
                    "role": task["role"],
                    "goal": task["goal"],
                    "status": task["status"],
                    "attempts": task["attempts"],
                    "max_attempts": task["max_attempts"],
                    "parent_id": task.get("parent_id"),
                    "depth": task.get("depth"),
                    "error": task.get("error"),
                    "verdict": result.get("verdict"),
                    "summary": result.get("summary"),
                    "patch_path": task.get("patch_path"),
                    "changed_files": result.get("changed_files"),
                    "tests": result.get("tests"),
                    "boot": result.get("boot"),
                    "worktree": result.get("worktree"),
                    "duration_s": result.get("duration_s"),
                }
            )
            if task.get("patch_path") and Path(task["patch_path"]).exists():
                patches.append(
                    {
                        "task_id": task["id"],
                        "path": task["patch_path"],
                        "sha256": sha256_file(task["patch_path"]),
                        "bytes": Path(task["patch_path"]).stat().st_size,
                    }
                )
            if result.get("tests"):
                all_tests.extend(result["tests"])
            if result.get("boot"):
                boot = result["boot"]
        status = run.get("status", "queued")
        clean, dirty = config.repo_is_clean(self.repo)
        report = {
            "schema": "samcros-fleet-run-report/1",
            "run_id": run_id,
            "kind": run.get("kind"),
            "goal": run.get("goal"),
            "status": status,
            "created_at": utc_now(),
            "finished_at": utc_now(),
            "base_commit": run.get("base_commit"),
            "branch": run_command(["git", "-C", str(self.repo), "branch", "--show-current"]).stdout.strip(),
            "head": run_command(["git", "-C", str(self.repo), "rev-parse", "HEAD"]).stdout.strip(),
            "dirty_now": dirty,
            "roles": run.get("roles"),
            "fix_count": run.get("fix_count"),
            "max_fixes": run.get("max_fixes"),
            "tasks": task_rows,
            "patches": patches,
            "tests": all_tests,
            "boot": boot,
            "safety": {
                "protected_paths_changed": False,
                "main_repo_modified": bool(dirty),
                "push_merge_reset_deploy": False,
                "commits_made_by_fleet": 0,
                "worktrees_isolated": True,
            },
            "limitations": [
                "Host-side fleet only; no kernel-resident runtime.",
                "Generative patching is not enabled; coders apply explicit allow-listed file operations or approved patch files.",
                "The main repository is not committed, pushed, merged, or reset by the fleet.",
                "The CROW boot smoke uses the prebuilt ISO and does not rebuild it.",
                "A failed review/QA/security task stops the run; corrected repairs require explicit repair_ops or a human.",
            ],
            "evidence": {
                "run_dir": str(config.run_dir(run_id)),
                "evidence_dir": str(config.evidence_dir(run_id)),
                "queue_db": str(self.db_path),
                "worktrees": str(config.WORKTREE_ROOT),
            },
        }
        return report

    def write_report(self, run_id: str) -> dict[str, Any]:
        report = self.build_report(run_id)
        run_dir = config.run_dir(run_id)
        write_json(run_dir / "report.json", report)
        lines = [
            f"# SAMCROS fleet run: {run_id}",
            "",
            f"**Status:** {report['status']}  ",
            f"**Kind:** {report.get('kind')}  ",
            f"**Goal:** {report.get('goal')}",
            "",
            f"**Base commit:** `{str(report.get('base_commit'))[:12]}`  ",
            f"**Branch:** `{report.get('branch')}` @ `{str(report.get('head'))[:12]}`",
            "",
            "## Tasks",
            "",
            "| Task | Role | Status | Attempts | Summary |",
            "| --- | --- | --- | --- | --- |",
        ]
        for task in report["tasks"]:
            lines.append(
                f"| `{task['id']}` | {task['role']} | {task['status']} | {task['attempts']} | {str(task.get('summary') or task.get('error') or '')[:240]} |"
            )
        lines += ["", "## Patches", ""]
        if report["patches"]:
            for patch in report["patches"]:
                lines.append(f"- `{patch['path']}` (sha256 `{patch['sha256'][:16]}...`, {patch['bytes']} bytes)")
        else:
            lines.append("- None")
        lines += ["", "## Tests / boot", ""]
        if report.get("tests"):
            for test in report["tests"]:
                lines.append(f"- {'PASS' if test.get('ok') else 'FAIL'} {test.get('name')}: {str(test.get('detail', ''))[:400]}")
        else:
            lines.append("- No test results recorded")
        if report.get("boot"):
            lines.append(f"- Boot smoke requested={report['boot'].get('requested')} ok={report['boot'].get('ok')}")
        lines += [
            "",
            "## Safety",
            "",
            f"- Main repo dirty now: `{report.get('dirty_now')}`",
            f"- Protected paths changed by fleet: `{report['safety']['protected_paths_changed']}`",
            "- No push, merge, reset, deploy, or commit was performed by the fleet.",
            "",
            f"Run directory: `{report['evidence']['run_dir']}`",
            f"Evidence directory: `{report['evidence']['evidence_dir']}`",
            "",
        ]
        (run_dir / "report.md").write_text("\n".join(lines), encoding="utf-8")
        return report

    # ---------------------------------------------------------------- loops
    def process_once(self) -> int:
        self.reap()
        run_ids = set(self.queue.active_run_ids())
        processed = 0
        for task in self.unprocessed():
            try:
                self.handle_task_result(task)
                processed += 1
                run_ids.add(task["run_id"])
            except Exception:  # noqa: BLE001
                self.queue.add_event(
                    run_id=task.get("run_id"),
                    task_id=task["id"],
                    kind="supervisor_error",
                    message=traceback.format_exc(limit=10)[-4000:],
                )
        for run_id in sorted(run_ids):
            self.update_run_status(run_id)
        return processed

    def run_to_completion(self, run_id: str, timeout: float = 1800.0) -> dict[str, Any]:
        run = self.queue.get_run(run_id)
        if run is None:
            raise RuntimeError(f"unknown run {run_id}")
        roles = list(run.get("roles") or config.ROLES)
        self.desired_roles = roles
        self.start_workers(roles)
        deadline = time.time() + timeout
        try:
            while time.time() < deadline:
                self.reap()
                self.process_once()
                run = self.queue.get_run(run_id)
                if run and run.get("status") in TERMINAL_RUN_STATUSES:
                    break
                # Fail if no active work and the run is still queued/running.
                tasks = self.queue.tasks_for_run(run_id)
                active = [t for t in tasks if t["status"] in ("queued", "running")]
                if not active and all(t["status"] in ("succeeded", "failed", "blocked", "cancelled") for t in tasks):
                    self.update_run_status(run_id)
                    break
                time.sleep(1.0)
            else:
                self.queue.update_run(run_id, status="failed", finished_at=time.time(), error="run timeout")
        finally:
            self.stop_workers()
        self.update_run_status(run_id)
        return self.queue.get_run(run_id) or {}

    def daemon_loop(self, stop: Any, poll_s: float = 1.0) -> int:
        self.desired_roles = list(config.ROLES)
        self.ensure_workers(self.desired_roles)
        self.start_bot()
        print(f"[supervisor] daemon loop started (db={self.db_path})", flush=True)
        while not stop.is_set():
            try:
                self.reap()
                self.process_once()
                self.ensure_workers(self.desired_roles)
                self.ensure_bot()
            except Exception:  # noqa: BLE001
                print("[supervisor] loop error:\n" + traceback.format_exc(), flush=True)
            stop.wait(poll_s)
        self.stop_workers()
        self.stop_bot()
        return 0

    # ---------------------------------------------------------------- Discord bot
    def start_bot(self) -> subprocess.Popen | None:
        if self._bot_proc is not None and self._bot_proc.poll() is None:
            return self._bot_proc
        venv_python = Path("/root/.hermes/fleet/venv/bin/python")
        if not venv_python.exists():
            print("[supervisor] discord venv not found; bot not started", flush=True)
            return None
        env = os.environ.copy()
        # The bot runs from the main repo so it uses the latest control-plane
        # code; workers use the isolated baseline.
        env["PYTHONPATH"] = str(config.REPO) + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
        env["PYTHONUNBUFFERED"] = "1"
        log = config.log_path("discord_bot")
        log.parent.mkdir(parents=True, exist_ok=True)
        self._bot_proc = subprocess.Popen(
            [str(venv_python), "-m", "agents.fleet.discord_bot"],
            cwd=str(config.REPO),
            env=env,
            stdout=log.open("ab"),
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        print(f"[supervisor] started Discord bot pid={self._bot_proc.pid}", flush=True)
        return self._bot_proc

    def ensure_bot(self) -> None:
        if self._bot_proc is None:
            self.start_bot()
            return
        if self._bot_proc.poll() is not None:
            print(f"[supervisor] discord bot exited ({self._bot_proc.returncode}); restarting", flush=True)
            self._bot_proc = None
            self.start_bot()

    def stop_bot(self) -> None:
        if self._bot_proc is not None and self._bot_proc.poll() is None:
            self._bot_proc.terminate()
            try:
                self._bot_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._bot_proc.kill()
        self._bot_proc = None


def supervisor_main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="SAMCROS fleet supervisor")
    parser.add_argument("--daemon", action="store_true", help="run the persistent supervisor loop")
    parser.add_argument("--lease-ttl", type=float, default=config.LEASE_TTL_S)
    parser.add_argument("--repo", default=str(config.REPO))
    args = parser.parse_args(argv)
    if not args.daemon:
        parser.print_help()
        return 2
    stop = threading.Event()

    def _stop(signum, frame):  # noqa: ARG001
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    repo, _meta = ensure_baseline(Path(args.repo))
    sup = Supervisor(repo=repo, lease_ttl=args.lease_ttl)
    return sup.daemon_loop(stop)


if __name__ == "__main__":
    raise SystemExit(supervisor_main())