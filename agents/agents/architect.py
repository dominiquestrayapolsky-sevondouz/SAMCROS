"""Architect agent: turn a repository-aware task into a bounded plan."""

from __future__ import annotations

from typing import Any

from ..budget import RunBudget
from ..models import AgentResult, Finding
from ..plan import Plan, PlanNode
from ..repo import Repository
from .base import Agent


KNOWN_AGENTS = {"architect", "kernel", "monc", "crow", "builder", "qa", "integrator"}


class ArchitectAgent(Agent):
    name = "architect"
    role = "Plans task decomposition, acceptance criteria, and agent assignment."
    allowed_commands: tuple[str, ...] = ()

    def _opts(self, task: Any) -> dict[str, Any]:
        opts = dict((task.input or {}).get("options", {}) or {})
        for key in ("apply_commit", "paths", "boot", "rebuild_iso"):
            if key in (task.input or {}):
                opts[key] = task.input[key]
        return opts

    def plan(self, task: Any, budget: RunBudget, repo: Repository) -> Plan:
        opts = self._opts(task)
        text = f"{task.goal} {task.input.get('why', '')}".lower()
        if any(word in text for word in ("verify", "build", "test", "boot", "audit", "ci", "status", "evidence")):
            return self._verification_plan(task, budget, repo, opts)
        if any(word in text for word in ("implement", "add", "fix", "create", "change", "document", "update")):
            return self._implementation_plan(task, budget, repo, opts)
        return self._generic_plan(task, budget, repo, opts)

    def run(self, task: Any, context: Any) -> AgentResult:
        budget = context.budget
        plan = self.plan(task, budget, self.repo)
        task.findings.append(
            Finding(
                agent=self.name,
                severity="info",
                title="Plan validated against recursion limits",
                detail=(
                    f"{plan.stats['nodes']} nodes, max depth {plan.stats['max_depth']}, "
                    f"agents={sorted(plan.stats['by_agent'])}"
                ),
            )
        )
        self.log.note(task.id, self.name, "plan created", plan=plan.to_dict())
        return self.result(
            task,
            "ok",
            f"Plan created with {plan.stats['nodes']} nodes and max depth {plan.stats['max_depth']}",
            data={"plan": plan.to_dict()},
        )

    # ------------------------------------------------------------ plans
    def _link_dependencies(self, plan: Plan) -> Plan:
        """Encode verifier -> QA -> integrator edges for the standard plans."""

        nodes = plan.by_id()
        qa = next((node for node in nodes.values() if node.agent == "qa"), None)
        integrator = next((node for node in nodes.values() if node.agent == "integrator"), None)
        verifiers = [
            node
            for node in nodes.values()
            if node.agent in {"kernel", "monc", "crow", "builder"}
        ]
        if qa is not None:
            qa.depends_on = [node.id for node in verifiers]
        if integrator is not None and qa is not None:
            integrator.depends_on = [qa.id]
        return plan

    def _verification_plan(self, task: Any, budget: RunBudget, repo: Repository, opts: dict[str, Any] | None = None) -> Plan:
        opts = opts or {}
        boot = bool(opts.get("boot", True))
        rebuild_iso = bool(opts.get("rebuild_iso", False))
        apply_commit = bool(opts.get("apply_commit", False))
        paths = list(opts.get("paths") or [])
        root = PlanNode(
            agent="coordinator",
            goal="Coordinate independent verification and integration",
            children=[
                PlanNode(
                    agent="kernel",
                    goal="Verify kernel build and ELF/Multiboot2 validation",
                    input={"build": True, "validate": True},
                ),
                PlanNode(
                    agent="monc",
                    goal="Verify monC Python, Rust, and C ABI compatibility",
                    input={},
                ),
                PlanNode(
                    agent="crow",
                    goal="Verify CROW assembler tests and assemble examples/hello.crow",
                    input={},
                ),
                PlanNode(
                    agent="builder",
                    goal="Verify build tools, ISO artifact, profiles, and GRUB default",
                    input={"rebuild_iso": rebuild_iso},
                ),
                PlanNode(
                    agent="qa",
                    goal="Run the independent full test suite and CROW boot smoke test",
                    input={
                        "boot": boot,
                        "rebuild_iso": False,
                        "boot_attempts": int(opts.get("boot_attempts", 2)),
                    },
                    children=[
                        PlanNode(
                            agent="integrator",
                            goal="Review evidence and commit only allow-listed paths on a feature branch",
                            input={
                                "apply_commit": apply_commit,
                                "paths": paths,
                                "qa_verdict": "pass",
                            },
                        )
                    ],
                ),
            ],
        )
        plan = Plan(
            root_goal=task.goal,
            root=root,
            acceptance=[
                "Every planned command exits 0 or is explicitly recorded as an expected environment limitation",
                "QA review verdict is pass",
                "Evidence is recorded for commands, findings, reviews, and any commit",
                "No secrets appear in evidence, patches, or commit messages",
                "No merge, push, deploy, destructive git operation, or privileged system change occurs",
                "A commit, when requested, covers only allow-listed paths on a non-protected feature branch",
                "When boot is requested, the CROW profile reaches a prompt with no FATAL and passes timer/fault/heap checks",
            ],
            risks=[
                "Build tooling, QEMU, or cross-compilers may be missing",
                "The headless framebuffer/desktop profile is not boot-verified; CROW is the verified headless profile",
                "Unrelated user changes can block a commit and must be preserved, not overwritten",
                "The 20-task, 5-child, depth-3, and 2-retry limits may stop an oversized plan",
            ],
            metadata={"mode": "verification", "repo_head": repo.head()},
        )
        return self._link_dependencies(plan)

    def _implementation_plan(self, task: Any, budget: RunBudget, repo: Repository, opts: dict[str, Any] | None = None) -> Plan:
        opts = opts or {}
        apply_commit = bool(opts.get("apply_commit", False))
        paths = list(opts.get("paths") or [])
        root = PlanNode(
            agent="coordinator",
            goal="Coordinate inspection, verification, and integration of the requested change",
            children=[
                PlanNode(
                    agent="kernel",
                    goal="Inspect kernel build and behavior relevant to the change",
                    input={"build": False, "validate": False},
                ),
                PlanNode(
                    agent="monc",
                    goal="Inspect monC behavior and compatibility relevant to the change",
                    input={},
                ),
                PlanNode(
                    agent="crow",
                    goal="Inspect CROW behavior and assembler output relevant to the change",
                    input={},
                ),
                PlanNode(
                    agent="builder",
                    goal="Inspect build inputs, profiles, and artifact state relevant to the change",
                    input={"rebuild_iso": bool(task.input.get("rebuild_iso", False))},
                ),
                PlanNode(
                    agent="qa",
                    goal="Run the independent full test suite and boot smoke test when requested",
                    input={
                        "boot": bool(task.input.get("boot", False)),
                        "rebuild_iso": False,
                        "boot_attempts": int(opts.get("boot_attempts", 2)),
                    },
                    children=[
                        PlanNode(
                            agent="integrator",
                            goal="Review evidence and commit only allow-listed paths on a feature branch",
                            input={
                                "apply_commit": apply_commit,
                                "paths": paths,
                                "qa_verdict": "pass",
                            },
                        )
                    ],
                ),
            ],
        )
        plan = Plan(
            root_goal=task.goal,
            root=root,
            acceptance=[
                "Relevant code and documentation are inspected; assumptions are explicit",
                "The requested change is not applied unless a human-approved patch or explicit new-file task is provided",
                "QA review verdict is pass before any commit",
                "Evidence records commands, findings, and review outcomes",
                "No secrets, destructive git operations, merges, pushes, or deploys",
                "Any commit covers only allow-listed paths on a feature branch",
            ],
            risks=[
                "Automated code generation is out of scope for this MVP; the system reports findings and proposed patches rather than silently rewriting user work",
                "A change may require a human decision outside the agent limits",
            ],
            metadata={"mode": "implementation", "repo_head": repo.head()},
        )
        return self._link_dependencies(plan)

    def _generic_plan(self, task: Any, budget: RunBudget, repo: Repository, opts: dict[str, Any] | None = None) -> Plan:
        opts = opts or {}
        apply_commit = bool(opts.get("apply_commit", False))
        paths = list(opts.get("paths") or [])
        root = PlanNode(
            agent="coordinator",
            goal="Coordinate inspection, verification, and integration",
            children=[
                PlanNode(
                    agent="qa",
                    goal="Run available checks and record an evidence-backed assessment",
                    input={
                        "boot": bool(task.input.get("boot", False)),
                        "rebuild_iso": False,
                        "boot_attempts": int(opts.get("boot_attempts", 2)),
                    },
                    children=[
                        PlanNode(
                            agent="integrator",
                            goal="Review evidence and commit only allow-listed paths on a feature branch",
                            input={
                                "apply_commit": apply_commit,
                                "paths": paths,
                                "qa_verdict": "pass",
                            },
                        )
                    ],
                )
            ],
        )
        plan = Plan(
            root_goal=task.goal,
            root=root,
            acceptance=[
                "Available checks are run and their real results are recorded",
                "QA review verdict is pass before any commit",
                "Evidence and changed-file lists are complete",
                "No secrets, destructive git operations, merges, pushes, or deploys",
            ],
            risks=["The task may be outside the built-in agent capabilities; the result will say so rather than fabricate success"],
            metadata={"mode": "generic", "repo_head": repo.head()},
        )
        return self._link_dependencies(plan)