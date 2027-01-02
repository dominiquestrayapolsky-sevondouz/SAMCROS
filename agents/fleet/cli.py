"""Command-line interface for the SAMCROS agent fleet.

Commands are intentionally small and side-effect explicit. `run` can wait for a
single run or enqueue it for the daemon. `daemon start` runs the persistent
supervisor + Discord bot in the background. No command pushes, merges, resets,
deploys, or commits.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import config
from .baseline import ensure_baseline
from .queue import Queue
from .supervisor import Supervisor
from .util import read_json, run_command, sha256_file, truncate, utc_now, write_json


def _clean_repo_or_raise(repo: Path, allow_dirty: bool = False) -> str:
    clean, dirty = config.repo_is_clean(repo)
    if not clean and not allow_dirty:
        raise RuntimeError(
            "main worktree is dirty; refusing to start a run so the base commit is unambiguous. "
            f"Dirty files:\n{dirty}"  # type: ignore[arg-type]
        )
    return config.base_commit(repo)


def create_run(
    goal: str,
    kind: str = config.MODE_FULL,
    roles: list[str] | None = None,
    max_fixes: int = config.MAX_FIXES_PER_RUN,
    repo: Path | None = None,
    allow_dirty: bool = False,
) -> dict[str, Any]:
    repo = Path(repo or config.REPO)
    if not allow_dirty:
        repo, baseline_meta = ensure_baseline(repo)
    else:
        baseline_meta = {"mode": "main-dirty", "clean": False, "repo": str(repo)}
    base = _clean_repo_or_raise(repo, allow_dirty=allow_dirty)
    roles = list(roles or config.normalize_roles(None, kind))
    if "architect" not in roles:
        roles.insert(0, "architect")
    run_id = f"{kind}-{utc_now().replace(':','').replace('-','')}-{int(time.time() % 1000):03d}"
    q = Queue()
    try:
        run = q.create_run(
            run_id=run_id,
            kind=kind,
            goal=goal,
            base_commit=base,
            roles=roles,
            max_fixes=max_fixes,
        )
        task = q.enqueue_task(
            run_id=run_id,
            role="architect",
            goal=f"Plan and inspect the repository for: {goal}",
            parent_id=None,
            depends_on=[],
            input={
                "goal": goal,
                "mode": kind,
                "base_commit": base,
                "run_id": run_id,
                "options": {},
            },
            depth=0,
        )
        run = q.get_run(run_id)
        if run is not None:
            run["root_task_id"] = task["id"] if task else None
            run["_repo"] = str(repo)
            run["_baseline"] = baseline_meta
        return run or {}
    finally:
        q.close()


def summarize_run(run: dict[str, Any]) -> dict[str, Any]:
    q = Queue()
    try:
        tasks = q.tasks_for_run(run["run_id"])
        return {
            "run_id": run["run_id"],
            "kind": run.get("kind"),
            "goal": run.get("goal"),
            "status": run.get("status"),
            "base_commit": run.get("base_commit"),
            "roles": run.get("roles"),
            "fix_count": run.get("fix_count"),
            "tasks": [
                {
                    "id": t["id"],
                    "role": t["role"],
                    "status": t["status"],
                    "attempts": t["attempts"],
                    "summary": (t.get("result") or {}).get("summary"),
                    "verdict": (t.get("result") or {}).get("verdict"),
                    "patch_path": t.get("patch_path"),
                }
                for t in tasks
            ],
        }
    finally:
        q.close()


def queue_status() -> dict[str, Any]:
    q = Queue()
    try:
        stats = q.stats()
        runs = []
        for run_row in stats["runs"][:10]:
            run = q.get_run(run_row["run_id"]) or {}
            runs.append(
                {
                    "run_id": run["run_id"],
                    "kind": run.get("kind"),
                    "status": run.get("status"),
                    "goal": run.get("goal"),
                    "created_at": run.get("created_at"),
                    "finished_at": run.get("finished_at"),
                    "fix_count": run.get("fix_count"),
                }
            )
        return {
            "schema": "samcros-fleet-status/1",
            "queued_at": utc_now(),
            "tasks": stats["tasks"],
            "total_tasks": stats["total_tasks"],
            "runs": runs,
            "workers": stats["workers"],
            "db": str(q.db_path),
        }
    finally:
        q.close()


def report_for_run(run_id: str, repo: Path | None = None) -> dict[str, Any]:
    run_dir = config.run_dir(run_id)
    report_path = run_dir / "report.json"
    if report_path.exists():
        report = read_json(report_path, {})
        if report:
            report["_report_path"] = str(report_path)
            return report
    # Build an on-demand summary from the queue if the supervisor has not written
    # a final report yet (e.g. the daemon was stopped mid-run).
    q = Queue()
    try:
        run = q.get_run(run_id)
        if run is None:
            return {"run_id": run_id, "status": "missing"}
        tasks = q.tasks_for_run(run_id)
        return {
            "schema": "samcros-fleet-run-report/1",
            "run_id": run_id,
            "status": run.get("status"),
            "goal": run.get("goal"),
            "tasks": [
                {
                    "id": t["id"],
                    "role": t["role"],
                    "status": t["status"],
                    "attempts": t["attempts"],
                    "verdict": (t.get("result") or {}).get("verdict"),
                    "summary": (t.get("result") or {}).get("summary"),
                    "patch_path": t.get("patch_path"),
                }
                for t in tasks
            ],
            "partial": True,
        }
    finally:
        q.close()


def write_cli_report(report: dict[str, Any]) -> Path:
    run_id = report.get("run_id", "unknown")
    run_dir = config.run_dir(run_id)
    write_json(run_dir / "report.json", report)
    md = run_dir / "report.md"
    lines = [f"# Fleet run {run_id}", "", f"Status: {report.get('status')}", "", "## Tasks", ""]
    for task in report.get("tasks", []):
        lines.append(f"- `{task.get('id')}` {task.get('role')}: **{task.get('status')}** — {task.get('summary') or task.get('error') or ''}")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md


# --------------------------------------------------------------------- daemon
def _daemon_pid_file() -> Path:
    return config.STATE_ROOT / "daemon.pid"


def _daemon_log() -> Path:
    return config.log_path("daemon")


def daemon_start(
    *,
    with_bot: bool = True,
    lease_ttl: float | None = None,
    log: Path | None = None,
) -> int:
    pid_file = _daemon_pid_file()
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
            os.kill(pid, 0)
            print(f"fleet daemon already running (pid {pid})")
            return 0
        except (OSError, ValueError):
            pid_file.unlink(missing_ok=True)
    cmd = [
        sys.executable,
        "-m",
        "agents.fleet.supervisor",
        "--daemon",
    ]
    if lease_ttl is not None:
        cmd += ["--lease-ttl", str(lease_ttl)]
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    log = log or _daemon_log()
    log.parent.mkdir(parents=True, exist_ok=True)
    log_handle = log.open("ab")
    proc = subprocess.Popen(
        cmd,
        cwd=str(config.REPO),
        env=env,
        stdout=log_handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        close_fds=True,
    )
    pid_file.write_text(str(proc.pid) + "\n", encoding="utf-8")
    print(f"fleet daemon started (pid {proc.pid}); log {log}")
    if with_bot:
        print("Discord bot is managed by the supervisor; see `fleet workers` / channel #agents.")
    return 0


def daemon_stop(timeout: float = 15.0) -> int:
    pid_file = _daemon_pid_file()
    if not pid_file.exists():
        print("fleet daemon is not running (no pid file)")
        return 1
    try:
        pid = int(pid_file.read_text().strip())
        os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError) as exc:
        print(f"could not stop fleet daemon: {exc}")
        return 1
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            pid_file.unlink(missing_ok=True)
            print("fleet daemon stopped")
            return 0
        time.sleep(0.25)
    print(f"fleet daemon did not stop within {timeout}s; sending SIGKILL")
    try:
        os.kill(pid, signal.SIGKILL)
    except OSError:
        pass
    pid_file.unlink(missing_ok=True)
    return 0


def daemon_status() -> int:
    pid_file = _daemon_pid_file()
    if not pid_file.exists():
        print("fleet daemon: stopped")
        return 1
    try:
        pid = int(pid_file.read_text().strip())
        os.kill(pid, 0)
        print(f"fleet daemon: running (pid {pid})")
        return 0
    except OSError:
        print("fleet daemon: stopped (stale pid file)")
        pid_file.unlink(missing_ok=True)
        return 1


# ------------------------------------------------------------------------ CLI
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python3 -m agents.fleet", description="SAMCROS persistent agent fleet")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="create and optionally wait for a run")
    run.add_argument("--goal", required=False)
    run.add_argument("--run-id", default=None, help="wait for an already-created run")
    run.add_argument("--repo", default=None, help="repository/baseline to use for the run")
    run.add_argument("--kind", choices=[config.MODE_PROTOTYPE, config.MODE_FULL], default=config.MODE_FULL)
    run.add_argument("--roles", default=None, help="comma-separated roles (default: all for full, architect+coder for prototype)")
    run.add_argument("--max-fixes", type=int, default=config.MAX_FIXES_PER_RUN)
    run.add_argument("--wait", action="store_true", help="run workers in-process and wait for completion")
    run.add_argument("--timeout", type=float, default=1800.0)
    run.add_argument("--lease-ttl", type=float, default=None, help="lease/heartbeat TTL for this run")
    run.add_argument("--json", action="store_true")
    run.add_argument("--allow-dirty", action="store_true")

    enq = sub.add_parser("enqueue", help="enqueue a run without waiting")
    enq.add_argument("--goal", required=True)
    enq.add_argument("--kind", choices=[config.MODE_PROTOTYPE, config.MODE_FULL], default=config.MODE_FULL)
    enq.add_argument("--roles", default=None)
    enq.add_argument("--json", action="store_true")

    status = sub.add_parser("status", help="queue/run/worker status")
    status.add_argument("--json", action="store_true")

    report = sub.add_parser("report", help="print a run report")
    report.add_argument("run_id")
    report.add_argument("--json", action="store_true")

    workers = sub.add_parser("workers", help="list registered workers")
    workers.add_argument("--json", action="store_true")

    approve = sub.add_parser("approve", help="record human approval for a run (does not apply/merge)")
    approve.add_argument("run_id")

    daemon = sub.add_parser("daemon", help="manage the persistent supervisor/bot")
    daemon_sub = daemon.add_subparsers(dest="daemon_command", required=True)
    daemon_start_p = daemon_sub.add_parser("start")
    daemon_start_p.add_argument("--no-bot", action="store_true")
    daemon_start_p.add_argument("--lease-ttl", type=float, default=None)
    daemon_sub.add_parser("stop")
    daemon_status_p = daemon_sub.add_parser("status")

    doctor = sub.add_parser("doctor", help="check prerequisites")
    return parser


def cmd_run(args: argparse.ArgumentParser) -> int:
    roles = None
    if args.roles:
        roles = [r.strip() for r in args.roles.split(",") if r.strip()]
    try:
        if args.run_id:
            q = Queue()
            try:
                existing = q.get_run(args.run_id)
            finally:
                q.close()
            if existing is None:
                print(f"error: unknown run {args.run_id}", file=sys.stderr)
                return 2
            run = dict(existing)
            run["_repo"] = args.repo or str(config.REPO)
        else:
            if not args.goal:
                print("error: --goal is required unless --run-id is used", file=sys.stderr)
                return 2
            run = create_run(
                args.goal,
                kind=args.kind,
                roles=roles,
                max_fixes=args.max_fixes,
                allow_dirty=args.allow_dirty,
            )
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if not args.wait:
        if args.json:
            print(json.dumps(run, indent=2, sort_keys=True))
        else:
            print(f"queued run {run['run_id']} ({args.kind})")
            print(f"  goal: {run['goal']}")
            print(f"  roles: {', '.join(run.get('roles') or [])}")
            print(f"  report: python3 -m agents.fleet report {run['run_id']}")
        return 0
    sup = Supervisor(
        repo=Path(run.get("_repo") or config.REPO),
        lease_ttl=args.lease_ttl or config.LEASE_TTL_S,
    )
    import contextlib

    with contextlib.redirect_stdout(sys.stderr):
        final = sup.run_to_completion(run["run_id"], timeout=args.timeout)
    report = report_for_run(run["run_id"])
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
    else:
        print(f"status: {report.get('status')}")
        print(f"run: {run['run_id']}")
        print(f"tasks: {len(report.get('tasks', []))}")
        print(f"report: {config.run_dir(run['run_id']) / 'report.md'}")
        for task in report.get("tasks", []):
            print(f"  - {task['role']:<9} {task['status']:<10} {task.get('summary') or task.get('error') or ''}")
    return 0 if report.get("status") == "completed" else 1


def cmd_enqueue(args: argparse.ArgumentParser) -> int:
    roles = None
    if args.roles:
        roles = [r.strip() for r in args.roles.split(",") if r.strip()]
    try:
        run = create_run(args.goal, kind=args.kind, roles=roles)
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(run, indent=2, sort_keys=True))
    else:
        print(f"queued run {run['run_id']} ({args.kind})")
        print(f"  report: python3 -m agents.fleet report {run['run_id']}")
    return 0


def cmd_status(args: argparse.ArgumentParser) -> int:
    status = queue_status()
    if args.json:
        print(json.dumps(status, indent=2, sort_keys=True, default=str))
    else:
        print(f"queue: {status['db']}")
        print(f"tasks: {status['total_tasks']} {status['tasks']}")
        for run in status["runs"]:
            print(f"  run {run['run_id']} [{run['kind']}] {run['status']} fixes={run['fix_count']}")
            if run.get("goal"):
                print(f"    goal: {run['goal'][:200]}")
        print("workers:")
        for worker in status["workers"]:
            print(f"  {worker['name']:<28} role={worker['role']:<9} status={worker['status']} pid={worker['pid']}")
    return 0


def cmd_report(args: argparse.ArgumentParser) -> int:
    report = report_for_run(args.run_id)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True, default=str))
    else:
        print(f"# Fleet run {args.run_id}")
        print(f"status: {report.get('status')}")
        print(f"goal: {report.get('goal')}")
        print(f"base: {str(report.get('base_commit'))[:12]}")
        for task in report.get("tasks", []):
            print(f"- {task['role']:<9} {task['status']:<10} {task.get('summary') or task.get('error') or ''}")
        for patch in report.get("patches", []):
            print(f"- patch: {patch['path']} ({patch['bytes']} bytes, sha256 {patch['sha256'][:16]}...)")
        if report.get("partial"):
            print("(partial: the supervisor has not written a final report yet)")
    return 0


def cmd_workers(args: argparse.ArgumentParser) -> int:
    q = Queue()
    try:
        workers = q.workers()
    finally:
        q.close()
    if args.json:
        print(json.dumps(workers, indent=2, sort_keys=True, default=str))
    else:
        if not workers:
            print("no workers registered")
        for worker in workers:
            print(f"{worker['name']:<32} role={worker['role']:<9} status={worker['status']:<6} pid={worker['pid']} heartbeat={worker['last_heartbeat']}")
    return 0


def cmd_approve(args: argparse.ArgumentParser) -> int:
    q = Queue()
    try:
        run = q.get_run(args.run_id)
        if run is None:
            print(f"unknown run: {args.run_id}", file=sys.stderr)
            return 2
        q.set_bot_state(f"approved:{args.run_id}", utc_now())
        q.add_event(
            run_id=args.run_id,
            task_id=None,
            kind="human_approval",
            message="human approval recorded",
            data={"approved_at": utc_now()},
        )
    finally:
        q.close()
    print(f"approval recorded for {args.run_id}; the fleet still does not apply, commit, push, or merge.")
    return 0


def cmd_daemon(args: argparse.ArgumentParser) -> int:
    if args.daemon_command == "start":
        return daemon_start(with_bot=not args.no_bot, lease_ttl=args.lease_ttl)
    if args.daemon_command == "stop":
        return daemon_stop()
    if args.daemon_command == "status":
        return daemon_status()
    return 2


def cmd_doctor(args: argparse.ArgumentParser) -> int:
    checks: list[tuple[str, bool, str]] = []
    clean, dirty = config.repo_is_clean(config.REPO)
    checks.append(("repository clean", clean, dirty[:500] if dirty else "clean"))
    checks.append(("base commit available", bool(config.base_commit(config.REPO)), config.base_commit(config.REPO)[:12]))
    try:
        config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        queue_writable = True
    except OSError:
        queue_writable = False
    checks.append(("sqlite queue writable", queue_writable, str(config.DB_PATH)))
    checks.append(("QEMU available", bool(_which("qemu-system-i386")), "/usr/bin/qemu-system-i386" if _which("qemu-system-i386") else "missing"))
    checks.append(("prebuilt ISO", (config.REPO / "build/samcros-genesis-v0.5.iso").is_file(), str(config.REPO / "build/samcros-genesis-v0.5.iso")))
    checks.append(("Discord venv", Path("/root/.hermes/fleet/venv/bin/python").exists(), "/root/.hermes/fleet/venv/bin/python"))
    checks.append(("Discord token present", bool(_read_token()), "present" if _read_token() else "missing"))
    checks.append(("git push/merge denied by design", True, "fleet has no such command"))
    ok = True
    for name, passed, detail in checks:
        print(f"{'OK  ' if passed else 'FAIL'} {name}: {detail}")
        ok = ok and passed
    return 0 if ok else 1


def _which(name: str) -> str | None:
    from shutil import which

    return which(name)


def _read_token() -> str | None:
    env_path = Path("/root/.hermes/.env")
    try:
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.split("=", 1)
                if key.strip() in ("DISCORD_BOT_TOKEN", "DISCORD_BOT_"):
                    return value.strip().strip('"').strip("'")
    except OSError:
        return None
    return None


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return cmd_run(args)
    if args.command == "enqueue":
        return cmd_enqueue(args)
    if args.command == "status":
        return cmd_status(args)
    if args.command == "report":
        return cmd_report(args)
    if args.command == "workers":
        return cmd_workers(args)
    if args.command == "approve":
        return cmd_approve(args)
    if args.command == "daemon":
        return cmd_daemon(args)
    if args.command == "doctor":
        return cmd_doctor(args)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())