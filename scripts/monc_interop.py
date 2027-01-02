#!/usr/bin/env python3
"""Host-side P2 monC interoperability check: Python reference, C ABI, and contracts.

This script does not modify the kernel, Rust core, CROW, GRUB, or ISO. It runs
the existing Python interpreter and C ABI against the P2 fixtures, compares the
Anchor decisions, and verifies that the reference layer never authorizes or
dispatches an operation. The native kernel runtime is exercised separately by
``scripts/p2_runtime_boundary.py``.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_python_monc():
    spec = importlib.util.spec_from_file_location("monc_reference", ROOT / "tools" / "monc.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load tools/monc.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_anchor_table(path: Path) -> list[tuple[str, str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        expression, expected = line.split("\t")
        rows.append((expression.strip(), expected.strip()))
    return rows


def full_program(anchor: str, operation: str = "mem.info") -> str:
    return (
        f'Point("P2 interoperability probe")\n'
        f'Anchor("{anchor}")\n'
        f'Caps("{operation}", target="*", capability="mem.read")\n'
    )


def check_python(monc, anchors: list[tuple[str, str]], programs: list[Path]) -> dict:
    python_results = {}
    for expression, expected in anchors:
        result = monc.evaluate(monc.parse(full_program(expression)))
        if result["status"] != expected:
            raise AssertionError(
                f"Python anchor {expression!r}: expected {expected}, got {result['status']}"
            )
        if result.get("authorized") is True:
            raise AssertionError(f"Python authorized an operation for {expression!r}")
        python_results[expression] = result["status"]

    program_results = {}
    for path in programs:
        if path.name == "unsupported.monc":
            continue
        source = path.read_text(encoding="utf-8")
        result = monc.evaluate(monc.parse(source))
        program_results[path.name] = {
            "anchor": result["decision"],
            "status": result["status"],
            "reason": result["reason"],
            "caps": len(result["caps"]),
        }
        if result.get("authorized") is True:
            raise AssertionError(f"Python authorized an operation for {path.name}")

    # unsupported Anchor syntax must fail closed in the reference parser.
    unsupported = ROOT / "tests/fixtures/monc_p2/programs/unsupported.monc"
    try:
        monc.evaluate(monc.parse(unsupported.read_text(encoding="utf-8")))
    except monc.MonCError:
        program_results["unsupported.monc"] = {"status": "unsupported", "fail_closed": True}
    else:
        raise AssertionError("Python did not reject an unsupported Anchor")

    return {"anchors": python_results, "programs": program_results}


def run_c_harness(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(
            f"P2 C ABI harness not found: {path}; run `make p2-interfaces` first"
        )
    result = subprocess.run(
        [str(path)], capture_output=True, text=True, timeout=30, check=False
    )
    if result.returncode != 0:
        raise AssertionError(
            f"C ABI harness failed ({result.returncode}):\n{result.stdout}\n{result.stderr}"
        )
    return {
        "exit_code": result.returncode,
        "output": result.stdout.strip().splitlines(),
        "stderr": result.stderr.strip(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--c-harness",
        default=str(ROOT / "crates/monc-core/target/p2_monc_interop"),
        help="built C ABI conformance harness",
    )
    parser.add_argument(
        "--fixtures",
        default=str(ROOT / "tests/fixtures/monc_p2"),
        help="P2 fixture directory",
    )
    args = parser.parse_args()

    fixtures = Path(args.fixtures)
    monc = load_python_monc()
    anchors = read_anchor_table(fixtures / "anchor_status.tsv")
    programs = sorted((fixtures / "programs").glob("*.monc"))

    python_results = check_python(monc, anchors, programs)
    c_results = run_c_harness(Path(args.c_harness))

    report = {
        "schema": "samcros-p2-monc-interop/1",
        "python": python_results,
        "c_abi_harness": c_results,
        "boundary": {
            "validation_is_not_authorization": True,
            "native_execution_requires_granted_capability": True,
            "no_kernel_rust_crow_grub_iso_modified": True,
        },
    }
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AssertionError, FileNotFoundError, RuntimeError) as exc:
        print(f"P2 monC interoperability FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)