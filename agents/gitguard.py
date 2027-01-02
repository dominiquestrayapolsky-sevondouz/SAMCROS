"""Git guardrails for the agent system.

The system may create a local feature branch, stage explicit paths, and commit.
It may not push, merge, rebase, reset, clean, discard changes, amend, or commit
outside the caller's allow-list. Every operation is checked before execution.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Iterable, Mapping

from .errors import SafetyViolation
from .util import run_command, safe_name, sanitize_env, secret_findings

PROTECTED_BRANCHES = {"main", "master", "release", "stable"}
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
# QEMU serial captures can contain trailing spaces from terminal rendering.
# They are generated artifacts, not source; still refuse whitespace in source/docs.
GENERATED_ARTIFACT_RE = re.compile(r"^agents/evidence/runs/.*/artifacts/.*\.log$")
WHITESPACE_PROBLEM_RE = re.compile(r"^\S+:\d+:,? trailing whitespace\.?$")


def normalize_repo_path(path: str) -> str:
    """Normalize a repo-relative path without stripping leading dots.

    ``.gitignore`` and other dotfiles are valid paths; only a leading ``./``
    should be removed.
    """

    normalized = str(path).strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized
READ_ONLY_GIT = {
    "status",
    "diff",
    "log",
    "show",
    "rev-parse",
    "ls-files",
    "ls-tree",
    "cat-file",
    "describe",
    "remote",
    "show-ref",
}


def assert_safe_branch(branch: str) -> None:
    if not branch or branch in PROTECTED_BRANCHES:
        raise SafetyViolation(f"refusing to use protected branch {branch!r}")
    if branch.startswith("-") or ".." in branch or "\\" in branch:
        raise SafetyViolation(f"invalid branch name {branch!r}")
    if not BRANCH_RE.match(branch):
        raise SafetyViolation(f"invalid branch name {branch!r}")


def assert_safe_git(args: list[str]) -> None:
    """Reject destructive or out-of-policy git invocations."""

    if not args:
        raise SafetyViolation("empty git command")
    sub = args[0]
    if sub in {"push", "merge", "rebase", "reset", "clean", "rm", "mv", "checkout"}:
        raise SafetyViolation(f"git {sub} is forbidden by the agent system")
    if sub == "switch":
        # Only `git switch -c <new-branch>` is allowed.
        if len(args) != 3 or args[1] != "-c":
            raise SafetyViolation("only `git switch -c <new-branch>` is allowed")
        assert_safe_branch(args[2])
        return
    if sub == "commit":
        joined = " ".join(args[1:]).lower()
        for flag in {"-a", "--all", "--amend", "-f", "--force", "--no-verify"}:
            if flag in joined.split():
                raise SafetyViolation(f"git commit {flag} is forbidden")
        return
    if sub == "add":
        if any(arg in {"-A", "--all", "."} for arg in args[1:]):
            raise SafetyViolation("git add -A/--all/. is forbidden; stage explicit paths")
        if "--" not in args:
            raise SafetyViolation("git add requires explicit paths after --")
        return
    if sub == "restore":
        if len(args) < 4 or args[1:3] != ["--staged", "--"]:
            raise SafetyViolation("only `git restore --staged -- <paths>` is allowed")
        return
    if sub not in READ_ONLY_GIT:
        raise SafetyViolation(f"git subcommand not allowed: {sub}")


class GitGuard:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    def git(self, args: list[str], check: bool = True, timeout: int = 60) -> subprocess.CompletedProcess:
        assert_safe_git(args)
        return run_command(
            ["git", *args],
            cwd=self.root,
            timeout=timeout,
            artifact_dir=None,
            label="git",
        )

    def git_output(self, args: list[str], check: bool = True) -> str:
        result = self.git(args, check=check)
        if check and not result.ok:
            raise SafetyViolation(f"git {' '.join(args)} failed: {result.stderr.strip()}")
        return result.stdout

    def branch(self) -> str:
        return self.git_output(["rev-parse", "--abbrev-ref", "HEAD"]).strip()

    def head(self) -> str:
        return self.git_output(["rev-parse", "HEAD"]).strip()

    def status_porcelain(self) -> list[tuple[str, str]]:
        raw = self.git_output(["status", "--porcelain=v1", "-z"])
        records = [item for item in raw.split("\0") if item]
        entries: list[tuple[str, str]] = []
        index = 0
        while index < len(records):
            item = records[index]
            if len(item) < 3:
                index += 1
                continue
            status = item[:2]
            path = item[3:]
            # Rename/copy entries encode the old path first, then the new path.
            if status[0] in {"R", "C"} and index + 1 < len(records):
                old_path = path
                new_path = records[index + 1]
                entries.append((status, new_path))
                index += 2
                continue
            entries.append((status, path))
            index += 1
        return entries

    def changed_files(self) -> list[str]:
        return [path for _, path in self.status_porcelain()]

    def diff(self, staged: bool = False) -> str:
        args = ["diff"]
        if staged:
            args.append("--cached")
        return self.git_output(args)

    def cached_names(self) -> list[str]:
        return [line for line in self.git_output(["diff", "--cached", "--name-only"]).splitlines() if line]

    def _is_allowed(self, path: str, allowed: Iterable[str]) -> bool:
        path = normalize_repo_path(path)
        for root in allowed:
            root = normalize_repo_path(root).rstrip("/")
            if not root:
                continue
            if path == root or path.startswith(root + "/"):
                return True
        return False

    def _scan_text(self, text: str, label: str) -> None:
        findings = secret_findings(text)
        if findings:
            raise SafetyViolation(f"possible secret in {label}: {findings}")

    def commit_paths(
        self,
        paths: Iterable[str],
        message: str,
        allowed: Iterable[str],
        *,
        author: str | None = None,
    ) -> dict | None:
        """Stage and commit explicit paths on the current feature branch.

        Returns None when there is nothing to commit. Raises SafetyViolation if
        the branch is protected, any changed path is outside the allow-list, the
        index contains unrelated staged work, or a secret is detected.
        """

        branch = self.branch()
        assert_safe_branch(branch)
        clean_paths = [normalize_repo_path(p) for p in paths if str(p).strip()]
        if not clean_paths:
            raise SafetyViolation("no paths supplied for commit")
        for path in clean_paths:
            if Path(path).is_absolute() or ".." in Path(path).parts:
                raise SafetyViolation(f"invalid commit path {path!r}")
            if not (self.root / path).exists():
                raise SafetyViolation(f"commit path does not exist: {path}")
            if not self._is_allowed(path, allowed):
                raise SafetyViolation(f"path outside allow-list: {path}")

        changed = self.changed_files()
        unrelated = [path for path in changed if not self._is_allowed(path, allowed)]
        if unrelated:
            raise SafetyViolation(
                "unrelated changes present; refusing to commit so user work is preserved: "
                + ", ".join(unrelated)
            )

        staged_outside = [
            path for path in self.cached_names() if not self._is_allowed(path, allowed)
        ]
        if staged_outside:
            raise SafetyViolation(
                "index contains staged changes outside the allow-list: "
                + ", ".join(staged_outside)
            )

        # Scan worktree content before staging (including new files).
        for path in changed:
            if not self._is_allowed(path, allowed):
                continue
            candidate = self.root / path
            if candidate.is_file():
                try:
                    text = candidate.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                self._scan_text(text, f"worktree:{path}")

        self._scan_text(message, "commit message")

        add = self.git(["add", "--", *clean_paths], check=False)
        if not add.ok:
            raise SafetyViolation(f"git add failed: {add.stderr.strip()}")
        if not self.cached_names():
            return None

        cached_diff = self.diff(staged=True)
        self._scan_text(cached_diff, "staged diff")
        check = self.git(["diff", "--cached", "--check"], check=False)
        if check.returncode != 0:
            output = check.stdout + check.stderr
            problems = [line for line in output.splitlines() if WHITESPACE_PROBLEM_RE.match(line)]
            non_generated = [
                line for line in problems if not GENERATED_ARTIFACT_RE.match(line.split(":", 1)[0])
            ]
            if non_generated or not problems:
                raise SafetyViolation(f"staged diff has whitespace problems: {output}")

        commit_args = ["commit", "-m", message]
        if author:
            commit_args.extend(["--author", author])
        committed = self.git(commit_args, check=False)
        if not committed.ok:
            if "nothing to commit" in (committed.stdout + committed.stderr).lower():
                return None
            raise SafetyViolation(f"git commit failed: {committed.stderr.strip()}")
        return {
            "commit": self.head(),
            "subject": message.splitlines()[0],
            "paths": clean_paths,
            "branch": branch,
            "timestamp": __import__("datetime").datetime.now(
                __import__("datetime").timezone.utc
            )
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z"),
            "output": (committed.stdout + committed.stderr).strip()[:4000],
        }