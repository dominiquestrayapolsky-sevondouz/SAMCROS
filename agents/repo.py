"""Repository-aware context: git state, inventory, Makefile targets, and artifacts."""

from __future__ import annotations

import re
import shutil
from collections import Counter
from pathlib import Path
from typing import Iterable

from .gitguard import GitGuard, assert_safe_branch
from .util import ensure_dir, sha256_file

EXCLUDED_DIRS = {
    ".git",
    "build",
    "target",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "node_modules",
    "agents/state",
}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".o", ".a", ".so", ".elf", ".iso", ".img", ".bin"}


class Repository:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root).resolve()
        if not (self.root / ".git").exists():
            # A git worktree can have .git as a file; accept that too.
            dot = self.root / ".git"
            if not dot.exists():
                raise FileNotFoundError(f"not a git repository: {self.root}")
        self.git = GitGuard(self.root)

    # ---------------------------------------------------------------- git
    def branch(self) -> str:
        return self.git.branch()

    def head(self) -> str:
        return self.git.head()

    def changed_files(self) -> list[str]:
        return self.git.changed_files()

    def is_clean(self) -> bool:
        return not self.changed_files()

    def status_lines(self) -> list[tuple[str, str]]:
        return self.git.status_porcelain()

    def create_branch(self, branch: str) -> bool:
        """Create and switch to a local feature branch. Returns False if current."""

        assert_safe_branch(branch)
        if self.branch() == branch:
            return False
        result = self.git.git(["switch", "-c", branch], check=False)
        if not result.ok:
            raise RuntimeError(f"could not create branch {branch}: {result.stderr.strip()}")
        return True

    def diff(self, staged: bool = False) -> str:
        return self.git.diff(staged=staged)

    def log(self, limit: int = 5) -> list[dict[str, str]]:
        raw = self.git.git_output(
            ["log", f"-{limit}", "--format=%H%x09%cs%x09%s"]
        )
        out = []
        for line in raw.splitlines():
            parts = line.split("\t", 2)
            if len(parts) == 3:
                out.append({"commit": parts[0], "date": parts[1], "subject": parts[2]})
        return out

    # -------------------------------------------------------- inventory
    def _should_exclude(self, path: Path) -> bool:
        try:
            relative = path.relative_to(self.root)
        except ValueError:
            return True
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            return True
        return path.suffix in EXCLUDED_SUFFIXES

    def inventory(self, max_files: int = 5000) -> dict:
        counts: Counter[str] = Counter()
        total = 0
        top_dirs: Counter[str] = Counter()
        examples: dict[str, list[str]] = {}
        for path in self.root.rglob("*"):
            if not path.is_file() or path.stat().st_size == 0:
                continue
            if self._should_exclude(path):
                continue
            total += 1
            if total > max_files:
                break
            suffix = path.suffix.lower() or "(none)"
            counts[suffix] += 1
            try:
                top = path.relative_to(self.root).parts[0]
            except ValueError:
                top = "?"
            top_dirs[top] += 1
            examples.setdefault(suffix, []).append(str(path.relative_to(self.root)))
        return {
            "total_files": total,
            "by_extension": dict(sorted(counts.items(), key=lambda item: (-item[1], item[0]))),
            "top_level_dirs": dict(sorted(top_dirs.items(), key=lambda item: (-item[1], item[0]))),
            "examples": {key: value[:5] for key, value in sorted(examples.items())},
        }

    def make_targets(self) -> list[str]:
        makefile = self.root / "Makefile"
        if not makefile.exists():
            return []
        targets: list[str] = []
        for line in makefile.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line or line.startswith("\t") or line.startswith("#"):
                continue
            match = re.match(r"^([A-Za-z0-9_.-]+)\s*:(?!=)", line)
            if match:
                targets.append(match.group(1))
        # Preserve order and remove duplicates.
        return list(dict.fromkeys(targets))

    # -------------------------------------------------------- files
    def exists(self, relative: str) -> bool:
        return (self.root / relative).exists()

    def read_text(self, relative: str, max_bytes: int = 300_000) -> str:
        path = self.root / relative
        if not path.is_file():
            raise FileNotFoundError(relative)
        data = path.read_bytes()
        if len(data) > max_bytes:
            data = data[:max_bytes]
        return data.decode("utf-8", errors="replace")

    def grep(
        self,
        pattern: str,
        paths: Iterable[str] | None = None,
        file_glob: str | None = None,
        max_matches: int = 50,
    ) -> list[dict[str, object]]:
        import re as _re

        try:
            regex = _re.compile(pattern)
        except re.error as exc:
            raise ValueError(f"invalid grep pattern: {exc}") from exc
        roots = [self.root / p for p in paths] if paths else [self.root]
        matches: list[dict[str, object]] = []
        for root in roots:
            if root.is_file():
                files = [root]
            elif root.is_dir():
                files = [
                    p
                    for p in root.rglob("*")
                    if p.is_file()
                    and not self._should_exclude(p)
                    and (file_glob is None or p.match(file_glob))
                ]
            else:
                continue
            for path in files:
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for number, line in enumerate(text.splitlines(), start=1):
                    if regex.search(line):
                        matches.append(
                            {
                                "path": str(path.relative_to(self.root)),
                                "line": number,
                                "text": line.strip()[:500],
                            }
                        )
                        if len(matches) >= max_matches:
                            return matches
        return matches

    def sha256(self, relative: str) -> str:
        return sha256_file(self.root / relative)

    # -------------------------------------------------------- build artifacts
    def iso_path(self) -> Path:
        return self.root / "build" / "samcros-genesis-v0.5.iso"

    def iso_info(self) -> dict | None:
        iso = self.iso_path()
        if not iso.is_file():
            return None
        return {
            "path": str(iso.relative_to(self.root)),
            "size": iso.stat().st_size,
            "sha256": sha256_file(iso),
        }

    def backup_iso(self, destination: str | Path) -> str | None:
        iso = self.iso_path()
        if not iso.is_file():
            return None
        dest = ensure_dir(destination)
        from datetime import datetime, timezone

        name = f"samcros-genesis-v0.5-knowngood-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.iso"
        target = dest / name
        shutil.copy2(iso, target)
        return str(target)