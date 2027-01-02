"""Shared agent behavior: command allow-listing, evidence, and findings."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable, Sequence

from ..errors import SafetyViolation
from ..evidence import EvidenceLog
from ..models import AgentResult, CommandResult, Evidence, Finding
from ..repo import Repository
from ..util import run_command, safe_name

if TYPE_CHECKING:
    from ..orchestrator import RunContext


class Agent:
    name = "base"
    role = "base agent"
    # Executables this agent may invoke. Subcommands are chosen by the agent
    # implementation and logged; the plan is the human-visible authorization.
    allowed_commands: tuple[str, ...] = ()

    def __init__(
        self,
        repo: Repository,
        log: EvidenceLog,
        run_dir: str | Path,
        *,
        default_timeout: int = 120,
    ) -> None:
        self.repo = repo
        self.log = log
        self.run_dir = Path(run_dir).resolve()
        self.default_timeout = default_timeout

    # ---------------------------------------------------------- helpers
    def _artifact_dir(self, task_id: str) -> Path:
        path = self.run_dir / "artifacts" / safe_name(task_id, "task")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def command(
        self,
        task: Any,
        argv: Sequence[str],
        *,
        timeout: int | None = None,
        allowed: Iterable[str] | None = None,
        summary: str | None = None,
    ) -> CommandResult:
        argv_list = [str(a) for a in argv]
        if not argv_list:
            raise SafetyViolation("empty command")
        executable = Path(argv_list[0]).name
        permitted = set(allowed if allowed is not None else self.allowed_commands)
        if executable not in permitted:
            raise SafetyViolation(
                f"agent {self.name} is not allowed to run {executable!r}; "
                f"allowed: {sorted(permitted)}"
            )
        result = run_command(
            argv_list,
            cwd=self.repo.root,
            timeout=timeout or self.default_timeout,
            artifact_dir=self._artifact_dir(task.id),
            label=f"{self.name}-{task.id}",
        )
        self.log_command(task, result, summary=summary)
        return result

    def log_command(
        self,
        task: Any,
        result: CommandResult,
        *,
        summary: str | None = None,
    ) -> None:
        task.commands.append(result)
        entry = self.log.command(
            task.id,
            self.name,
            result,
            summary=summary,
            artifact_root=self.run_dir,
        )
        task.evidence.append(
            Evidence(
                id=entry["id"],
                ts=entry["ts"],
                task_id=task.id,
                agent=self.name,
                kind="command",
                summary=entry["summary"],
                command=result.argv,
                returncode=result.returncode,
                artifact=entry.get("artifact"),
                sha256=entry.get("sha256"),
                output=entry.get("output"),
            )
        )

    def read(self, relative: str, max_bytes: int = 300_000) -> str:
        return self.repo.read_text(relative, max_bytes=max_bytes)

    def grep(
        self,
        pattern: str,
        paths: Iterable[str] | None = None,
        file_glob: str | None = None,
        max_matches: int = 50,
    ) -> list[dict[str, object]]:
        return self.repo.grep(pattern, paths=paths, file_glob=file_glob, max_matches=max_matches)

    def finding(
        self,
        task: Any,
        severity: str,
        title: str,
        detail: str,
        evidence_ids: Iterable[str] | None = None,
    ) -> Finding:
        finding = Finding(
            agent=self.name,
            severity=severity,
            title=title,
            detail=detail,
            evidence_ids=list(evidence_ids or []),
        )
        task.findings.append(finding)
        self.log.finding(task.id, self.name, finding)
        return finding

    def info(self, task: Any, title: str, detail: str) -> Finding:
        return self.finding(task, "info", title, detail)

    def warn(self, task: Any, title: str, detail: str) -> Finding:
        return self.finding(task, "medium", title, detail)

    def fail(self, task: Any, title: str, detail: str) -> Finding:
        return self.finding(task, "high", title, detail)

    def result(
        self,
        task: Any,
        status: str,
        summary: str,
        *,
        data: dict[str, Any] | None = None,
    ) -> AgentResult:
        if status not in {"ok", "warn", "fail"}:
            raise ValueError(f"invalid agent result status {status!r}")
        return AgentResult(agent=self.name, status=status, summary=summary, data=data or {})

    # ---------------------------------------------------------- runner
    def run(self, task: Any, context: "RunContext") -> AgentResult:  # pragma: no cover
        raise NotImplementedError(f"{self.name} does not implement run()")