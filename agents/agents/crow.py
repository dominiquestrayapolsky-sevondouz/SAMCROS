"""CROW agent: assembler tests, example assembly, and ISA/tooling inspection."""

from __future__ import annotations

from typing import Any

from ..models import AgentResult
from .base import Agent


class CrowAgent(Agent):
    name = "crow"
    role = "Verifies the CROW assembler, example bytecode, and documented ISA boundaries."
    allowed_commands = ("make", "python3", "sha256sum", "ls")

    def run(self, task: Any, context: Any) -> AgentResult:
        results = {}

        test = self.command(task.id, ["make", "crow-test"], timeout=180, summary="CROW assembler tests")
        results["assembler tests"] = test.ok
        if test.ok:
            self.info(task, "CROW assembler tests passed", test.stdout.strip().splitlines()[-1] if test.stdout.strip() else "exit 0")
        else:
            self.fail(task, "CROW assembler tests failed", (test.stderr or test.stdout).strip()[:1600])

        assembly = self.command(
            task.id,
            [
                "python3", "tools/crowasm.py", "examples/hello.crow",
                "-o", "build/hello.crow.bin",
            ],
            timeout=120,
            summary="Assemble CROW example",
        )
        results["example assembly"] = assembly.ok
        if assembly.ok:
            self.info(task, "CROW example assembled", assembly.stdout.strip()[:1200])
            bin_path = self.repo.root / "build" / "hello.crow.bin"
            if bin_path.is_file():
                self.info(
                    task,
                    "CROW bytecode artifact present",
                    f"build/hello.crow.bin ({bin_path.stat().st_size} bytes, sha256 {self.repo.sha256('build/hello.crow.bin')[:16]}...)",
                )
            else:
                self.fail(task, "CROW bytecode missing", "The assembler reported success but build/hello.crow.bin is absent")
        else:
            self.fail(task, "CROW example assembly failed", (assembly.stderr or assembly.stdout).strip()[:1600])

        isa = self._try_read("docs/CROW_ISA.md")
        if isa:
            if "HALT" in isa and "JZ" in isa:
                self.info(task, "CROW ISA documented", "docs/CROW_ISA.md documents the instruction set used by the assembler")
            else:
                self.warn(task, "CROW ISA documentation looks incomplete", "Expected HALT/JZ/branch documentation")
        else:
            self.warn(task, "CROW ISA documentation missing", "docs/CROW_ISA.md not readable")

        crowasm = self._try_read("tools/crowasm.py") or ""
        if "def parse" in crowasm and "JMP" in crowasm:
            self.info(task, "CROW assembler implementation present", "tools/crowasm.py contains the parser and branch handling")
        else:
            self.warn(task, "CROW assembler implementation looks incomplete", "Expected parse/JMP logic in tools/crowasm.py")

        # Known boundary: the host assembler is not the kernel VM.
        self.warn(
            task,
            "Kernel-resident CROW VM is not implemented",
            "The Python assembler is a host prototype; a verified in-kernel VM, graphical terminal, and keyboard driver remain future work.",
        )

        ok = all(results.values())
        return self.result(
            task,
            "ok" if ok else "fail",
            "CROW assembler tests and example assembly passed" if ok else "One or more CROW checks failed",
            data={"checks": results},
        )

    def _try_read(self, relative: str) -> str | None:
        try:
            return self.repo.read_text(relative, max_bytes=400_000)
        except (FileNotFoundError, OSError):
            return None