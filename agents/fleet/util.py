"""Small shared helpers: IDs, JSON, hashes, redaction, subprocess results."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA = "samcros-fleet/1"


def utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def new_task_id(role: str) -> str:
    return f"{role}-{uuid.uuid4().hex[:12]}"


def new_run_id(kind: str = "run") -> str:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return f"{kind}-{stamp}-{uuid.uuid4().hex[:6]}"


def write_json(path: str | Path, payload: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def read_json(path: str | Path, default: Any = None) -> Any:
    path = Path(path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, OSError):
        return default


def sha256_file(path: str | Path, chunk: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while True:
            block = handle.read(chunk)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def truncate(text: str, limit: int = 12000) -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[: limit - 20] + f"\n... truncated ({len(text)} chars total) ..."


def redact(text: str, secret: str | None = None) -> str:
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


def secret_findings(*texts: str) -> list[str]:
    """Return labels for secret-shaped strings. Used by QA/security and evidence."""

    findings: list[str] = []
    patterns = {
        "private-key": r"BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY",
        "discord-token": r"(?i)discord[_-]?token\s*[=:]\s*\S{20,}",
        "api-key": r"(?i)\b(api[_-]?key|secret|token|password)\b\s*[=:]\s*\S{16,}",
        "github-token": r"\bgh[pousr]_[A-Za-z0-9]{20,}",
        "slack-token": r"\bxox[abpsr]-[A-Za-z0-9-]{10,}",
        "aws-key": r"\bAKIA[0-9A-Z]{16}\b",
    }
    for label, pattern in patterns.items():
        if re.search(pattern, "\n".join(texts), re.IGNORECASE):
            findings.append(label)
    return findings


@dataclass
class CommandResult:
    argv: list[str]
    returncode: int
    duration_s: float
    stdout: str
    stderr: str
    artifact: str | None = None
    ok: bool = False
    data: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "argv": self.argv,
            "returncode": self.returncode,
            "duration_s": round(self.duration_s, 3),
            "stdout": truncate(self.stdout, 20000),
            "stderr": truncate(self.stderr, 20000),
            "artifact": self.artifact,
            "ok": self.ok,
            "data": self.data,
        }


def run_command(
    argv: Sequence[str],
    *,
    cwd: str | Path | None = None,
    timeout: float = 300,
    env: Mapping[str, str] | None = None,
    artifact: str | Path | None = None,
    redact_secret: str | None = None,
) -> CommandResult:
    """Run a command, optionally tee-ing combined output to an artifact file."""

    import subprocess

    argv_list = shlex.split(argv) if isinstance(argv, str) else [str(a) for a in argv]
    started = time.time()
    artifact_path = Path(artifact) if artifact else None
    if artifact_path:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
    env_dict = os.environ.copy()
    if env:
        env_dict.update({k: str(v) for k, v in env.items()})
    try:
        proc = subprocess.run(
            argv_list,
            cwd=str(cwd) if cwd else None,
            env=env_dict,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
        stdout, stderr, returncode = proc.stdout, proc.stderr, proc.returncode
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = exc.stderr or ""
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        returncode = 124
        timed_out = True
    except FileNotFoundError as exc:
        stdout, stderr, returncode = "", str(exc), 127
        timed_out = False
    except OSError as exc:
        stdout, stderr, returncode = "", str(exc), 126
        timed_out = False

    duration = time.time() - started
    if artifact_path:
        artifact_path.parent.mkdir(parents=True, exist_ok=True)
        artifact_path.write_text(
            f"$ {' '.join(argv_list)}\n(cwd: {cwd or '.'})\n"
            f"exit: {returncode}{' (timeout)' if timed_out else ''}\n"
            f"duration: {duration:.3f}s\n\n--- stdout ---\n{stdout}\n--- stderr ---\n{stderr}\n",
            encoding="utf-8",
        )
    return CommandResult(
        argv=argv_list,
        returncode=returncode,
        duration_s=duration,
        stdout=redact(stdout, redact_secret),
        stderr=redact(stderr, redact_secret),
        artifact=str(artifact_path) if artifact_path else None,
        ok=(returncode == 0 and not timed_out),
        data={"timed_out": timed_out},
    )


def git(repo: str | Path, *args: str, timeout: float = 60, check: bool = False) -> CommandResult:
    return run_command(["git", "-C", str(repo), *args], timeout=timeout)


def git_output(repo: str | Path, *args: str, timeout: float = 60) -> str:
    result = git(repo, *args, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {result.stderr.strip()}")
    return result.stdout


def human_seconds(seconds: float) -> str:
    seconds = float(seconds)
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, rem = divmod(int(seconds), 60)
    if minutes < 60:
        return f"{minutes}m {rem:02d}s"
    hours, rem = divmod(minutes, 60)
    return f"{hours}h {rem:02d}m"