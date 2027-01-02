"""Immutable baseline snapshots for dirty source trees.

The fleet must never modify the user's working tree. If the main repository is
clean, runs use it directly. If it has uncommitted work (preserved by the user),
the fleet creates a standalone snapshot repository containing the current tree
and runs against that. The snapshot is only a test base; the main repository is
never committed, reset, or overwritten.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from . import config
from .util import utc_now, write_json

BASELINE_ROOT = config.FLEET_ROOT / "baseline"
SNAPSHOT_REPO = BASELINE_ROOT / "repo"
META_PATH = BASELINE_ROOT / "baseline.json"

IGNORE_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    "venv",
    "node_modules",
    "target",
    "agents/state",
}
IGNORE_SUFFIXES = (".pyc", ".pyo", ".o", ".a", ".so", ".elf", ".iso")


def _dirty_fingerprint(repo: Path) -> str:
    status = subprocess.run(
        ["git", "-C", str(repo), "status", "--porcelain"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    ).stdout
    head = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    ).stdout.strip()
    return hashlib.sha256(f"{head}\n{status}".encode()).hexdigest()


def _copy_tree(repo: Path, destination: Path) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(repo):
        root_path = Path(root)
        relative = root_path.relative_to(repo)
        # Prune ignored directories.
        dirs[:] = sorted(
            d for d in dirs if d not in IGNORE_DIRS and str(relative / d) not in IGNORE_DIRS
        )
        if any(part in IGNORE_DIRS for part in relative.parts):
            continue
        target_dir = destination / relative
        target_dir.mkdir(parents=True, exist_ok=True)
        for name in files:
            if name.endswith(IGNORE_SUFFIXES) and name != "samcros-genesis-v0.5.iso":
                continue
            source = root_path / name
            try:
                shutil.copy2(source, target_dir / name)
            except OSError:
                # Skip unreadable/generated files; the baseline is a test base.
                pass


def _symlink_iso(repo: Path, snapshot: Path) -> None:
    iso = repo / "build" / "samcros-genesis-v0.5.iso"
    if not iso.is_file():
        return
    target_dir = snapshot / "build"
    target_dir.mkdir(parents=True, exist_ok=True)
    link = target_dir / "samcros-genesis-v0.5.iso"
    if link.is_symlink() or link.exists():
        link.unlink(missing_ok=True)
    os.symlink(iso, link)


def _commit_snapshot(snapshot: Path, message: str) -> str:
    subprocess.run(["git", "-C", str(snapshot), "init", "-b", "main"], check=False, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(snapshot), "add", "-A"], check=False)
    env = os.environ.copy()
    env.setdefault("GIT_AUTHOR_NAME", "SAMCROS Fleet Baseline")
    env.setdefault("GIT_AUTHOR_EMAIL", "fleet@localhost")
    env.setdefault("GIT_COMMITTER_NAME", "SAMCROS Fleet Baseline")
    env.setdefault("GIT_COMMITTER_EMAIL", "fleet@localhost")
    result = subprocess.run(
        ["git", "-C", str(snapshot), "-c", "user.name=SAMCROS Fleet Baseline", "-c", "user.email=fleet@localhost", "commit", "-m", message],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"could not commit baseline snapshot: {result.stderr.strip()}")
    return subprocess.check_output(["git", "-C", str(snapshot), "rev-parse", "HEAD"], text=True).strip()


def ensure_baseline(repo: Path | None = None, *, force: bool = False) -> tuple[Path, dict[str, Any]]:
    """Return a clean repo to run against.

    Clean main repo -> the main repo itself. Dirty main repo -> a standalone
    snapshot commit that includes the current working tree. The main repo is
    never modified.
    """

    repo = Path(repo or config.REPO).resolve()
    clean, dirty = config.repo_is_clean(repo)
    if clean:
        return repo, {"mode": "main", "clean": True, "repo": str(repo)}
    if not dirty:
        return repo, {"mode": "main", "clean": True, "repo": str(repo)}

    fingerprint = _dirty_fingerprint(repo)
    if META_PATH.is_file() and not force:
        try:
            meta = json.loads(META_PATH.read_text(encoding="utf-8"))
            if meta.get("fingerprint") == fingerprint and SNAPSHOT_REPO.is_dir():
                return SNAPSHOT_REPO, {**meta, "reused": True}
        except (OSError, ValueError):
            pass

    BASELINE_ROOT.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    temp = BASELINE_ROOT / f"repo-{stamp}"
    if temp.exists():
        shutil.rmtree(temp)
    _copy_tree(repo, temp)
    _symlink_iso(repo, temp)
    head = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
    dirty_count = len([line for line in dirty.splitlines() if line.strip()])
    commit = _commit_snapshot(
        temp,
        f"fleet baseline snapshot: preserve working tree (source HEAD {head[:12]}, {dirty_count} dirty entries)",
    )
    meta = {
        "mode": "baseline",
        "clean": False,
        "repo": str(temp),
        "source_repo": str(repo),
        "source_head": head,
        "dirty_count": dirty_count,
        "dirty": dirty.splitlines(),
        "fingerprint": fingerprint,
        "commit": commit,
        "created_at": utc_now(),
    }
    META_PATH.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    # Keep the previous snapshot for audit but do not delete it automatically.
    return temp, meta