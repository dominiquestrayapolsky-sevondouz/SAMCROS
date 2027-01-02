"""Shared test helpers for the SAMCROS agent system tests."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agents.agents.base import Agent  # noqa: E402
from agents.evidence import EvidenceLog  # noqa: E402
from agents.models import Check, Review  # noqa: E402


def run_git(root: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr}")
    return proc.stdout


def init_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    run_git(path, "init", "-q")
    run_git(path, "config", "user.email", "agent-test@example.com")
    run_git(path, "config", "user.name", "Agent Test")
    (path / "README.md").write_text("# test repo\n", encoding="utf-8")
    run_git(path, "add", ".")
    run_git(path, "commit", "-qm", "initial")
    return path


def make_feature_branch(path: Path, branch: str = "feat/test") -> None:
    run_git(path, "switch", "-c", branch)


class FakeAgent(Agent):
    def __init__(self, name: str, repo, log: EvidenceLog, run_dir: Path, behavior: str = "ok") -> None:
        super().__init__(repo, log, run_dir)
        self.name = name
        self.behavior = behavior
        self.attempts = 0

    def run(self, task, context):
        self.attempts += 1
        if self.behavior == "ok":
            return self.result(task, "ok", f"{self.name} ok")
        if self.behavior == "fail_then_ok":
            if self.attempts < 3:
                return self.result(task, "fail", f"{self.name} transient failure {self.attempts}")
            return self.result(task, "ok", f"{self.name} recovered")
        if self.behavior == "always_fail":
            return self.result(task, "fail", f"{self.name} always fails {self.attempts}")
        if self.behavior == "qa_pass":
            review = Review("pass", [Check("fake QA", True, "ok")], "fake QA pass")
            return self.result(task, "ok", "QA pass", data={"review": review.to_dict()})
        if self.behavior == "integrator_pass":
            review = Review("pass", [Check("fake integrator", True, "ok")], "fake integrator pass")
            return self.result(task, "ok", "integrator pass", data={"review": review.to_dict()})
        if self.behavior == "fail":
            return self.result(task, "fail", f"{self.name} failed")
        raise AssertionError(f"unknown behavior {self.behavior}")