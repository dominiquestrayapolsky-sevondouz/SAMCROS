"""Immutable-enough data models for task execution and evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .util import SCHEMA, utc_now


@dataclass
class CommandResult:
    argv: list[str]
    returncode: int
    duration_s: float
    stdout: str
    stderr: str
    artifact: str | None = None
    ok: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "argv": self.argv,
            "returncode": self.returncode,
            "duration_s": round(self.duration_s, 3),
            "stdout": self.stdout,
            "stderr": self.stderr,
            "artifact": self.artifact,
            "ok": self.ok,
        }


@dataclass
class Evidence:
    id: str
    ts: str
    task_id: str
    agent: str
    kind: str
    summary: str
    command: list[str] | None = None
    returncode: int | None = None
    artifact: str | None = None
    sha256: str | None = None
    output: str | None = None
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "id": self.id,
            "ts": self.ts,
            "task_id": self.task_id,
            "agent": self.agent,
            "kind": self.kind,
            "summary": self.summary,
            "command": self.command,
            "returncode": self.returncode,
            "artifact": self.artifact,
            "sha256": self.sha256,
            "output": self.output,
            "data": self.data,
        }


@dataclass
class Finding:
    agent: str
    severity: str  # info, low, medium, high, critical
    title: str
    detail: str
    evidence_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agent": self.agent,
            "severity": self.severity,
            "title": self.title,
            "detail": self.detail,
            "evidence_ids": self.evidence_ids,
        }


@dataclass
class AgentResult:
    agent: str
    status: str  # ok, warn, fail
    summary: str
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Task:
    id: str
    goal: str
    agent: str
    depth: int
    parent_id: str | None
    input: dict[str, Any] = field(default_factory=dict)
    status: str = "pending"  # pending, running, succeeded, failed, blocked
    attempts: int = 0
    max_attempts: int = 3
    findings: list[Finding] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    commands: list[CommandResult] = field(default_factory=list)
    result: AgentResult | None = None
    error: str | None = None
    started_at: str | None = None
    finished_at: str | None = None
    attempt_history: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status in {"succeeded", "blocked"} and self.result is not None and self.result.status != "fail"

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "goal": self.goal,
            "agent": self.agent,
            "depth": self.depth,
            "parent_id": self.parent_id,
            "input": self.input,
            "status": self.status,
            "attempts": self.attempts,
            "max_attempts": self.max_attempts,
            "findings": [f.to_dict() for f in self.findings],
            "evidence": [e.to_dict() for e in self.evidence],
            "commands": [c.to_dict() for c in self.commands],
            "result": self.result.to_dict() if self.result else None,
            "error": self.error,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "attempt_history": self.attempt_history,
        }


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class Review:
    verdict: str  # pass, fail, needs_changes
    checks: list[Check]
    summary: str
    evidence: list[Evidence] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "checks": [c.__dict__ for c in self.checks],
            "summary": self.summary,
            "evidence": [e.to_dict() for e in self.evidence],
        }


@dataclass
class RunReport:
    schema: str
    task_id: str
    goal: str
    status: str
    created_at: str
    finished_at: str
    repo: dict[str, Any]
    branch: str
    head: str
    budget: dict[str, Any]
    tasks: list[dict[str, Any]]
    qa_review: Review | None
    integrator_review: Review | None
    commit: dict[str, Any] | None
    changed_files: list[str]
    tests: list[dict[str, Any]]
    evidence_files: list[str]
    limitations: list[str]
    warnings: list[str]
    published_snapshot: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "task_id": self.task_id,
            "goal": self.goal,
            "status": self.status,
            "created_at": self.created_at,
            "finished_at": self.finished_at,
            "repo": self.repo,
            "branch": self.branch,
            "head": self.head,
            "budget": self.budget,
            "tasks": self.tasks,
            "qa_review": self.qa_review.to_dict() if self.qa_review else None,
            "integrator_review": self.integrator_review.to_dict() if self.integrator_review else None,
            "commit": self.commit,
            "changed_files": self.changed_files,
            "tests": self.tests,
            "evidence_files": self.evidence_files,
            "limitations": self.limitations,
            "warnings": self.warnings,
            "published_snapshot": self.published_snapshot,
        }