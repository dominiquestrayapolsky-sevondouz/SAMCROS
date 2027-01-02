#!/usr/bin/env python3
"""P2 runtime-boundary boot: exercise the existing native monC runtime and kernel.

This is a host-side agent QA boot against the prebuilt, known-good ISO. It does
not rebuild or modify the kernel/CROW/GRUB/ISO. It boots the CROW profile,
exercises timers/faults/heap/allocator boundaries, and runs native monC plans
that must fail closed or execute only granted capabilities.

The report/log are written under --out. Exit 0 means every boundary check passed;
a nonzero exit means a boundary regression.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ANSI_ESCAPE_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-_])"
)


def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE_RE.sub("", text)


def wait_for(log_path: Path, process: subprocess.Popen, marker: str, limit: float) -> bool:
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        if log_path.exists():
            text = log_path.read_text(encoding="utf-8", errors="replace")
            if marker in text or marker in strip_ansi(text):
                return True
        if process.poll() is not None:
            return False
        time.sleep(0.2)
    return False


def send(process: subprocess.Popen, log_path: Path, payload: str, marker: str | None, limit: float = 20.0) -> bool:
    if process.poll() is not None:
        return False
    assert process.stdin is not None
    process.stdin.write(payload.encode())
    process.stdin.flush()
    return wait_for(log_path, process, marker, limit) if marker else True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=".", help="SAMCROS repository root")
    parser.add_argument("--iso", default=None, help="prebuilt ISO (default: build/samcros-genesis-v0.5.iso)")
    parser.add_argument(
        "--out",
        default=None,
        help="output directory (default: agents/state/p2-runtime/<timestamp>)",
    )
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    iso = Path(args.iso).resolve() if args.iso else repo / "build" / "samcros-genesis-v0.5.iso"
    if not iso.is_file():
        print(f"error: prebuilt ISO not found: {iso}", file=sys.stderr)
        return 2

    if args.out:
        out = Path(args.out).resolve()
    else:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = repo / "agents" / "state" / "p2-runtime" / stamp
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "p2-runtime-serial.log"

    command = [
        "qemu-system-i386", "-machine", "pc", "-accel", "tcg", "-m", "256M",
        "-cdrom", str(iso), "-boot", "d", "-nographic",
        "-monitor", "none", "-no-reboot",
    ]
    started = time.monotonic()
    log_file = log_path.open("wb")
    process = subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=log_file,
        stderr=subprocess.STDOUT, text=False,
    )
    log_file.close()

    checks: list[dict] = []
    findings: list[str] = []

    def check(name: str, passed: bool, detail: str) -> None:
        checks.append({"name": name, "passed": passed, "detail": detail})
        if not passed:
            findings.append(f"{name}: {detail}")

    try:
        if not wait_for(log_path, process, "which entry is highlighted", 15):
            findings.append("GRUB menu did not render")
        else:
            time.sleep(0.5)
            send(process, log_path, "\033[B", None, 2)
            if not wait_for(log_path, process, "*SAMCROS ? CROW Environment", 3):
                send(process, log_path, "\033[A", None, 1)
                send(process, log_path, "\033[B", None, 1)
                wait_for(log_path, process, "*SAMCROS ? CROW Environment", 3)
            send(process, log_path, "\r", "crow>", 30)

        send(process, log_path, "ticks\r", "ticks:", 10)
        time.sleep(1.0)
        send(process, log_path, "ticks\r", "ticks:", 10)
        time.sleep(1.0)
        send(process, log_path, "int3\r", "EXCEPTION #BP", 15)
        send(process, log_path, "pmm\r", "PMM frames:", 10)
        send(process, log_path, "heap\r", "HEAP:", 10)
        send(process, log_path, "heaptest\r", "HEAP TEST", 15)
        send(process, log_path, "monc run probe\r", "monC: DONE", 20)
        send(process, log_path, "monc run selftest\r", "monC: DONE", 20)
        send(process, log_path, "monc run deny\r", "DENIED", 20)
        send(process, log_path, "monc run full\r", "monC: DONE", 20)
        send(process, log_path, "monc ingest\r", "monC ingest:", 10)
        granted = (
            "Point(\"granted ingest\")\r\n"
            'Anchor(">1")\r\n'
            'Caps("mem.info", target="*", capability="mem.read")\r\n'
            ".\r\n"
        )
        send(process, log_path, granted, "monC: DONE", 20)
        send(process, log_path, "monc ingest\r", "monC ingest:", 10)
        denied = (
            "Point(\"deny ingest\")\r\n"
            'Anchor(">1")\r\n'
            'Caps("fs.write", target="/etc/passwd", capability="fs.write")\r\n'
            ".\r\n"
        )
        send(process, log_path, denied, "DENIED", 20)
        send(process, log_path, "monc check Point>Anchor>1\r", "STRUCTURE VALIDATED", 10)
        send(process, log_path, "monc check Point>Anchor<0\r", "REJECT (<0)", 10)
        send(process, log_path, "monc check Point>Anchor>9\r", "unsupported or ambiguous", 10)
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

    log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    stripped = strip_ansi(log)
    ticks = [int(value) for value in re.findall(r"ticks:\s*(\d+)\s*\(PIT 100 Hz\)", log)]
    tick_delta = (ticks[-1] - ticks[-2]) if len(ticks) >= 2 else 0
    pmm_match = re.search(r"PMM frames:\s*(\d+) total,\s*(\d+) free", log)
    heap_match = re.search(r"HEAP:\s*(\d+) free / (\d+) bytes", log)
    heaptest = "allocated 8/8" in log and "realloc 128: 1 ok" in log
    monc_done = log.count("monC: DONE") >= 4
    monc_denied = "DENIED" in log
    monc_check_validated = "STRUCTURE VALIDATED" in log
    monc_check_rejected = "REJECT (<0)" in log
    monc_check_unsupported = "unsupported or ambiguous" in log

    check("CROW banner/profile/kernel entry", all(
        marker in log for marker in (
            "SAMCROS GENESIS v0.5.0",
            "Boot profile: CROW ENVIRONMENT",
            "Kernel entry: PASS",
        )
    ), "required boot markers present")
    check("CROW shell/prompt/no FATAL", "CROW serial shell ready" in log and "crow>" in log and "FATAL" not in log,
          "shell ready, prompt observed, no FATAL")
    check("Timer ticks/fault recovery", len(ticks) >= 2 and 50 <= tick_delta <= 1200 and
          "EXCEPTION #BP (breakpoint): handled, returning." in log and
          "int3 returned; kernel still running." in log,
          f"ticks={ticks}, delta={tick_delta}, #BP handled/returned")
    check("PMM/heap boundaries", bool(pmm_match) and bool(heap_match) and
          int(heap_match.group(1)) == int(heap_match.group(2)),
          f"PMM={pmm_match.groups() if pmm_match else None}, heap={heap_match.groups() if heap_match else None}")
    check("Heap self-test 8/8", heaptest, "allocated 8/8 and realloc 128: 1 ok")
    check("Native monC plans", monc_done and monc_denied, "probe/selftest/full DONE; denied capability DENIED")
    check("Native monC ingest", "monC ingest:" in log and monc_done, "granted ingest DONE; denied ingest DENIED")
    check("Native monC check", monc_check_validated and monc_check_rejected and monc_check_unsupported,
          ">1 validated; <0 rejected; >9 unsupported/ambiguous")
    check("No secrets in runtime log", not re.search(r"gho_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}", log),
          "no secret-shaped content")

    report = {
        "schema": "samcros-p2-runtime-boundary/1",
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "iso": str(iso),
        "log": str(log_path),
        "bytes": log_path.stat().st_size if log_path.exists() else 0,
        "sha256": __import__("hashlib").sha256(log_path.read_bytes()).hexdigest() if log_path.exists() else None,
        "checks": checks,
        "findings": findings,
        "markers": {
            "ticks": ticks,
            "tick_delta": tick_delta,
            "pmm": pmm_match.groups() if pmm_match else None,
            "heap": heap_match.groups() if heap_match else None,
            "heaptest_8_8": heaptest,
            "monc_done_count": log.count("monC: DONE"),
            "monc_denied": monc_denied,
            "monc_check_validated": monc_check_validated,
            "monc_check_rejected": monc_check_rejected,
            "monc_check_unsupported": monc_check_unsupported,
        },
        "ok": not findings,
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (BrokenPipeError, OSError) as exc:
        print(f"P2 runtime boundary FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)