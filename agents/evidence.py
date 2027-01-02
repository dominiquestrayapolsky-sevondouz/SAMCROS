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

    def publish_snapshot(
        self,
        destination_root: str | Path,
        run_id: str,
        report: dict[str, Any] | None = None,
        *,
        snapshot_path: str | Path | None = None,
    ) -> dict[str, Any]:
        """Publish a new immutable snapshot and update a non-evidence index.

        Existing snapshots are never modified. The index is a pointer file, not
        evidence, so adding a new run does not rewrite prior reports/manifests.
        """

        root = Path(destination_root).resolve()
        if snapshot_path is not None:
            snapshot = Path(snapshot_path).resolve()
            if snapshot.exists():
                raise FileExistsError(f"evidence snapshot already exists: {snapshot}")
        else:
            snapshot = root / "runs" / str(run_id)
            if snapshot.exists():
                snapshot = root / "runs" / f"{run_id}-{uuid.uuid4().hex[:8]}"
        snapshot.parent.mkdir(parents=True, exist_ok=True)

        payload = dict(report) if isinstance(report, dict) else report
        if isinstance(payload, dict):
            payload["published_snapshot"] = str(snapshot)
        manifest = self.publish(snapshot, payload)

        index_path = root / "index.json"
        index: dict[str, Any] = {"schema": SCHEMA, "snapshots": []}
        if index_path.is_file():
            try:
                loaded = json.loads(index_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    index = loaded
            except (OSError, ValueError):
                index = {"schema": SCHEMA, "snapshots": []}
        index.setdefault("schema", SCHEMA)
        index.setdefault("snapshots", [])
        manifest_sha = sha256_file(snapshot / "manifest.json") if (snapshot / "manifest.json").is_file() else None
        entry = {
            "run_id": str(run_id),
            "path": str(snapshot.relative_to(root)),
            "report_status": (payload or {}).get("status") if isinstance(payload, dict) else None,
            "created_at": utc_now(),
            "manifest_sha256": manifest_sha,
        }
        index["snapshots"] = [
            item for item in index["snapshots"] if item.get("path") != entry["path"]
        ]
        index["snapshots"].append(entry)
        index_path.write_text(
            json.dumps(index, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return {"snapshot": str(snapshot), "manifest": manifest, "index": str(index_path), "index": index}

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


def verify_evidence(root: str | Path) -> dict[str, Any]:
    """Verify the evidence index, manifests, and all recorded file hashes.

    The root manifest (when present) and every snapshot listed in index.json are
    checked. A mismatch or missing file makes the report fail; the caller can
    use this before publishing/committing evidence.
    """

    root = Path(root).resolve()
    errors: list[str] = []
    checked = 0

    def verify_manifest(manifest_path: Path, label: str) -> None:
        nonlocal checked
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"{label}: unreadable manifest: {exc}")
            return
        for relative, meta in manifest.get("files", {}).items():
            path = manifest_path.parent / relative
            if not path.is_file():
                errors.append(f"{label}: missing file {relative}")
                continue
            if sha256_file(path) != meta.get("sha256"):
                errors.append(f"{label}: hash mismatch for {relative}")
            checked += 1

    root_manifest = root / "manifest.json"
    if root_manifest.is_file():
        verify_manifest(root_manifest, "root manifest")

    boot_manifest = root / "boot-stress-manifest.json"
    if boot_manifest.is_file():
        verify_manifest(boot_manifest, "boot-stress manifest")

    index_path = root / "index.json"
    if not index_path.is_file():
        errors.append("index.json missing")
    else:
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"index: unreadable: {exc}")
            index = {"snapshots": []}
        for entry in index.get("snapshots", []):
            relative = entry.get("path")
            if not relative:
                errors.append("index entry missing path")
                continue
            snapshot = root / relative
            manifest_path = snapshot / "manifest.json"
            if not manifest_path.is_file():
                errors.append(f"index entry missing manifest: {relative}")
                continue
            manifest_sha = sha256_file(manifest_path)
            if entry.get("manifest_sha256") and entry["manifest_sha256"] != manifest_sha:
                errors.append(f"index manifest_sha256 mismatch: {relative}")
            verify_manifest(manifest_path, f"snapshot {relative}")

    return {
        "ok": not errors,
        "root": str(root),
        "checked_files": checked,
        "errors": errors,
    }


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