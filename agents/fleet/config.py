"""Persistent Sourcery-style fleet configuration and safety limits.

The fleet is host-side tooling. It never runs in the SAMCROS kernel, never
grants kernel privileges, and never treats a build or test result as
authorization to touch protected paths.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FLEET_ROOT = Path(os.environ.get("SAMCROS_FLEET_ROOT", "/root/.hermes/fleet")).resolve()
REPO = Path(os.environ.get("SAMCROS_REPO", "/root/projects/SAMCROS")).resolve()
DB_PATH = FLEET_ROOT / "fleet.db"
WORKTREE_ROOT = FLEET_ROOT / "worktrees"
RUN_ROOT = FLEET_ROOT / "runs"
EVIDENCE_ROOT = FLEET_ROOT / "evidence"
LOG_ROOT = FLEET_ROOT / "logs"
STATE_ROOT = FLEET_ROOT / "state"

# Paths the agents may write. Everything else is a hard refusal.
ALLOWED_WRITERS = (
    "agents/fleet/",
    "tests/",
    "docs/",
)

# Protected areas: even a human-approved patch must not be applied by the fleet.
PROTECTED_PREFIXES = (
    "kernel/",
    "crates/monc-core/",
    "boot/grub/",
    "build/",
)
PROTECTED_SUFFIXES = (".iso", ".img", ".elf")

# Roles and their default worker counts.
ROLES = ("architect", "coder", "reviewer", "qa", "security")
DEFAULT_WORKERS = {
    "architect": 1,
    "coder": 2,
    "reviewer": 1,
    "qa": 1,
    "security": 1,
}

# Run modes.
MODE_PROTOTYPE = "prototype"  # architect + coder only
MODE_FULL = "full"            # all five roles

SCHEMA = "samcros-fleet/1"
QUEUE_SCHEMA = 1

# Conservative defaults; the supervisor can override per process.
LEASE_TTL_S = float(os.environ.get("FLEET_LEASE_TTL", "25"))
HEARTBEAT_S = float(os.environ.get("FLEET_HEARTBEAT", "5"))
WORKER_IDLE_S = float(os.environ.get("FLEET_IDLE", "1"))
REAP_INTERVAL_S = float(os.environ.get("FLEET_REAP", "3"))
MAX_TASKS = int(os.environ.get("FLEET_MAX_TASKS", "200"))
MAX_DEPTH = int(os.environ.get("FLEET_MAX_DEPTH", "4"))
MAX_FIXES_PER_RUN = int(os.environ.get("FLEET_MAX_FIXES", "2"))
COMMAND_TIMEOUT_S = float(os.environ.get("FLEET_CMD_TIMEOUT", "300"))
BOOT_ATTEMPTS = int(os.environ.get("FLEET_BOOT_ATTEMPTS", "2"))
FULL_SUITE_CMD = os.environ.get("FLEET_FULL_TEST_CMD", "python3 -m unittest discover -s tests -v")


@dataclass(frozen=True)
class RoleSpec:
    name: str
    title: str
    owns_patch: bool
    runs_tests: bool


ROLE_SPECS = {
    "architect": RoleSpec("architect", "Architect / planner", owns_patch=False, runs_tests=False),
    "coder": RoleSpec("coder", "Coder / patch applier", owns_patch=True, runs_tests=True),
    "reviewer": RoleSpec("reviewer", "Reviewer / diff reviewer", owns_patch=False, runs_tests=False),
    "qa": RoleSpec("qa", "QA / independent test runner", owns_patch=False, runs_tests=True),
    "security": RoleSpec("security", "Security / safety scanner", owns_patch=False, runs_tests=False),
}


def role_enabled(role: str, roles: tuple[str, ...] | list[str] | set[str]) -> bool:
    return role in set(roles)


def normalize_roles(roles: str | sequence[str] | None, mode: str = MODE_FULL) -> tuple[str, ...]:
    if roles is None:
        return ROLE_SPECS and tuple(ROLES) if mode == MODE_FULL else ("architect", "coder")
    if isinstance(roles, str):
        roles = [part.strip() for part in roles.split(",") if part.strip()]
    cleaned = tuple(dict.fromkeys(str(r) for r in roles))
    unknown = [r for r in cleaned if r not in ROLE_SPECS]
    if unknown:
        raise ValueError(f"unknown roles: {unknown}; expected {list(ROLE_SPECS)}")
    if not cleaned:
        raise ValueError("at least one role is required")
    if "architect" not in cleaned:
        raise ValueError("every run must include an architect")
    return cleaned


def utc_epoch() -> float:
    import time

    return time.time()


def redact_text(text: str, secret: str | None = None) -> str:
    """Best-effort redaction for logs and evidence.

    The fleet never receives real tokens in its own files; this is a second
    net for accidentally captured credentials.
    """

    import re

    if not text:
        return ""
    out = text
    patterns = (
        r"(?i)(discord[_-]?token\s*[=:]\s*)(\S+)",
        r"(?i)(bearer\s+)([A-Za-z0-9._-]{20,})",
        r"(?i)(api[_-]?key\s*[=:]\s*)(\S+)",
        r"(?i)(password\s*[=:]\s*)(\S+)",
        r"BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY[\s\S]*?END (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY",
    )
    def _replace(match: re.Match[str]) -> str:
        groups = match.groups()
        return (groups[0] + "<redacted>") if groups else "<redacted>"

    for pattern in patterns:
        out = re.sub(pattern, _replace, out)
    if secret:
        out = out.replace(secret, "<redacted>")
    return out


def ensure_dirs() -> None:
    for path in (FLEET_ROOT, WORKTREE_ROOT, RUN_ROOT, EVIDENCE_ROOT, LOG_ROOT, STATE_ROOT):
        path.mkdir(parents=True, exist_ok=True)


def run_dir(run_id: str) -> Path:
    ensure_dirs()
    path = RUN_ROOT / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def evidence_dir(run_id: str) -> Path:
    path = EVIDENCE_ROOT / "runs" / run_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_path(name: str) -> Path:
    ensure_dirs()
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
    return LOG_ROOT / f"{safe}.log"


def repo_is_clean(repo: Path | None = None) -> tuple[bool, str]:
    import subprocess

    repo = Path(repo or REPO)
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo), "status", "--porcelain"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=10,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"could not read git status: {exc}"
    return (out.strip() == ""), out.strip()


def base_commit(repo: Path | None = None) -> str:
    import subprocess

    repo = Path(repo or REPO)
    return subprocess.check_output(
        ["git", "-C", str(repo), "rev-parse", "HEAD"], text=True, timeout=10
    ).strip()


def allowed_path(path: str) -> bool:
    """True when a repo-relative path may be written by an agent."""

    normalized = path.replace("\\", "/").lstrip("./")
    if normalized.startswith(("/", "../")) or ".." in normalized.split("/"):
        return False
    if any(normalized == p.rstrip("/") or normalized.startswith(p) for p in PROTECTED_PREFIXES):
        return False
    if normalized.endswith(PROTECTED_SUFFIXES):
        return False
    return any(normalized == p.rstrip("/") or normalized.startswith(p) for p in ALLOWED_WRITERS)


def protected_path(path: str) -> bool:
    normalized = path.replace("\\", "/").lstrip("./")
    return any(normalized == p.rstrip("/") or normalized.startswith(p) for p in PROTECTED_PREFIXES) or normalized.endswith(
        PROTECTED_SUFFIXES
    )


def env_roles() -> tuple[str, ...]:
    raw = os.environ.get("FLEET_ROLES")
    return normalize_roles(raw) if raw else ("architect", "coder", "reviewer", "qa", "security")