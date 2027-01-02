"""Kernel agent: build/validate the 32-bit kernel and inspect its foundations."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..models import AgentResult
from ..repo import Repository
from .base import Agent

CROSS = {
    "CC": "i686-linux-gnu-gcc",
    "AS": "i686-linux-gnu-as",
    "LD": "i686-linux-gnu-ld",
}


class KernelAgent(Agent):
    name = "kernel"
    role = "Builds and validates the freestanding i686 kernel; inspects PMM, heap, interrupts, and monC runtime."
    allowed_commands = (
        "make",
        "i686-linux-gnu-gcc",
        "i686-linux-gnu-as",
        "i686-linux-gnu-ld",
        "python3",
        "sha256sum",
    )

    def run(self, task: Any, context: Any) -> AgentResult:
        input_data = task.input or {}
        do_build = bool(input_data.get("build", True))
        do_validate = bool(input_data.get("validate", True))
        findings_before = len(task.findings)

        # Repository-aware inspection: what exists and what the build expects.
        targets = self.repo.make_targets()
        self.info(
            task,
            "Kernel build targets discovered",
            ", ".join(t for t in targets if t in {"kernel", "validate", "iso", "test", "pmm-test", "heap-test"})
            or "no relevant targets found",
        )
        kernel_c = self._try_read("kernel/src/kernel.c")
        if kernel_c:
            for label, needle in (
                "Multiboot2 entry",
                "GDT/IDT/PIC/PIT",
                "PMM/heap",
                "CROW shell",
                "monC commands",
            ):
                if needle.lower() in kernel_c.lower():
                    self.info(task, f"Kernel source includes {label}", f"Found {needle!r} in kernel/src/kernel.c")
        else:
            self.fail(task, "Kernel source missing", "kernel/src/kernel.c was not readable")

        elf = self.repo.iso_path().parent / "samcros-kernel.elf"
        build_ok = True
        if do_build:
            result = self.command(
                task.id,
                [
                    "make", "kernel",
                    f"CC={CROSS['CC']}", f"AS={CROSS['AS']}", f"LD={CROSS['LD']}",
                ],
                timeout=300,
                summary="Build i686 kernel",
            )
            if not result.ok:
                build_ok = False
                self.fail(
                    task,
                    "Kernel build failed",
                    f"`make kernel` exited {result.returncode}: {result.stderr.strip()[:1200]}",
                )
            else:
                self.info(task, "Kernel build succeeded", f"`make kernel` exited 0 in {result.duration_s:.1f}s")

        if do_validate or not build_ok:
            validate_args = ["make", "validate"]
            if build_ok:
                validate_args += [f"CC={CROSS['CC']}", f"AS={CROSS['AS']}", f"LD={CROSS['LD']}"]
            result = self.command(task.id, validate_args, timeout=180, summary="Validate ELF/Multiboot2")
            if not result.ok:
                build_ok = False
                self.fail(
                    task,
                    "Kernel validation failed",
                    f"`make validate` exited {result.returncode}: {result.stderr.strip()[:1200]}",
                )
            else:
                self.info(task, "ELF/Multiboot2 validation passed", result.stdout.strip()[:1200])

        if elf.is_file():
            self.info(
                task,
                "Kernel artifact present",
                f"{elf.relative_to(self.repo.root)} ({elf.stat().st_size} bytes, sha256 {self.repo.sha256(str(elf.relative_to(self.repo.root)))[:16]}...)",
            )
        else:
            self.fail(task, "Kernel artifact missing", f"Expected {elf}")

        # Check the documented memory/interrupt invariants without executing them.
        if kernel_c:
            checks = {
                "PMM boot wiring": "pmm_boot_init" in kernel_c,
                "boundary-tag heap": "heap_init" in kernel_c or "heap_alloc" in kernel_c,
                "interrupt descriptors": "IDT" in kernel_c or "idt" in kernel_c.lower(),
                "100 Hz PIT": "100" in kernel_c or "PIT" in kernel_c,
                "monC runtime commands": "monc" in kernel_c.lower(),
            }
            for label, present in checks.items():
                if present:
                    self.info(task, f"Kernel foundation observed: {label}", f"{label} is referenced by the source")
                else:
                    self.warn(task, f"Kernel foundation not observed: {label}", f"Could not find {label} in kernel/src/kernel.c")

        if build_ok and len(task.findings) == findings_before:
            status = "ok"
            summary = "Kernel build and validation passed"
        elif build_ok:
            status = "warn"
            summary = "Kernel build/validation passed with observations"
        else:
            status = "fail"
            summary = "Kernel build or validation failed"
        return self.result(task, status, summary, data={"build_ok": build_ok, "elf": str(elf) if elf.is_file() else None})

    def _try_read(self, relative: str) -> str | None:
        try:
            return self.repo.read_text(relative, max_bytes=400_000)
        except (FileNotFoundError, OSError):
            return None