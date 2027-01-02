"""Small, dependency-free helpers for the agent system.

The helpers deliberately avoid shells, environment dumps, and unredacted logs.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA = "samcros-agent-system/1"

_SECRET_ENV_RE = re.compile(r"(token|secret|password|passwd|api[_-]?key|credential|private[_-]?key)", re.I)
_REDACTION_PATTERNS = [
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----", re.S),
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|credential)\b\s*[:=]\s*[^\s\"'}]+"),
    re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _secret_values() -> list[str]:
    values: list[str] = []
    for key, value in os.environ.items():
        if _SECRET_ENV_RE.search(key) and isinstance(value, str) and len(value) >= 8:
            values.append(value)
    return values


def redact(text: str, secrets: Iterable[str] | None = None) -> str:
    """Redact known secret formats and active environment secret values.

    The function is intentionally conservative: it should over-redact rather
    than leak. It does not attempt to be a general-purpose DLP system.
    """

    if text is None:
        return ""
    out = str(text)
    for value in list(secrets or []) + _secret_values():
        if len(value) >= 8:
            out = out.replace(value, "[REDACTED]")
    for pattern in _REDACTION_PATTERNS:
        out = pattern.sub("[REDACTED]", out)
    return out


def truncate(text: str, limit: int = 20000) -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n... [truncated {len(text) - limit} chars]"


def secret_findings(text: str) -> list[str]:
    """Return redaction labels for detected secrets, never the secret values."""

    if not text:
        return []
    found: list[str] = []
    for pattern in _REDACTION_PATTERNS:
        if pattern.search(text):
            found.append(pattern.pattern[:60])
    for value in _secret_values():
        if len(value) >= 8 and value in text:
            found.append("active-environment-secret")
    return found


def sanitize_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Copy an environment while removing secret-valued variables.

    Child processes still get PATH/HOME and build tooling variables. The full
    environment is never written to evidence.
    """

    source = dict(os.environ if base is None else base)
    clean: dict[str, str] = {}
    for key, value in source.items():
        if _SECRET_ENV_RE.search(key):
            continue
        clean[key] = value
    return clean


def ensure_dir(path: Path | str) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def write_json(path: Path | str, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(jsonable(obj), indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path | str, default: Any = None) -> Any:
    p = Path(path)
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def jsonable(obj: Any) -> Any:
    """Convert datetimes, Paths, sets, and dataclasses to JSON-safe values."""

    if isinstance(obj, dict):
        return {str(k): jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, Path):
        return str(obj)
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, "__dataclass_fields__"):
        from dataclasses import asdict

        return jsonable(asdict(obj))
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


def safe_name(value: str, fallback: str = "artifact") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-")
    return cleaned[:80] or fallback


def run_command(
    argv: Sequence[str],
    cwd: Path | str,
    timeout: int = 120,
    env: Mapping[str, str] | None = None,
    artifact_dir: Path | str | None = None,
    label: str = "",
) -> "CommandResult":
    """Run an argument vector without a shell and record a redacted artifact.

    This function lives in util.py's companion dataclass below; the import is
    resolved at call time to avoid a circular import with models.py.
    """

    from .models import CommandResult

    if not argv:
        raise ValueError("empty command")
    artifact_path: Path | None = None
    if artifact_dir is not None:
        artifact_path = Path(artifact_dir)
        artifact_path.mkdir(parents=True, exist_ok=True)
        executable = safe_name(Path(argv[0]).name, "command")
        suffix = f"-{label}" if label else ""
        artifact_path = artifact_path / f"{int(time.time())}{suffix}-{executable}.log"

    start = time.monotonic()
    try:
        proc = subprocess.run(
            [str(a) for a in argv],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            env=sanitize_env(env),
            check=False,
        )
        stdout, stderr, code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout or ""
        stderr = (exc.stderr or "") + f"\nTIMEOUT after {timeout}s"
        if isinstance(stdout, bytes):
            stdout = stdout.decode("utf-8", "replace")
        if isinstance(stderr, bytes):
            stderr = stderr.decode("utf-8", "replace")
        code = -1
    except OSError as exc:
        stdout, stderr, code = "", f"{type(exc).__name__}: {exc}", -1

    duration = time.monotonic() - start
    redacted_out = redact(stdout)
    redacted_err = redact(stderr)
    if artifact_path is not None:
        artifact_path.write_text(
            "$ " + redact(" ".join(str(a) for a in argv)) + "\n"
            + f"[exit={code} duration={duration:.3f}s]\n"
            + redacted_out
            + "\n--- stderr ---\n"
            + redacted_err,
            encoding="utf-8",
        )
    return CommandResult(
        argv=[str(a) for a in argv],
        returncode=code,
        duration_s=duration,
        stdout=truncate(redacted_out),
        stderr=truncate(redacted_err),
        artifact=str(artifact_path) if artifact_path else None,
        ok=code == 0,
    )