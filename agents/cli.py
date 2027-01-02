"""Command-line interface for the SAMCROS host-side agent system."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .agents import AGENT_NAMES, build_agents
from .budget import RunBudget
from .errors import AgentSystemError, BudgetExceeded, PlanValidationError, SafetyViolation
from .intake import intake_task
from .models import Task
from .orchestrator import Orchestrator
from .plan import validate_plan
from .repo import Repository
from .util import read_json, utc_now, write_json

DEFAULT_BRANCH = "feat/agent-system"
DEFAULT_PATHS = [
    ".gitignore",
    "agents",
    "tests",
    "docs/AGENT_SYSTEM.md",
    "docs/AGENT_SYSTEM_STARTUP.md",
    "README.md",
    "docs/BUILD_STATUS.md",
]
DEMO_GOAL = (
    "Verify SAMCROS v0.5.0: kernel build and ELF/Multiboot2 validation, monC Python/Rust/ABI "
    "compatibility, CROW assembler tests and example assembly, build tools/ISO/profiles/GRUB state, "
    "independent full test suite and headless CROW boot smoke test; publish evidence and commit the "
    "agent system handover on an isolated feature branch."
)


def _repo(path: str | Path = ".") -> Repository:
    return Repository(path)


def _tasks_dir(repo: Repository) -> Path:
    return repo.root / "agents" / "state" / "tasks"


def _save_spec(repo: Repository, spec: dict[str, Any]) -> Path:
    path = _tasks_dir(repo) / f"{spec['id']}.json"
    write_json(path, spec)
    return path


def _load_spec(repo: Repository, task_id: str) -> dict[str, Any]:
    if "/" in task_id or ".." in task_id or task_id.startswith("-"):
        raise SafetyViolation("invalid task id")
    path = _tasks_dir(repo) / f"{task_id}.json"
    if not path.is_file():
        raise FileNotFoundError(f"task not found: {task_id} ({path})")
    return read_json(path)


def _options_from_args(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "apply_commit": bool(getattr(args, "apply_commit", False)),
        "paths": list(getattr(args, "paths", None) or []),
        "boot": bool(getattr(args, "boot", True)),
        "rebuild_iso": bool(getattr(args, "rebuild_iso", False)),
        "boot_attempts": int(getattr(args, "boot_attempts", 2) or 2),
        "publish_evidence": not bool(getattr(args, "no_publish", False)),
    }


def _ensure_branch(repo: Repository, branch: str, apply_commit: bool) -> None:
    if not apply_commit:
        return
    current = repo.branch()
    if current == branch:
        return
    if current in {"main", "master"}:
        try:
            repo.create_branch(branch)
        except Exception as exc:
            raise SafetyViolation(
                f"could not create feature branch {branch!r}: {exc}. "
                "Choose another --branch or create/switch to it manually."
            ) from exc
        return
    raise SafetyViolation(
        f"current branch {current!r} is not {branch!r}; switch to the requested feature branch first"
    )


def _make_plan(repo: Repository, spec: dict[str, Any], run_dir: Path) -> tuple[Plan, Orchestrator]:
    from .agents.architect import ArchitectAgent
    from .evidence import EvidenceLog

    log = EvidenceLog(run_dir)
    agents = build_agents(repo, log, run_dir)
    architect = agents["architect"]
    root_task = Task(
        id="root",
        goal=spec["goal"],
        agent="coordinator",
        depth=0,
        parent_id=None,
        input={"spec": spec, **spec.get("input", {}).get("options", {})},
        max_attempts=3,
    )
    budget = RunBudget()
    plan = architect.plan(root_task, budget, repo)
    validate_plan(plan, budget, AGENT_NAMES)
    log.note("root", "architect", "plan created", plan=plan.to_dict(), stats=plan.stats)
    return plan, Orchestrator(repo, run_dir, budget=budget, agents=agents, log=log)


def _merge_options(spec: dict[str, Any], args: argparse.Namespace) -> dict[str, Any]:
    """Merge only explicitly supplied CLI flags into a saved task spec."""

    options = spec.setdefault("input", {}).setdefault("options", {})
    if getattr(args, "paths", None) is not None:
        options["paths"] = list(args.paths)
    if getattr(args, "apply_commit", False):
        options["apply_commit"] = True
    if getattr(args, "no_apply_commit", False):
        options["apply_commit"] = False
    if getattr(args, "no_boot", False):
        options["boot"] = False
    if getattr(args, "rebuild_iso", False):
        options["rebuild_iso"] = True
    if getattr(args, "boot_attempts", None) is not None:
        options["boot_attempts"] = max(1, int(args.boot_attempts))
    if getattr(args, "no_publish", False):
        options["publish_evidence"] = False
    return options


def _print_summary(report: dict[str, Any], *, json_mode: bool = False) -> None:
    if json_mode:
        print(json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False))
        return
    print(f"status: {report['status']}")
    print(f"task: {report['task_id']}")
    print(f"branch: {report['branch']} @ {report['head'][:12]}")
    print(f"budget: {report['budget'].get('tasks')}/20 tasks, depth {report['budget'].get('max_depth_seen')}/3")
    print(f"qa: {(report.get('qa_review') or {}).get('verdict', 'missing')}")
    print(f"integrator: {(report.get('integrator_review') or {}).get('verdict', 'missing')}")
    if report.get("commit"):
        print(f"commit: {report['commit'].get('commit')} on {report['commit'].get('branch')}")
    if report.get("changed_files"):
        print("changed files:")
        for path in report["changed_files"][:50]:
            print(f"  - {path}")
    if report.get("warnings"):
        print("warnings:")
        for warning in report["warnings"][:20]:
            print(f"  - {warning}")
    print(f"report: {report.get('_report_path', 'agents/state/runs/<run>/report.md')}")


def cmd_intake(args: argparse.Namespace) -> int:
    repo = _repo(args.repo)
    spec = intake_task(
        args.text,
        repo,
        apply_commit=args.apply_commit,
        paths=args.paths,
        boot=not args.no_boot,
        rebuild_iso=args.rebuild_iso,
        publish_evidence=not args.no_publish,
    )
    payload = spec.to_dict()
    payload["_spec_path"] = str(_save_spec(repo, payload))
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    else:
        print(f"task id: {spec.id}")
        print(f"risk: {spec.risk}")
        print(f"suggested agents: {', '.join(spec.suggested_agents)}")
        print(f"allowed inspection paths: {', '.join(spec.allowed_paths[:20])}")
        print(f"spec: {payload['_spec_path']}")
        print("intake only; run with: python3 -m agents run " + spec.id)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    repo = _repo(args.repo)
    try:
        if args.task_id:
            spec = _load_spec(repo, args.task_id)
        else:
            if not args.text:
                raise SafetyViolation("provide --task-id or --text")
            spec = intake_task(
                args.text,
                repo,
                apply_commit=args.apply_commit,
                paths=args.paths,
                boot=not args.no_boot,
                rebuild_iso=args.rebuild_iso,
                boot_attempts=args.boot_attempts or 2,
                publish_evidence=not args.no_publish,
            ).to_dict()
            _save_spec(repo, spec)
        # Merge only explicitly supplied CLI flags into the saved task.
        _merge_options(spec, args)
        spec["goal"] = spec.get("goal") or spec.get("source_text")

        run_id = args.run_id or f"run-{utc_now().replace(':','').replace('-','')}"
        run_dir = repo.root / "agents" / "state" / "runs" / run_id
        plan, orchestrator = _make_plan(repo, spec, run_dir)
        options = spec["input"]["options"]
        _ensure_branch(repo, args.branch, bool(options.get("apply_commit", False)))
        report = orchestrator.execute(spec, plan, apply_commit=bool(options.get("apply_commit", False)), publish=bool(options.get("publish_evidence", True)))
        report_dict = report.to_dict()
        report_dict["_report_path"] = str(run_dir / "report.md")
        _print_summary(report_dict, json_mode=args.json)
        return 0 if report.status in {"completed", "ready_for_integration"} else 1
    except (SafetyViolation, BudgetExceeded, PlanValidationError, ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except AgentSystemError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def cmd_status(args: argparse.Namespace) -> int:
    repo = _repo(args.repo)
    runs_root = repo.root / "agents" / "state" / "runs"
    reports: list[dict[str, Any]] = []
    if runs_root.is_dir():
        for path in sorted(runs_root.glob("*/report.json"), reverse=True):
            report = read_json(path, default={})
            if report:
                report["_run_dir"] = str(path.parent)
                reports.append(report)
    if args.limit:
        reports = reports[: args.limit]
    if args.json:
        print(json.dumps(reports, indent=2, sort_keys=True, ensure_ascii=False))
        return 0
    if not reports:
        print("no agent runs found")
        return 0
    print(f"{'STATUS':<22} {'BRANCH':<28} {'TASK':<40} COMMIT")
    for report in reports:
        commit = (report.get("commit") or {}).get("commit", "")[:12]
        print(
            f"{report.get('status', '?'):<22} {report.get('branch', '?'):<28} "
            f"{str(report.get('task_id', '?'))[:40]:<40} {commit}"
        )
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    repo = _repo(args.repo)
    runs_root = repo.root / "agents" / "state" / "runs"
    candidates = sorted(runs_root.glob("*/report.json"), reverse=True) if runs_root.is_dir() else []
    if args.run_id:
        matches = [path for path in candidates if args.run_id in path.parent.name or args.run_id in path.stem]
        if not matches:
            print(f"no run matching {args.run_id!r}", file=sys.stderr)
            return 2
        path = matches[0]
    elif candidates:
        path = candidates[0]
    else:
        print("no agent runs found", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(read_json(path, default={}), indent=2, sort_keys=True, ensure_ascii=False))
    else:
        report_md = path.parent / "report.md"
        print(report_md.read_text(encoding="utf-8") if report_md.is_file() else path.read_text(encoding="utf-8"))
    return 0


def cmd_demo(args: argparse.Namespace) -> int:
    repo = _repo(args.repo)
    paths = list(args.paths) if args.paths else list(DEFAULT_PATHS)
    # Include the handover if it exists so the first commit can carry it.
    handover = repo.root / "docs" / "AGENT_SYSTEM_HANDOVER.md"
    if handover.is_file() and str(handover) not in paths:
        paths.append(str(handover.relative_to(repo.root)))
    try:
        spec = intake_task(
            DEMO_GOAL,
            repo,
            apply_commit=not args.no_commit,
            paths=paths,
            boot=not args.no_boot,
            rebuild_iso=args.rebuild_iso,
            boot_attempts=args.boot_attempts or 2,
            publish_evidence=not args.no_publish,
        ).to_dict()
        run_id = f"demo-{utc_now().replace(':','').replace('-','')}"
        run_dir = repo.root / "agents" / "state" / "runs" / run_id
        plan, orchestrator = _make_plan(repo, spec, run_dir)
        _ensure_branch(repo, args.branch, bool(spec["input"]["options"]["apply_commit"]))
        report = orchestrator.execute(
            spec,
            plan,
            apply_commit=bool(spec["input"]["options"]["apply_commit"]),
            publish=bool(spec["input"]["options"]["publish_evidence"]),
        )
        report_dict = report.to_dict()
        report_dict["_report_path"] = str(run_dir / "report.md")
        _print_summary(report_dict, json_mode=args.json)
        return 0 if report.status in {"completed", "ready_for_integration"} else 1
    except (SafetyViolation, BudgetExceeded, PlanValidationError, ValueError, FileNotFoundError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except AgentSystemError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python3 -m agents",
        description="SAMCROS host-side multi-agent development system (external to the OS)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--repo", default=".", help="repository path (default: .)")
        p.add_argument("--json", action="store_true", help="machine-readable output")

    p_intake = sub.add_parser("intake", help="create a read-only task specification")
    add_common(p_intake)
    p_intake.add_argument("--text", required=True, help="task description")
    p_intake.add_argument("--paths", nargs="*", default=[], help="explicit commit paths (recorded, not used for inspection)")
    p_intake.add_argument("--apply-commit", action="store_true", help="record that a commit is requested")
    p_intake.add_argument("--no-boot", action="store_true", help="do not include a boot smoke test")
    p_intake.add_argument("--rebuild-iso", action="store_true", help="request an ISO rebuild")
    p_intake.add_argument("--boot-attempts", type=int, default=None, help="CROW boot attempts before QA fails (default 2)")
    p_intake.add_argument("--no-publish", action="store_true", help="do not publish evidence to agents/evidence")
    p_intake.set_defaults(func=cmd_intake)

    p_run = sub.add_parser("run", help="intake and execute a task with bounded delegation")
    add_common(p_run)
    p_run.add_argument("--task-id", help="task id from `intake`")
    p_run.add_argument("--text", help="task text (creates and runs a new task)")
    p_run.add_argument("--branch", default=DEFAULT_BRANCH, help=f"feature branch for commits (default: {DEFAULT_BRANCH})")
    p_run.add_argument("--paths", nargs="*", default=None, help="explicit commit paths")
    p_run.add_argument("--apply-commit", action="store_true", help="commit allow-listed paths after QA passes")
    p_run.add_argument("--no-apply-commit", action="store_true", help="do not commit even if the task recorded a commit request")
    p_run.add_argument("--no-boot", action="store_true", help="skip the QEMU CROW boot smoke test")
    p_run.add_argument("--rebuild-iso", action="store_true", help="rebuild the ISO before verification")
    p_run.add_argument("--boot-attempts", type=int, default=None, help="CROW boot attempts before QA fails (default 2)")
    p_run.add_argument("--no-publish", action="store_true", help="do not publish evidence to agents/evidence")
    p_run.add_argument("--run-id", help="override the run directory name")
    p_run.set_defaults(func=cmd_run)

    p_status = sub.add_parser("status", help="list recent agent runs")
    add_common(p_status)
    p_status.add_argument("--limit", type=int, default=10)
    p_status.set_defaults(func=cmd_status)

    p_report = sub.add_parser("report", help="print a run report")
    add_common(p_report)
    p_report.add_argument("--run-id", help="run id or substring")
    p_report.set_defaults(func=cmd_report)

    p_demo = sub.add_parser("demo", help="run the end-to-end verification/commit demo")
    add_common(p_demo)
    p_demo.add_argument("--branch", default=DEFAULT_BRANCH)
    p_demo.add_argument("--paths", nargs="*", default=None)
    p_demo.add_argument("--no-commit", action="store_true", help="verify without committing")
    p_demo.add_argument("--no-boot", action="store_true", help="skip the QEMU boot smoke test")
    p_demo.add_argument("--rebuild-iso", action="store_true", help="rebuild the ISO before verification")
    p_demo.add_argument("--boot-attempts", type=int, default=None, help="CROW boot attempts before QA fails (default 2)")
    p_demo.add_argument("--no-publish", action="store_true", help="do not publish evidence")
    p_demo.set_defaults(func=cmd_demo)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())