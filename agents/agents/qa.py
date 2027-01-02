"""QA agent: independent test execution, CROW boot smoke test, and review."""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path
from typing import Any

from ..models import Check, CommandResult, Finding, Review
from ..util import secret_findings, sha256_file
from .base import Agent


ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-_])"
)


def _strip_ansi(text: str) -> str:
    """Remove escape sequences but keep printable fragments.

    GRUB writes the menu with cursor-positioning escapes, which can split a
    phrase in the raw log ("highlight" + ESC + "ed."). Stripping the escapes
    reconstructs the logical text for marker matching.
    """

    return ANSI_ESCAPE_RE.sub("", text)


class QAAgent(Agent):
    name = "qa"
    role = "Runs the suite independently, boots the CROW profile headless, checks timers/faults/heap, and produces the review gate."
    allowed_commands = ("make", "python3", "qemu-system-i386", "sha256sum")
    default_boot_attempts = 2

    def run(self, task: Any, context: Any) -> AgentResult:
        input_data = task.input or {}
        run_boot = bool(input_data.get("boot", True))
        tests: list[dict[str, Any]] = []
        checks: list[Check] = []

        suite = (
            ("version gate", ["make", "version-check"]),
            ("Python regression suite", ["make", "test"]),
            ("Rust monC core", ["make", "monc-rust-test"]),
            ("C ABI smoke", ["make", "monc-abi-test"]),
            ("PMM host tests", ["make", "pmm-test"]),
            ("Heap host tests", ["make", "heap-test"]),
        )
        for label, argv in suite:
            result = self.command(task, argv, timeout=300, summary=f"QA: {label}")
            tests.append({"label": label, "argv": argv, "ok": result.ok, "returncode": result.returncode})
            checks.append(Check(label, result.ok, f"exit {result.returncode}" if result.ok else (result.stderr or result.stdout)[:1200]))

        boot_info: dict[str, Any] = {"attempted": False, "checks": [], "attempts": []}
        if run_boot:
            attempts = max(1, int(input_data.get("boot_attempts", self.default_boot_attempts)))
            boot_info = self._boot_attempts(task, attempts)
            checks.extend(boot_info.get("checks", []))
            self.info(
                task,
                "CROW boot attempt summary",
                f"attempts={boot_info.get('attempt_count')} passed_attempt={boot_info.get('passed_attempt')}",
            )
            for finding in boot_info.get("all_findings", []):
                # The attempt helper records these; keeping this idempotent for
                # direct callers of run() with a prebuilt boot_info.
                if not any(item.title == finding.title and item.detail == finding.detail for item in task.findings):
                    task.findings.append(finding)
                    self.log.finding(task.id, self.name, finding)

        review = self._review(checks, boot_info, task)
        task.result = None
        return self.result(
            task,
            "ok" if review.verdict == "pass" else "fail",
            f"QA review: {review.verdict.upper()} - {review.summary}",
            data={
                "review": review.to_dict(),
                "tests": tests,
                "boot": boot_info,
            },
        )

    # ---------------------------------------------------------- boot
    def _crow_is_default(self) -> bool:
        """True when boot/grub/grub.cfg already defaults to the CROW entry (index 1)."""

        config = self.repo.root / "boot" / "grub" / "grub.cfg"
        try:
            text = config.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        match = re.search(r"^\s*set\s+default\s*=\s*(\d+)", text, re.MULTILINE)
        return bool(match and int(match.group(1)) == 1)

    def _boot_attempts(self, task: Any, attempts: int) -> dict[str, Any]:
        """Run up to ``attempts`` boot attempts and return the best result.

        A pass on a later attempt is recorded as a recovery, not hidden: every
        attempt gets its own log/sha256/command evidence, and the returned boot
        info includes the full attempt list. If every attempt fails, the last
        attempt is returned with ``passed_attempt`` set to None.
        """

        attempts_data: list[dict[str, Any]] = []
        passed: dict[str, Any] | None = None
        for attempt in range(1, max(1, attempts) + 1):
            info = self._boot_qemu(task, attempt=attempt, total_attempts=attempts)
            info["attempt"] = attempt
            attempts_data.append(info)
            if all(check.passed for check in info.get("checks", [])):
                passed = info
                break

        if passed is None:
            passed = attempts_data[-1] if attempts_data else {
                "attempted": True,
                "checks": [],
                "findings": [],
                "markers": {},
                "log": None,
                "bytes": 0,
                "sha256": None,
                "returncode": -1,
            }

        passed = dict(passed)
        passed["attempts"] = attempts_data
        passed["attempt_count"] = len(attempts_data)
        passed["passed_attempt"] = next(
            (
                index
                for index, info in enumerate(attempts_data, start=1)
                if all(check.passed for check in info.get("checks", []))
            ),
            None,
        )
        passed["all_findings"] = [
            finding for info in attempts_data for finding in info.get("findings", [])
        ]
        if passed["passed_attempt"] not in (None, 1):
            finding = Finding(
                self.name,
                "medium",
                "Boot recovered on retry",
                f"Attempt {passed['passed_attempt']}/{passed['attempt_count']} passed after earlier failure(s)",
            )
            task.findings.append(finding)
            self.log.finding(task.id, self.name, finding)
            passed["recovery_finding"] = finding.to_dict()
        elif passed["passed_attempt"] == 1 and attempts_data:
            passed["recovery_finding"] = None
        return passed

    def _boot_qemu(self, task: Any, attempt: int = 1, total_attempts: int = 1) -> dict[str, Any]:
        iso = self.repo.iso_path()
        log_path = (
            self.run_dir
            / "artifacts"
            / "boot"
            / f"qemu-crow-serial-attempt-{attempt}.log"
        )
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if not iso.is_file():
            finding = self.fail(
                task,
                "ISO missing for boot test",
                "build/samcros-genesis-v0.5.iso is absent; run the Builder with rebuild_iso or `make iso`.",
            )
            return {
                "attempted": True,
                "log": None,
                "checks": [Check("CROW boot artifact", False, "ISO missing")],
                "findings": [finding],
                "markers": {},
            }

        command = [
            "qemu-system-i386", "-machine", "pc", "-accel", "tcg", "-m", "256M",
            "-cdrom", str(iso), "-boot", "d", "-nographic",
            "-monitor", "none", "-no-reboot",
        ]
        started = time.monotonic()
        log_file = log_path.open("wb")
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            text=False,
        )
        log_file.close()  # Popen has duplicated the descriptor.

        def wait_for(marker: str, limit: float) -> bool:
            deadline = time.monotonic() + limit
            while time.monotonic() < deadline:
                if log_path.exists():
                    text = log_path.read_text(encoding="utf-8", errors="replace")
                    if marker in text or marker in _strip_ansi(text):
                        return True
                if process.poll() is not None:
                    return False
                time.sleep(0.2)
            return False

        def send(payload: str, wait_marker: str | None = None, wait_limit: float = 25.0) -> bool:
            if process.poll() is not None:
                return False
            assert process.stdin is not None
            process.stdin.write(payload.encode())
            process.stdin.flush()
            if wait_marker:
                return wait_for(wait_marker, wait_limit)
            return True

        try:
            # Wait for the GRUB menu instructions. The entry title and the
            # start of the instruction line can be split by cursor positioning
            # ("Graphic" + "al Desktop", "Use th" + "e"), so use the stable
            # trailing phrase, which stays intact in the log.
            wait_for("which entry is highlighted", 15)
            # The repo defaults to the desktop entry (index 0); select CROW
            # explicitly. Send the arrow key separately and wait for the CROW
            # highlight before Enter so the default is never selected by a
            # racing Enter. The menu auto-timeout is 8s; keep this fast.
            if not self._crow_is_default():
                time.sleep(0.5)
                send("\033[B", None, 2)
                if not wait_for("*SAMCROS ? CROW Environment", 3):
                    # A lost arrow key should not silently boot the desktop.
                    # Move back up and down once, then wait for the highlight.
                    send("\033[A", None, 1)
                    send("\033[B", None, 1)
                    wait_for("*SAMCROS ? CROW Environment", 3)
                send("\r", "crow>", 30)
            else:
                # Default CROW: let the menu boot and the shell prompt settle
                # before sending commands.
                wait_for("crow>", 20)
            send("ticks\r", None, 5)
            time.sleep(2.5)
            send("ticks\r", None, 5)
            time.sleep(2.5)
            send("int3\r", "crow>", 10)
            send("pmm\r", "crow>", 10)
            send("heap\r", "crow>", 10)
            send("heaptest\r", "crow>", 15)
            wait_for("HEAP TEST", 15)
            time.sleep(1.0)
        except (BrokenPipeError, OSError):
            pass
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            if process.stdin is not None:
                try:
                    process.stdin.close()
                except OSError:
                    pass

        duration = time.monotonic() - started
        log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        returncode = process.returncode if process.returncode is not None else -1
        result = CommandResult(
            argv=command,
            returncode=returncode,
            duration_s=duration,
            stdout=log,
            stderr="",
            artifact=str(log_path),
            ok=False,
        )
        # Log the boot as a command evidence entry, but keep the parsed checks separate.
        self.log.command(
            task.id,
            self.name,
            result,
            summary=f"QEMU CROW boot smoke test (attempt {attempt}/{total_attempts})",
        )

        ticks = [int(value) for value in re.findall(r"ticks:\s*(\d+)\s*\(PIT 100 Hz\)", log)]
        tick_delta = (ticks[-1] - ticks[-2]) if len(ticks) >= 2 else 0
        heap_match = re.search(r"HEAP:\s*(\d+) free / (\d+) bytes", log)
        pmm_match = re.search(r"PMM frames:\s*(\d+) total,\s*(\d+) free", log)
        markers = {
            "banner": "SAMCROS GENESIS v0.5.0" in log,
            "crow_profile": "Boot profile: CROW ENVIRONMENT" in log,
            "kernel_entry": "Kernel entry: PASS" in log,
            "shell_ready": "CROW serial shell ready" in log,
            "prompt": "crow>" in log,
            "gdt": "GDT ok" in log,
            "idt": "IDT ok" in log,
            "interrupts": "interrupts enabled" in log,
            "no_fatal": "FATAL" not in log,
            "ticks_count": len(ticks),
            "tick_delta": tick_delta,
            "int3_handled": "EXCEPTION #BP (breakpoint): handled, returning." in log,
            "int3_returned": "int3 returned; kernel still running." in log,
            "pmm": bool(pmm_match),
            "pmm_free": int(pmm_match.group(2)) if pmm_match else 0,
            "heap": bool(heap_match),
            "heap_full_reclaim": bool(heap_match and int(heap_match.group(1)) == int(heap_match.group(2))),
            "heap_total": int(heap_match.group(2)) if heap_match else 0,
            "heaptest_8_8": "allocated 8/8" in log,
            "realloc_ok": "realloc 128: 1 ok" in log,
            "secrets": bool(secret_findings(log)),
        }
        checks = [
            Check("CROW banner/profile/kernel entry", all([markers["banner"], markers["crow_profile"], markers["kernel_entry"]]), "required boot markers present" if all([markers["banner"], markers["crow_profile"], markers["kernel_entry"]]) else "missing boot marker"),
            Check("CROW shell prompt", markers["shell_ready"] and markers["prompt"], "serial shell ready and prompt observed" if markers["shell_ready"] and markers["prompt"] else "shell prompt not observed"),
            Check("GDT/IDT/interrupts", markers["gdt"] and markers["idt"] and markers["interrupts"], "interrupts initialized" if markers["gdt"] and markers["idt"] and markers["interrupts"] else "interrupt init markers missing"),
            Check("No FATAL", markers["no_fatal"], "no FATAL in serial log" if markers["no_fatal"] else "FATAL present"),
            Check("Timer ticks", len(ticks) >= 2 and 50 <= tick_delta <= 1200, f"ticks={ticks}, delta={tick_delta}" if len(ticks) >= 2 else "fewer than two tick readings"),
            Check("Breakpoint fault recovery", markers["int3_handled"] and markers["int3_returned"], "#BP handled and kernel still running" if markers["int3_handled"] and markers["int3_returned"] else "fault recovery markers missing"),
            Check("PMM headroom", markers["pmm"] and markers["pmm_free"] > 0, f"PMM free frames={markers['pmm_free']}" if markers["pmm"] else "PMM counters missing"),
            Check("Heap full reclaim", markers["heap"] and markers["heap_full_reclaim"], f"heap {markers['heap_total']} bytes fully reclaimed" if markers["heap"] else "heap counters missing"),
            Check("Heap self-test 8/8", markers["heaptest_8_8"] and markers["realloc_ok"], "8/8 allocations and realloc 128 ok" if markers["heaptest_8_8"] and markers["realloc_ok"] else "heaptest markers incomplete"),
            Check("No secrets in boot log", not markers["secrets"], "no secret patterns detected" if not markers["secrets"] else "secret-like content in boot log"),
        ]
        findings = []
        if not all(check.passed for check in checks):
            for check in checks:
                if not check.passed:
                    findings.append(
                        self.fail(
                            task,
                            f"Boot check failed: {check.name}",
                            check.detail,
                        )
                    )
        return {
            "attempt": attempt,
            "attempted": True,
            "total_attempts": total_attempts,
            "log": str(log_path.relative_to(self.repo.root)) if log_path.exists() else None,
            "bytes": log_path.stat().st_size if log_path.exists() else 0,
            "sha256": sha256_file(log_path) if log_path.exists() else None,
            "checks": checks,
            "findings": findings,
            "markers": markers,
            "returncode": returncode,
        }

    # ---------------------------------------------------------- review
    def _review(self, checks: list[Check], boot_info: dict[str, Any], task: Any) -> Review:
        failed = [check for check in checks if not check.passed]
        if failed:
            verdict = "fail"
            summary = f"{len(failed)} of {len(checks)} QA checks failed: " + "; ".join(c.name for c in failed)
        else:
            verdict = "pass"
            attempt_note = ""
            passed_attempt = boot_info.get("passed_attempt")
            attempt_count = boot_info.get("attempt_count") or 1
            if passed_attempt and passed_attempt > 1:
                attempt_note = f" CROW boot recovered on attempt {passed_attempt}/{attempt_count}."
            elif passed_attempt:
                attempt_note = f" CROW boot attempt {passed_attempt}/{attempt_count}."
            summary = (
                f"All {len(checks)} QA checks passed, including independent suite execution "
                f"and CROW boot smoke test.{attempt_note}"
            )
        # The evidence log entry for the review is added by the orchestrator/agent.
        return Review(verdict=verdict, checks=checks, summary=summary)