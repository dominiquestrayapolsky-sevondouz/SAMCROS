"""monC agent: verify the Python reference, Rust core, and C ABI stay v1-compatible."""

from __future__ import annotations

from typing import Any

from ..models import AgentResult
from .base import Agent


class MonCAgent(Agent):
    name = "monc"
    role = "Verifies monC v1 semantics, the Rust monC core, and the C ABI; fails closed on unsupported syntax."
    allowed_commands = ("make", "python3", "cargo", "gcc", "sha256sum")

    def run(self, task: Any, context: Any) -> AgentResult:
        results = {}
        checks = (
            ("monC Python reference tests", ["make", "monc-test"]),
            ("Rust monC core tests", ["make", "monc-rust-test"]),
            ("C ABI smoke test", ["make", "monc-abi-test"]),
        )
        for label, argv in checks:
            result = self.command(task, argv, timeout=300, summary=label)
            results[label] = result.ok
            if result.ok:
                self.info(task, label, result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "exit 0")
            else:
                self.fail(
                    task,
                    f"{label} failed",
                    f"exit {result.returncode}: {(result.stderr or result.stdout).strip()[:1600]}",
                )

        # Run the reference interpreter on the shipped example and inspect the
        # validation/authorization boundary in the source and tests.
        run = self.command(
            task,
            ["python3", "tools/monc.py", "examples/hello.monc"],
            timeout=60,
            summary="Evaluate monC example",
        )
        results["example runs"] = run.ok
        if run.ok:
            self.info(task, "monC example evaluates", run.stdout.strip()[:1200])
        else:
            self.fail(task, "monC example failed to evaluate", run.stderr.strip()[:1200])

        monc_py = self._try_read("tools/monc.py")
        if monc_py:
            if "not capability authorization" in monc_py or "authorization" in monc_py.lower():
                self.info(task, "monC validation/authorization boundary documented", "tools/monc.py distinguishes validation from authorization")
            else:
                self.warn(task, "monC authorization boundary not found", "Expected language or docs to state that validation is not authorization")
        else:
            self.fail(task, "tools/monc.py missing", "The reference monC interpreter is absent")

        tests = self._try_read("tests/test_monc.py") or ""
        if "rejected" in tests and "held" in tests:
            self.info(task, "monC ternary behavior covered", "Tests cover reject and hold anchors")
        else:
            self.warn(task, "monC ternary coverage looks incomplete", "Expected reject/hold assertions in tests/test_monc.py")

        rust = self._try_read("crates/monc-core/src/lib.rs") or ""
        rust_tests = rust.count("#[test]")
        if rust_tests:
            self.info(task, "Rust monC tests present", f"{rust_tests} #[test] functions in crates/monc-core/src/lib.rs")
        else:
            self.warn(task, "Rust monC test count not found", "Expected #[test] functions in the Rust core")

        ok = all(results.values())
        return self.result(
            task,
            "ok" if ok else "fail",
            "monC Python/Rust/ABI verification passed" if ok else "One or more monC checks failed",
            data={"checks": results, "rust_tests": rust_tests},
        )

    def _try_read(self, relative: str) -> str | None:
        try:
            return self.repo.read_text(relative, max_bytes=400_000)
        except (FileNotFoundError, OSError):
            return None


def _result_summary(result: Any) -> str:
    lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
    for line in reversed(lines):
        if "test result:" in line and " 0 passed; 0 failed" not in line:
            return line
    return lines[-1] if lines else "exit 0"