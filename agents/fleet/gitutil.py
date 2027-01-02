"""Isolated git worktrees, patch extraction/apply, and path safety.

The main repository is never modified by a worker. Every attempt gets its own
worktree detached at the run base commit. Patches are extracted from the scratch
worktree (after a local `git add -A`) and applied to other scratch worktrees by
the reviewer/QA/security roles. No push, merge, rebase, reset, clean, or checkout
of discarded changes is performed.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

from .config import ALLOWED_WRITERS, PROTECTED_PREFIXES, PROTECTED_SUFFIXES, REPO, WORKTREE_ROOT
from .util import CommandResult, git, git_output, run_command, truncate


@dataclass
class Worktree:
    path: Path
    base_commit: str
    task_id: str
    attempt: int


def _safe_rel(path: str) -> str:
    return path.replace("\\", "/").lstrip("./")


def is_protected(path: str) -> bool:
    normalized = _safe_rel(path)
    if any(normalized == p.rstrip("/") or normalized.startswith(p) for p in PROTECTED_PREFIXES):
        return True
    return normalized.endswith(PROTECTED_SUFFIXES)


def is_allowed(path: str) -> bool:
    normalized = _safe_rel(path)
    if normalized.startswith(("/", "../")) or ".." in normalized.split("/"):
        return False
    if is_protected(normalized):
        return False
    return any(normalized == p.rstrip("/") or normalized.startswith(p) for p in ALLOWED_WRITERS)


def parse_patch_paths(patch: str) -> list[str]:
    paths: set[str] = set()
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            parts = line.split(" ")
            if len(parts) >= 4:
                # diff --git a/path b/path
                left = parts[2][2:] if parts[2].startswith("a/") else parts[2]
                right = parts[3][2:] if parts[3].startswith("b/") else parts[3]
                paths.add(left)
                paths.add(right)
        elif line.startswith("+++ "):
            value = line[4:].strip()
            if value.startswith("b/") and value != "/dev/null":
                paths.add(value[2:])
            elif value != "/dev/null":
                paths.add(value)
    return sorted(p for p in paths if p and p != "/dev/null")


def patch_safety(patch: str) -> dict[str, object]:
    paths = parse_patch_paths(patch)
    protected = [p for p in paths if is_protected(p)]
    disallowed = [p for p in paths if not is_allowed(p)]
    return {
        "ok": not protected and not disallowed,
        "paths": paths,
        "protected": protected,
        "disallowed": disallowed,
    }


def _clear_worktree(repo: str | Path, path: Path) -> None:
    """Remove a scratch worktree under the fleet root, if present."""
    path = path.resolve()
    if WORKTREE_ROOT.resolve() not in path.parents:
        raise RuntimeError(f"refusing to clear non-fleet worktree path: {path}")
    result = git(repo, "worktree", "remove", "--force", str(path))
    if result.returncode != 0 and path.exists():
        shutil.rmtree(path, ignore_errors=True)


def make_worktree(
    base_commit: str,
    path: str | Path,
    task_id: str,
    attempt: int,
    repo: str | Path | None = None,
) -> Worktree:
    path = Path(path)
    repo = Path(repo or REPO)
    if path.exists():
        _clear_worktree(repo, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    result = git(repo, "worktree", "add", "--detach", str(path), base_commit)
    if result.returncode != 0:
        raise RuntimeError(f"could not create worktree {path}: {result.stderr.strip()}")
    return Worktree(path=path, base_commit=base_commit, task_id=task_id, attempt=attempt)


def worktree_repo(path: str | Path) -> Path:
    return Path(path)


def stage_all(worktree: str | Path) -> CommandResult:
    return git(worktree, "add", "-A")


def diff_against(worktree: str | Path, base_commit: str, *, binary: bool = True) -> CommandResult:
    args = ["diff", "--cached", base_commit]
    if binary:
        args.append("--binary")
    return git(worktree, *args)


def extract_patch(
    worktree: str | Path,
    base_commit: str,
    artifact: str | Path,
) -> tuple[CommandResult, str]:
    stage_all(worktree)
    diff = diff_against(worktree, base_commit)
    if diff.returncode != 0:
        return diff, ""
    artifact = Path(artifact)
    artifact.parent.mkdir(parents=True, exist_ok=True)
    artifact.write_text(diff.stdout, encoding="utf-8")
    return diff, diff.stdout


def changed_files(worktree: str | Path, base_commit: str) -> list[str]:
    # Reviewers/QA/security apply patches with `git apply`, which leaves changes
    # unstaged. Compare the working tree to the base commit, then fall back to
    # the index and finally to status.
    for args in (
        ["diff", "--name-only", base_commit],
        ["diff", "--cached", "--name-only", base_commit],
    ):
        result = git(worktree, *args)
        if result.returncode == 0:
            files = [line for line in result.stdout.splitlines() if line.strip()]
            if files:
                return sorted(set(files))
    status = git(worktree, "status", "--porcelain")
    files = []
    for line in status.stdout.splitlines():
        if len(line) > 3:
            value = line[3:].strip()
            if " -> " in value:
                value = value.split(" -> ", 1)[1]
            files.append(value.strip('"'))
    return sorted(set(files))


def apply_patch(worktree: str | Path, patch_path: str | Path) -> CommandResult:
    patch_path = Path(patch_path)
    check = git(worktree, "apply", "--check", str(patch_path))
    if check.returncode != 0:
        return check
    return git(worktree, "apply", str(patch_path))


def apply_patch_text(worktree: str | Path, patch: str, artifact: str | Path | None = None) -> CommandResult:
    if artifact is not None:
        Path(artifact).parent.mkdir(parents=True, exist_ok=True)
        Path(artifact).write_text(patch, encoding="utf-8")
        return apply_patch(worktree, artifact)
    import tempfile

    with tempfile.NamedTemporaryFile("w+", suffix=".patch", delete=False) as handle:
        handle.write(patch)
        handle.flush()
        return apply_patch(worktree, handle.name)


def apply_patches(worktree: str | Path, patches: Sequence[str | Path], artifact_dir: str | Path | None = None) -> tuple[bool, str, list[str]]:
    """Apply patches in order. Returns (ok, combined_error, applied_paths)."""

    applied: list[str] = []
    errors: list[str] = []
    for index, patch in enumerate(patches):
        if isinstance(patch, str):
            patch_path = Path(patch)
        else:
            patch_path = Path(patch)
        if not patch_path.exists():
            # Inline patch text.
            if artifact_dir is not None:
                artifact_dir = Path(artifact_dir)
                artifact_dir.mkdir(parents=True, exist_ok=True)
                patch_path = Path(artifact_dir) / f"patch-{index:02d}.patch"
                patch_path.write_text(patch, encoding="utf-8")
            else:
                import tempfile

                with tempfile.NamedTemporaryFile("w+", suffix=".patch", delete=False) as handle:
                    handle.write(patch)
                    handle.flush()
                    patch_path = Path(handle.name)
        result = apply_patch(worktree, patch_path)
        if result.returncode != 0:
            errors.append(f"patch {patch_path}: {result.stderr.strip() or result.stdout.strip()}")
            break
        applied.append(str(patch_path))
    return (not errors), ("\n".join(errors)), applied


def remove_worktree(path: str | Path, *, force: bool = True) -> CommandResult:
    path = Path(path).resolve()
    if WORKTREE_ROOT.resolve() not in path.parents:
        return CommandResult(
            argv=["git", "worktree", "remove", str(path)],
            returncode=1,
            duration_s=0,
            stdout="",
            stderr="refusing to remove a worktree outside the fleet root",
            ok=False,
        )
    args = ["worktree", "remove"]
    if force:
        args.append("--force")
    args.append(str(path))
    return git("/root/projects/SAMCROS", *args, timeout=60)


def repo_status(repo: str | Path) -> CommandResult:
    return git(repo, "status", "--porcelain")


def repo_head(repo: str | Path) -> str:
    return git_output(repo, "rev-parse", "HEAD").strip()


def repo_branch(repo: str | Path) -> str:
    return git_output(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()


def scan_secrets(*texts: str) -> list[str]:
    from .util import secret_findings

    return secret_findings(*texts)


def scan_patch(patch: str) -> dict[str, object]:
    return patch_safety(patch)