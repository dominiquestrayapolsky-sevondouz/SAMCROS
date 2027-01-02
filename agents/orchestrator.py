"""Execution engine: bounded task trees, retries, evidence, reviews, and reports."""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from .agents import AGENT_NAMES, build_agents
from .budget import RunBudget
from .errors import BudgetExceeded, PlanValidationError, SafetyViolation
from .evidence import EvidenceLog
from .models import AgentResult, Check, Evidence, Finding, Review, RunReport, Task
from .plan import Plan, execution_order, validate_plan
from .repo import Repository
from .util import jsonable, utc_now, write_json


@dataclass
class RunContext:
    repo: Repository
    log: EvidenceLog
    run_dir: Path
    budget: RunBudget
    agents: dict[str, Any]
    reviews: dict[str, Review] = field(default_factory=dict)
    results: dict[str, AgentResult] = field(default_factory=dict)
    tasks: list[Task] = field(default_factory=list)
    spec: dict[str, Any] = field(default_factory=dict)
    apply_commit: bool = False
    publish: bool = True


def review_from_dict(data: dict[str, Any]) -> Review:
    checks = [Check(**check) for check in data.get("checks", [])]
    return Review(
        verdict=data.get("verdict", "fail"),
        checks=checks,
        summary=data.get("summary", ""),
        evidence=[],
    )


class Orchestrator:
    def __init__(
        self,
        repo: Repository,
        run_dir: str | Path,
        *,
        budget: RunBudget | None = None,
        agents: dict[str, Any] | None = None,
        log: EvidenceLog | None = None,
    ) -> None:
        self.repo = repo
        self.run_dir = Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.budget = budget or RunBudget()
        self.log = log or EvidenceLog(self.run_dir)
        self.agents = agents or build_agents(repo, self.log, self.run_dir)

    def execute(
        self,
        spec: dict[str, Any],
        plan: Plan,
        *,
        apply_commit: bool | None = None,
        publish: bool | None = None,
    ) -> RunReport:
        apply = bool(spec.get("input", {}).get("options", {}).get("apply_commit", False)) if apply_commit is None else apply_commit
        publish = bool(spec.get("input", {}).get("options", {}).get("publish_evidence", True)) if publish is None else publish
        ctx = RunContext(
            repo=self.repo,
            log=self.log,
            run_dir=self.run_dir,
            budget=self.budget,
            agents=self.agents,
            spec=spec,
            apply_commit=apply,
            publish=publish,
        )
        root_task = Task(
            id="root",
            goal=spec.get("goal", spec.get("source_text", "unspecified task")),
            agent="coordinator",
            depth=0,
            parent_id=None,
            input={"spec": spec},
            max_attempts=1 + self.budget.max_retries,
        )
        self.budget.add_task(root_task.id, None, 0)
        ctx.tasks.append(root_task)

        try:
            validate_plan(plan, self.budget, self.agents.keys())
            self._execute_ordered(plan, root_task, ctx)
        except (BudgetExceeded, PlanValidationError) as exc:
            root_task.status = "failed"
            root_task.error = str(exc)
            root_task.findings.append(
                Finding(agent="coordinator", severity="critical", title="Plan or budget rejected", detail=str(exc))
            )
            self.log.finding(root_task.id, "coordinator", root_task.findings[-1])

        report = self._build_report(spec, plan, ctx)
        report_path = self.run_dir / "report.json"

        def write_report() -> None:
            write_json(report_path, report.to_dict())
            markdown = self._report_markdown(report)
            (self.run_dir / "report.md").write_text(markdown, encoding="utf-8")

        write_report()
        if publish and (self.run_dir / "evidence.jsonl").exists():
            try:
                snapshot_root = self.repo.root / "agents" / "evidence"
                base_snapshot = snapshot_root / "runs" / self.run_dir.name
                snapshot = base_snapshot
                if snapshot.exists():
                    snapshot = snapshot_root / "runs" / f"{self.run_dir.name}-{uuid.uuid4().hex[:8]}"
                report.published_snapshot = str(snapshot)
                if report.published_snapshot not in report.evidence_files:
                    report.evidence_files.append(report.published_snapshot)
                write_report()
                published = self.log.publish_snapshot(
                    snapshot_root,
                    self.run_dir.name,
                    report.to_dict(),
                    snapshot_path=snapshot,
                )
                report.published_snapshot = published["snapshot"]
                write_report()
            except Exception as exc:  # publication must not hide the run result
                root_task.findings.append(
                    Finding(agent="coordinator", severity="medium", title="Evidence publication failed", detail=str(exc))
                )
                write_report()
        return report

    # ---------------------------------------------------------- execution
    def _execute_ordered(self, plan: Plan, root_task: Task, ctx: RunContext) -> None:
        """Execute the plan in dependency order, gating dependents on success.

        Tree edges imply parent-before-child; ``depends_on`` adds cross-branch
        constraints. A failed or blocked node blocks its descendants without
        executing them, while independent branches can still complete.
        """

        parent_by_id: dict[str, str | None] = {}
        depth_by_id: dict[str, int] = {}
        tasks_by_node: dict[str, Task] = {plan.root.id: root_task}
        blocked_nodes: set[str] = set()

        def index(node: Any, parent_id: str | None, depth: int) -> None:
            parent_by_id[node.id] = parent_id
            depth_by_id[node.id] = depth
            for child in node.children:
                index(child, node.id, depth + 1)

        index(plan.root, None, 0)

        def subtree(node_id: str) -> list[str]:
            node = plan.by_id()[node_id]
            result = [node_id]
            for child in node.children:
                result.extend(subtree(child.id))
            return result

        def make_task(node: Any) -> Task:
            parent_id = parent_by_id[node.id]
            parent_task = tasks_by_node[parent_id] if parent_id is not None else root_task
            task = self._make_task(node, parent_task, depth_by_id[node.id], ctx)
            tasks_by_node[node.id] = task
            ctx.tasks.append(task)
            return task

        def block_subtree(node_id: str, reason: str) -> None:
            blocked_nodes.update(subtree(node_id))
            task = tasks_by_node.get(node_id)
            if task is not None and task.status in {"pending", "running"}:
                task.status = "blocked"
                task.error = reason
                task.findings.append(
                    Finding(agent="coordinator", severity="high", title="Blocked", detail=reason)
                )
                self.log.finding(task.id, "coordinator", task.findings[-1])

        for node in execution_order(plan):
            if node is plan.root:
                continue
            if node.id in blocked_nodes:
                task = make_task(node)
                task.status = "blocked"
                task.error = "Blocked by an earlier dependency or failure."
                task.findings.append(
                    Finding(agent="coordinator", severity="high", title="Blocked", detail=task.error)
                )
                self.log.finding(task.id, "coordinator", task.findings[-1])
                continue

            task = make_task(node)
            unmet = [
                dependency
                for dependency in node.depends_on
                if tasks_by_node.get(dependency) is None
                or tasks_by_node[dependency].status != "succeeded"
            ]
            if unmet:
                block_subtree(node.id, "Unmet dependencies: " + ", ".join(unmet))
                continue

            self._run_task(task, node, ctx)
            if task.status == "failed":
                detail = task.error or (task.result.summary if task.result else "unknown error")
                block_subtree(node.id, f"Task failed: {detail}")

        failed = [task for task in ctx.tasks if task.status == "failed"]
        blocked = [task for task in ctx.tasks if task.status == "blocked"]
        if failed:
            root_task.status = "failed"
            root_task.error = f"{len(failed)} task(s) failed"
        elif blocked:
            root_task.status = "blocked"
            root_task.error = f"{len(blocked)} task(s) blocked"
        else:
            root_task.status = "succeeded"

    def _make_task(self, node: Any, parent_task: Task, depth: int, ctx: RunContext) -> Task:
        base = f"{parent_task.id}-{node.agent}-{node.id[-6:]}"
        task_id = base
        suffix = 1
        while any(task.id == task_id for task in ctx.tasks):
            suffix += 1
            task_id = f"{base}-{suffix}"
        self.budget.add_task(task_id, parent_task.id, depth)
        return Task(
            id=task_id,
            goal=node.goal,
            agent=node.agent,
            depth=depth,
            parent_id=parent_task.id,
            input=dict(node.input),
            max_attempts=1 + self.budget.max_retries,
        )

    def _run_task(self, task: Task, node: Any, ctx: RunContext) -> None:
        agent = self.agents.get(task.agent)
        if agent is None:
            task.status = "failed"
            task.error = f"no agent registered for {task.agent!r}"
            task.findings.append(Finding(agent=task.agent, severity="critical", title="Missing agent", detail=task.error))
            return
        task.status = "running"
        task.started_at = utc_now()
        while True:
            task.attempts += 1
            try:
                result = agent.run(task, ctx)
            except Exception as exc:  # noqa: BLE001 - a failing agent must not kill the run
                result = AgentResult(
                    agent=task.agent,
                    status="fail",
                    summary=f"{task.agent} raised {type(exc).__name__}: {exc}",
                    data={"error": str(exc)},
                )
                task.error = str(exc)
                task.findings.append(
                    Finding(agent=task.agent, severity="critical", title="Agent exception", detail=str(exc))
                )
                self.log.note(task.id, task.agent, "agent exception", error=str(exc))
            task.result = result
            ctx.results[task.id] = result
            self._record_attempt(task, result)
            self._store_review(task, result, ctx)
            if result.status != "fail":
                task.status = "succeeded"
                task.finished_at = utc_now()
                return
            # Failure: retry within budget, or mark failed.
            task.status = "failed"
            task.finished_at = utc_now()
            if task.attempts < task.max_attempts and self.budget.can_retry(task.id):
                self.budget.register_retry(task.id)
                task.input["retry_context"] = result.summary
                task.findings.append(
                    Finding(
                        agent=task.agent,
                        severity="medium",
                        title=f"Retry {task.attempts}/{task.max_attempts - 1}",
                        detail=result.summary,
                    )
                )
                self.log.note(task.id, task.agent, "retrying task", attempt=task.attempts, reason=result.summary)
                time.sleep(0.25)
                continue
            return

    def _record_attempt(self, task: Task, result: AgentResult) -> None:
        data = result.data or {}
        review = data.get("review")
        task.attempt_history.append(
            {
                "attempt": task.attempts,
                "status": result.status,
                "summary": result.summary,
                "commit": data.get("commit"),
                "commit_input": (task.input or {}).get("_commit_info"),
                "changed_files": data.get("changed_files"),
                "review_verdict": review.get("verdict") if isinstance(review, dict) else None,
            }
        )

    def _store_review(self, task: Task, result: AgentResult, ctx: RunContext) -> None:
        review_data = result.data.get("review")
        if isinstance(review_data, dict):
            try:
                review = review_from_dict(review_data)
                self.context_reviews[task.agent] = review
                ctx.reviews[task.agent] = review
            except Exception:
                pass

    @property
    def context_reviews(self) -> dict[str, Review]:
        if not hasattr(self, "_reviews"):
            self._reviews: dict[str, Review] = {}
        return self._reviews

    # ---------------------------------------------------------- reporting
    def _build_report(self, spec: dict[str, Any], plan: Plan, ctx: RunContext) -> RunReport:
        tasks = []
        for task in ctx.tasks:
            tasks.append(
                {
                    "id": task.id,
                    "agent": task.agent,
                    "goal": task.goal,
                    "depth": task.depth,
                    "parent_id": task.parent_id,
                    "status": task.status,
                    "attempts": task.attempts,
                    "max_attempts": task.max_attempts,
                    "attempt_history": task.attempt_history,
                    "blocked": task.status == "blocked",
                    "error": task.error,
                    "finding_count": len(task.findings),
                    "findings": [f.to_dict() for f in task.findings],
                    "evidence_count": len(task.evidence),
                    "command_count": len(task.commands),
                }
            )
        qa = self.context_reviews.get("qa")
        integrator = self.context_reviews.get("integrator")
        failed = [t for t in ctx.tasks if t.status == "failed"]
        blocked = [t for t in ctx.tasks if t.status == "blocked"]
        commit = None
        integrator_task = next((t for t in ctx.tasks if t.agent == "integrator" and t.result), None)
        if integrator_task and integrator_task.result:
            commit = integrator_task.result.data.get("commit")
        qa_task = next((t for t in ctx.tasks if t.agent == "qa" and t.result), None)
        tests = qa_task.result.data.get("tests", []) if qa_task and qa_task.result else []
        if failed:
            status = "failed"
        elif blocked:
            status = "blocked"
        elif qa is None or qa.verdict != "pass":
            status = "failed"
        elif integrator is not None and integrator.verdict != "pass":
            status = "needs_changes"
        elif ctx.apply_commit and commit is None:
            status = "ready_for_integration"
        else:
            status = "completed"

        changed = commit.get("paths", []) if commit else self.repo.changed_files()
        evidence_files = ["evidence.jsonl", "report.json", "report.md"]
        for path in sorted((self.run_dir / "artifacts").rglob("*")) if (self.run_dir / "artifacts").exists() else []:
            if path.is_file():
                evidence_files.append(str(path.relative_to(self.run_dir)))
        limitations = [
            "Host-side MVP only; no kernel-resident agent runtime or OS agent service is implemented.",
            "Hermes remains external to SAMCROS; the system does not run inside the kernel.",
            "Automated code generation/patch application is limited; changes require explicit allow-listed paths or human-approved patches.",
            "The graphical/desktop framebuffer profile is not headless-verified; CROW is the verified serial profile.",
            "Physical hardware, full monC v2, and production agent isolation are not implemented.",
        ]
        warnings = []
        for task in ctx.tasks:
            for finding in task.findings:
                if finding.severity in {"high", "critical", "medium"}:
                    warnings.append(f"{task.agent}: {finding.severity} - {finding.title}")
        # De-duplicate warnings.
        warnings = list(dict.fromkeys(warnings))
        return RunReport(
            schema="samcros-agent-run/1",
            task_id=spec.get("id", "unknown"),
            goal=spec.get("goal", spec.get("source_text", "")),
            status=status,
            created_at=utc_now(),
            finished_at=utc_now(),
            repo={
                "root": str(self.repo.root),
                "branch": self.repo.branch(),
                "head": self.repo.head(),
                "dirty_before": bool(spec.get("input", {}).get("repo_snapshot", {}).get("dirty")),
                "changed_files": self.repo.changed_files()[:200],
            },
            branch=self.repo.branch(),
            head=self.repo.head(),
            budget=self.budget.snapshot(),
            tasks=tasks,
            qa_review=qa,
            integrator_review=integrator,
            commit=commit,
            changed_files=changed,
            tests=tests,
            evidence_files=evidence_files,
            limitations=limitations,
            warnings=warnings,
        )

    def _report_markdown(self, report: RunReport) -> str:
        lines = [
            "# SAMCROS agent run report",
            "",
            f"- Task: `{report.task_id}`",
            f"- Status: **{report.status.upper()}**",
            f"- Branch: `{report.branch}` @ `{report.head[:12]}`",
            f"- Budget: {report.budget.get('tasks')}/20 tasks, depth {report.budget.get('max_depth_seen')}/3, "
            f"retries {sum(report.budget.get('retries', {}).values())}/2 per task",
            "",
            "## Tasks",
            "",
            "| Task | Agent | Status | Attempts | Findings | Commands |",
            "|---|---|---|---|---|---|",
        ]
        for task in report.tasks:
            lines.append(
                f"| `{task['id']}` | {task['agent']} | {task['status']} | {task['attempts']}/{task['max_attempts']} "
                f"| {task['finding_count']} | {task['command_count']} |"
            )
        lines.extend(["", "## QA review", ""])
        if report.qa_review:
            lines.append(f"**{report.qa_review.verdict.upper()}**: {report.qa_review.summary}")
            for check in report.qa_review.checks:
                lines.append(f"- {'PASS' if check.passed else 'FAIL'} - {check.name}: {check.detail}")
        else:
            lines.append("No QA review was recorded.")
        lines.extend(["", "## Integrator review", ""])
        if report.integrator_review:
            lines.append(f"**{report.integrator_review.verdict.upper()}**: {report.integrator_review.summary}")
        else:
            lines.append("No integrator review was recorded.")
        if report.commit:
            lines.extend(["", f"Commit: `{report.commit.get('commit')}` on `{report.commit.get('branch')}`"])
        if report.published_snapshot:
            lines.extend(["", "## Published snapshot", "", f"`{report.published_snapshot}`"])
        if report.changed_files:
            lines.extend(["", "## Changed files", ""])
            lines.extend(f"- `{path}`" for path in report.changed_files[:200])
        if report.warnings:
            lines.extend(["", "## Warnings", ""])
            lines.extend(f"- {warning}" for warning in report.warnings[:100])
        lines.extend(["", "## Known limitations", ""])
        lines.extend(f"- {item}" for item in report.limitations)
        lines.append("")
        return "\n".join(lines)


def run_spec(
    repo: Repository,
    spec: dict[str, Any],
    plan: Plan,
    run_dir: str | Path | None = None,
    *,
    agents: dict[str, Any] | None = None,
) -> RunReport:
    run_path = Path(run_dir) if run_dir else (repo.root / "agents" / "state" / "runs" / f"run-{utc_now().replace(':','').replace('-','')}")
    orch = Orchestrator(repo, run_path, agents=agents)
    return orch.execute(spec, plan)