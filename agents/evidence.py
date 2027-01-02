"""Append-only evidence log with redaction and publishable summaries."""

from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from .models import CommandResult, Finding, Review
from .util import SCHEMA, redact, secret_findings, sha256_file, truncate, utc_now


class EvidenceLog:
    def __init__(self, run_dir: str | Path) -> None:
        self.run_dir = Path(run_dir).resolve()
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.run_dir / "evidence.jsonl"

    def _write(self, entry: dict[str, Any]) -> dict[str, Any]:
        # Redact every string value before it touches disk.
        clean: dict[str, Any] = {}
        for key, value in entry.items():
            if isinstance(value, str):
                clean[key] = redact(value)
            elif isinstance(value, list):
                clean[key] = [
                    redact(item) if isinstance(item, str) else item for item in value
                ]
            elif isinstance(value, dict):
                clean[key] = {
                    str(k): redact(v) if isinstance(v, str) else v
                    for k, v in value.items()
                }
            else:
                clean[key] = value
        if secret_findings(json.dumps(clean, default=str)):
            # This should be unreachable because redaction runs first; fail closed.
            raise RuntimeError("refusing to write unredacted evidence")
        clean["schema"] = SCHEMA
        clean.setdefault("id", f"ev-{uuid.uuid4().hex[:16]}")
        clean["ts"] = utc_now()
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(clean, sort_keys=True, ensure_ascii=False) + "\n")
        return clean

    def command(
        self,
        task_id: str,
        agent: str,
        result: CommandResult,
        *,
        summary: str | None = None,
        artifact_root: str | Path | None = None,
    ) -> dict[str, Any]:
        artifact = result.artifact
        rel = None
        digest = None
        if artifact:
            path = Path(artifact)
            if path.is_file():
                try:
                    rel = str(path.resolve().relative_to(self.run_dir))
                except ValueError:
                    rel = path.name
                digest = sha256_file(path)
        output = truncate((result.stdout or "") + "\n" + (result.stderr or ""), 12000)
        return self._write(
            {
                "kind": "command",
                "task_id": task_id,
                "agent": agent,
                "summary": summary or f"{Path(result.argv[0]).name} exited {result.returncode}",
                "command": result.argv,
                "returncode": result.returncode,
                "artifact": rel,
                "sha256": digest,
                "output": output,
                "data": {"ok": result.ok, "duration_s": round(result.duration_s, 3)},
            }
        )

    def finding(self, task_id: str, agent: str, finding: Finding) -> dict[str, Any]:
        return self._write(
            {
                "kind": "finding",
                "task_id": task_id,
                "agent": agent,
                "summary": f"{finding.severity}: {finding.title}",
                "detail": finding.detail,
                "data": {
                    "severity": finding.severity,
                    "evidence_ids": finding.evidence_ids,
                },
            }
        )

    def review(self, task_id: str, agent: str, review: Review) -> dict[str, Any]:
        return self._write(
            {
                "kind": "review",
                "task_id": task_id,
                "agent": agent,
                "summary": review.summary,
                "data": {
                    "verdict": review.verdict,
                    "checks": [{"name": c.name, "passed": c.passed, "detail": c.detail} for c in review.checks],
                },
            }
        )

    def note(self, task_id: str, agent: str, summary: str, **data: Any) -> dict[str, Any]:
        return self._write(
            {
                "kind": "note",
                "task_id": task_id,
                "agent": agent,
                "summary": summary,
                "data": data,
            }
        )

    def publish(self, destination: str | Path, report: dict[str, Any] | None = None) -> dict[str, Any]:
        """Copy redacted evidence, artifacts, and report into a committed directory."""

        dest = Path(destination).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        manifest: dict[str, Any] = {
            "schema": SCHEMA,
            "run_dir": str(self.run_dir),
            "files": {},
        }

        def record(source: Path, target: Path) -> None:
            target.parent.mkdir(parents=True, exist_ok=True)
            _redact_copy(source, target)
            manifest["files"][str(target.relative_to(dest))] = {
                "sha256": sha256_file(target),
                "bytes": target.stat().st_size,
            }

        if self.path.is_file():
            record(self.path, dest / "evidence.jsonl")
        report_md = self.run_dir / "report.md"
        if report_md.is_file():
            record(report_md, dest / "report.md")
        artifacts = self.run_dir / "artifacts"
        if artifacts.is_dir():
            for source in sorted(artifacts.rglob("*")):
                if source.is_file():
                    record(source, dest / "artifacts" / source.relative_to(artifacts))
        if report is not None:
            target = dest / "report.json"
            target.write_text(
                json.dumps(_redact_json(report), indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            manifest["files"]["report.json"] = {
                "sha256": sha256_file(target),
                "bytes": target.stat().st_size,
            }
        (dest / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return manifest


def _redact_copy(source: Path, target: Path) -> None:
    text = source.read_text(encoding="utf-8", errors="replace")
    target.write_text(redact(text), encoding="utf-8")


def _redact_json(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {key: _redact_json(value) for key, value in obj.items()}
    if isinstance(obj, list):
        return [_redact_json(value) for value in obj]
    if isinstance(obj, str):
        return redact(obj)
    return obj