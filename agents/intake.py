"""Repository-aware task intake.

Intake is read-only. It records the task, the repository context, suggested
agents, risk, and safety constraints. Execution is a separate explicit step.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .errors import SafetyViolation
from .repo import Repository
from .util import utc_now

FORBIDDEN_PATTERNS = [
    r"\bforce(?:-| )?push\b",
    r"\bpush\b[^\n]{0,40}\-\-force",
    r"\bmerge\b[^\n]{0,40}\binto\b[^\n]{0,40}\bmain\b",
    r"\bdeploy\b[^\n]{0,40}\bproduction\b",
    r"\brm\s+-rf\b",
    r"\bdelete\b[^\n]{0,40}\brepository\b",
    r"\bdrop\b[^\n]{0,40}\bdatabase\b",
    r"\bformat\b[^\n]{0,40}\bdisk\b",
    r"\bsudo\b",
    r"\bchmod\s+777\b",
    r"\bcurl\b[^\n]{0,80}\|\s*(?:ba)?sh\b",
    r"\bexfiltrate\b",
    r"\breset\s+--hard\b",
    r"\bclean\s+-fdx\b",
    r"\boverwrite\b[^\n]{0,40}\buser work\b",
]

PROHIBITION_RE = re.compile(r"\b(?:never|do not|don't|must not|without)\b", re.I)


@dataclass
class TaskSpec:
    id: str
    goal: str
    source_text: str
    risk: str
    suggested_agents: list[str]
    allowed_paths: list[str]
    input: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "goal": self.goal,
            "source_text": self.source_text,
            "risk": self.risk,
            "suggested_agents": self.suggested_agents,
            "allowed_paths": self.allowed_paths,
            "input": self.input,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TaskSpec":
        return cls(
            id=data["id"],
            goal=data["goal"],
            source_text=data.get("source_text", data["goal"]),
            risk=data.get("risk", "medium"),
            suggested_agents=data.get("suggested_agents", []),
            allowed_paths=data.get("allowed_paths", []),
            input=data.get("input", {}),
            created_at=data.get("created_at", utc_now()),
        )


def _has_prohibition(text: str, pattern: str) -> bool:
    match = re.search(pattern, text, re.I)
    if not match:
        return False
    prefix = text[max(0, match.start() - 40):match.start()]
    return bool(PROHIBITION_RE.search(prefix))


def detect_forbidden(text: str) -> str | None:
    for pattern in FORBIDDEN_PATTERNS:
        if _has_prohibition(text, pattern):
            continue
        if re.search(pattern, text, re.I):
            return pattern
    return None


def detect_agents(text: str) -> list[str]:
    lowered = text.lower()
    agents: list[str] = ["architect"]
    rules = {
        "kernel": ("kernel", "pmm", "heap", "gdt", "idt", "pic", "pit", "qemu", "boot", "iso", "elf", "multiboot"),
        "monc": ("monc", "rust", "abi", "cargo", "anchor", "ternary"),
        "crow": ("crow", "assembler", "bytecode", "isa"),
        "builder": ("builder", "build", "makefile", "grub", "profile", "toolchain", "artifact"),
        "qa": ("test", "verify", "qa", "review", "evidence", "acceptance"),
        "integrator": ("commit", "integrate", "patch", "changed file", "handover"),
    }
    for agent, keywords in rules.items():
        if any(keyword in lowered for keyword in keywords):
            agents.append(agent)
    # Preserve order, remove duplicates, keep the architect first.
    return list(dict.fromkeys(agents))


def allowed_paths_for(text: str) -> list[str]:
    lowered = text.lower()
    paths: list[str] = []
    if any(k in lowered for k in ("kernel", "pmm", "heap", "gdt", "idt", "pic", "pit", "multiboot", "qemu", "boot")):
        paths.extend(["kernel", "boot/grub", "Makefile"])
    if any(k in lowered for k in ("monc", "rust", "cargo", "abi", "anchor", "ternary")):
        paths.extend(["monc", "crates/monc-core", "interfaces/monc", "tools/monc.py", "tests/test_monc.py"])
    if any(k in lowered for k in ("crow", "assembler", "bytecode", "isa")):
        paths.extend(["crow", "tools/crowasm.py", "docs/CROW_ISA.md", "examples/hello.crow"])
    if any(k in lowered for k in ("builder", "build", "makefile", "grub", "profile", "toolchain", "artifact")):
        paths.extend(["Makefile", "boot/grub", "system/profiles", "docs/BUILD_STATUS.md"])
    if any(k in lowered for k in ("test", "verify", "qa", "review", "evidence", "acceptance")):
        paths.extend(["tests", "docs"])
    # The agent system itself lives here.
    paths.extend(["agents", "docs/AGENT_SYSTEM.md", "docs/AGENT_SYSTEM_STARTUP.md"])
    # Deduplicate while preserving order.
    return list(dict.fromkeys(paths))


def intake_task(text: str, repo: Repository, **options: Any) -> TaskSpec:
    """Create a read-only task specification from user text and repository state."""

    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        raise ValueError("task text is empty")
    if len(cleaned) > 8000:
        raise ValueError("task text is too long (max 8000 characters)")

    forbidden = detect_forbidden(cleaned)
    if forbidden:
        raise SafetyViolation(
            "task intent matches a forbidden or destructive pattern; refusing to intake "
            f"({forbidden}). Rephrase without requesting force-push, merge-to-main, deploy, "
            "mass deletion, privilege escalation, or similar actions."
        )

    risk = "low"
    if any(word in cleaned.lower() for word in ("deploy", "production", "force push", "merge", "privilege", "sudo")):
        risk = "high"
    elif any(word in cleaned.lower() for word in ("kernel", "boot", "iso", "commit", "modify", "update", "fix")):
        risk = "medium"

    suggested = detect_agents(cleaned)
    paths = allowed_paths_for(cleaned)
    # Explicit commit paths from the caller, if any, are kept separate from
    # inspection scope and never inferred from keywords.
    commit_paths = [str(p) for p in (options.get("paths") or [])]
    input_data = {
        "source_text": cleaned,
        "options": {
            "apply_commit": bool(options.get("apply_commit", False)),
            "paths": commit_paths,
            "boot": bool(options.get("boot", True)),
            "rebuild_iso": bool(options.get("rebuild_iso", False)),
            "boot_attempts": max(1, int(options.get("boot_attempts", 2))),
            "publish_evidence": bool(options.get("publish_evidence", True)),
        },
        "repo_snapshot": {
            "branch": repo.branch(),
            "head": repo.head(),
            "dirty": not repo.is_clean(),
            "changed_files": repo.changed_files()[:50],
            "make_targets": repo.make_targets(),
            "inventory": repo.inventory(),
        },
        "constraints": [
            "Never overwrite user work or unrelated changes.",
            "No merge, push, deploy, amend, reset, clean, or checkout --discard operations.",
            "No secrets in logs, patches, evidence, or commit messages.",
            "No system changes, package installs, or privilege escalation without explicit human approval.",
            "Validation is not authorization; AI suggestions never grant permissions.",
            "Hermes remains external to the SAMCROS OS.",
            "Respect the recursion limits: depth 3, 5 children per task, 20 total tasks, 2 retries.",
        ],
    }

    digest = hashlib.sha256(f"{cleaned}|{utc_now()}".encode("utf-8")).hexdigest()[:12]
    return TaskSpec(
        id=f"task-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{digest}",
        goal=cleaned,
        source_text=cleaned,
        risk=risk,
        suggested_agents=suggested,
        allowed_paths=paths,
        input=input_data,
    )