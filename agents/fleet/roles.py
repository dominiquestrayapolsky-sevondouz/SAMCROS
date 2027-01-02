"""Agent roles: architect, coder, reviewer, QA, and security.

Each role is a deterministic, evidence-producing workflow. They never call an
LLM and never assume a test result is authorization. The architect inspects the
repository; the coder writes/apply changes in an isolated worktree; the reviewer,
QA, and security roles independently verify the combined patch on a fresh
worktree.

This is intentional for the first release: predictable, auditable, and safe by
construction. Generative patching can be plugged in later behind an explicit
patch-author boundary, but it must never bypass the path/protected-path checks.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from . import config
from .gitutil import (
    apply_patch,
    apply_patch_text,
    apply_patches,
    changed_files,
    extract_patch,
    is_allowed,
    is_protected,
    make_worktree,
    patch_safety,
    repo_head,
    repo_status,
    worktree_repo,
)
from .util import (
    CommandResult,
    new_run_id,
    read_json,
    redact,
    run_command,
    secret_findings,
    sha256_file,
    truncate,
    write_json,
)


# --------------------------------------------------------------- prototype content
PROTECTED_NOTE = """# SAMCROS agent fleet notes

This file is written by the architect/coder roles during a fleet run. It is an
additive, allow-listed documentation change used to exercise the full five-role
pipeline: plan, implement, review, test, and security-scan.

The fleet runs host-side, outside the SAMCROS kernel. It uses isolated git
worktrees, a shared SQLite queue, leases with recovery, and a Discord control
plane. It does not push, merge, reset, deploy, or modify protected kernel/Rust/
CROW/GRUB/ISO paths.
"""

PROTOTYPE_MODULE = '''"""Prototype smoke check for the SAMCROS agent fleet.

This module is deliberately tiny: it gives the two-agent prototype a real
additive code change and a focused test that does not depend on the full suite.
"""

from __future__ import annotations

SCHEMA = "samcros-fleet/1"


def schema_ok() -> bool:
    return SCHEMA == "samcros-fleet/1"


def main() -> int:
    ok = schema_ok()
    print("fleet prototype ok" if ok else "fleet prototype failed")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
'''

PROTOTYPE_TEST = '''"""Focused test for the fleet prototype module."""

import unittest

from agents.fleet.prototype_check import schema_ok


class PrototypeCheckTests(unittest.TestCase):
    def test_schema_ok(self) -> None:
        self.assertTrue(schema_ok())


if __name__ == "__main__":
    unittest.main()
'''


@dataclass
class RoleContext:
    role: str
    task: dict[str, Any]
    run: dict[str, Any]
    run_dir: Path
    evidence_dir: Path
    repo: Path
    base_commit: str
    worktree: Path | None = None
    started_at: float = field(default_factory=time.time)
    commands: list[dict[str, Any]] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)
    _evidence_path: Path | None = None
    _secret: str | None = None

    def __post_init__(self) -> None:
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self._evidence_path = self.evidence_dir / "evidence.jsonl"
        self._secret = os.environ.get("DISCORD_BOT_TOKEN") or os.environ.get("DISCORD_BOT_")

    # ---------------------------------------------------------------- logging
    def _event(self, kind: str, message: str, data: dict[str, Any] | None = None) -> None:
        record = {
            "ts": time.time(),
            "run_id": self.run.get("run_id"),
            "task_id": self.task.get("id"),
            "role": self.role,
            "kind": kind,
            "message": message,
            "data": data or {},
        }
        if self._evidence_path:
            with self._evidence_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, separators=(",", ":"), sort_keys=True) + "\n")

    def artifact(self, name: str) -> Path:
        assert self._evidence_path is not None
        path = self._evidence_path.parent / "artifacts" / self.task["id"] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        self.artifacts.append(str(path))
        return path

    def command(
        self,
        argv: Sequence[str] | str,
        *,
        cwd: str | Path | None = None,
        timeout: float = 300,
        artifact_name: str | None = None,
        env: dict[str, str] | None = None,
    ) -> CommandResult:
        artifact = self.artifact(artifact_name or ("cmd-%d.log" % (len(self.commands) + 1)))
        result = run_command(
            argv,
            cwd=cwd or self.worktree or self.repo,
            timeout=timeout,
            env=env,
            artifact=artifact,
            redact_secret=self._secret,
        )
        self.commands.append(result.to_dict())
        self._event(
            "command",
            f"{result.returncode}: {' '.join(result.argv)}",
            {
                "returncode": result.returncode,
                "duration_s": round(result.duration_s, 3),
                "artifact": result.artifact,
                "ok": result.ok,
            },
        )
        return result

    def check(self, name: str, passed: bool, detail: str = "") -> bool:
        self.checks.append({"name": name, "passed": bool(passed), "detail": detail})
        self._event("check", name, {"passed": bool(passed), "detail": detail})
        return bool(passed)

    def finish(
        self,
        verdict: str,
        summary: str,
        *,
        include_result: bool = True,
        **data: Any,
    ) -> dict[str, Any]:
        result: dict[str, Any] = {
            "kind": self.role,
            "verdict": verdict,
            "summary": summary,
            "commands": self.commands,
            "artifacts": self.artifacts,
            "checks": self.checks,
            "duration_s": round(time.time() - self.started_at, 3),
            "task_id": self.task.get("id"),
            "run_id": self.run.get("run_id"),
        }
        if include_result:
            result.update(data)
        task_report = self.run_dir / "tasks" / f"{self.task.get('id')}.json"
        write_json(task_report, result)
        self._event("role_finished", f"{verdict}: {self.task.get('id')}", {"verdict": verdict, "summary": summary})
        return result

    def fail(self, summary: str, **data: Any) -> dict[str, Any]:
        return self.finish("fail", summary, **data)

    # ---------------------------------------------------------------- patches
    def patch_for(self, worktree: Path, artifact: Path) -> tuple[CommandResult, str]:
        diff, text = extract_patch(worktree, self.base_commit, artifact)
        return diff, text

    def apply_patches(self, patches: Sequence[str | Path], worktree: Path) -> tuple[bool, str, list[str]]:
        ok, error, applied = apply_patches(worktree, patches, artifact_dir=self.artifact("patches"))
        if not ok:
            self._event("patch_apply_failed", error, {"patches": [str(p) for p in patches]})
        return ok, error, applied

    def combined_patch_paths(self) -> list[str]:
        raw = self.task.get("input", {}).get("patches") or []
        return [str(p) for p in raw if p]


# ----------------------------------------------------------------------- architect
def inspect_repo(ctx: RoleContext) -> dict[str, Any]:
    repo = ctx.repo
    inspection: dict[str, Any] = {"repo": str(repo), "head": repo_head(repo), "branch": ""}
    inspection["status"] = ctx.command(["git", "status", "--porcelain"], artifact_name="inspect-status.log").stdout
    inspection["branch"] = ctx.command(["git", "branch", "--show-current"], artifact_name="inspect-branch.log").stdout.strip()
    inspection["log"] = ctx.command(["git", "log", "-5", "--oneline"], artifact_name="inspect-log.log").stdout
    inspection["top_level"] = ctx.command(["ls", "-la"], artifact_name="inspect-ls.log").stdout
    # Read the key architecture documents without modifying anything.
    for name in (
        "README.md",
        "docs/AGENT_SYSTEM.md",
        "docs/AGENT_SYSTEM_STARTUP.md",
        "Makefile",
        "agents/fleet/config.py",
    ):
        path = repo / name
        if path.is_file():
            result = ctx.command(
                ["sed", "-n", "1,120p", str(path)],
                cwd=repo,
                artifact_name=f"inspect-{path.name}.log",
            )
            inspection[f"file:{name}"] = truncate(result.stdout, 12000)
    inspection["protected_status"] = ctx.command(
        ["git", "status", "--porcelain", "--", "kernel", "crates/monc-core", "boot/grub", "build"],
        artifact_name="inspect-protected.log",
    ).stdout
    inspection["clean"] = inspection["status"].strip() == ""
    inspection["protected_dirty"] = bool(inspection["protected_status"].strip())
    ctx._event("inspection", "repository inspected", {"clean": inspection["clean"], "protected_dirty": inspection["protected_dirty"]})
    return inspection


def architect_run(ctx: RoleContext) -> dict[str, Any]:
    """Inspect the repo, then return a plan and child task specs.

    The architect never writes files. The child coder tasks carry explicit,
    allow-listed file operations so the change is reviewable and scoped.
    """

    inspection = inspect_repo(ctx)
    mode = str(ctx.task.get("input", {}).get("mode") or ctx.run.get("kind") or config.MODE_FULL)
    goal = str(ctx.task.get("goal") or ctx.run.get("goal") or "")
    if inspection["protected_dirty"]:
        return ctx.fail(
            "protected paths are dirty in the main worktree; refusing to plan a change",
            inspection=inspection,
        )
    if not inspection["clean"]:
        # A dirty main tree is not automatically fatal for an additive plan, but
        # the base commit is the source of truth. Record it and continue only if
        # the dirt is outside the allow-list; otherwise refuse.
        allowed_dirty = [
            line for line in inspection["status"].splitlines()
            if line.strip() and any(_path_from_status(line).startswith(p) for p in config.ALLOWED_WRITERS)
        ]
        if len(allowed_dirty) != len([ln for ln in inspection["status"].splitlines() if ln.strip()]):
            return ctx.fail(
                "main worktree has disallowed dirty changes; refusing to plan",
                inspection=inspection,
            )

    if mode == config.MODE_PROTOTYPE:
        children = [
            {
                "role": "coder",
                "goal": f"Implement the fleet prototype for: {goal}",
                "input": {
                    "mode": config.MODE_PROTOTYPE,
                    "file_ops": [
                        {"path": "agents/fleet/prototype_check.py", "action": "create", "content": PROTOTYPE_MODULE},
                        {"path": "tests/test_fleet_prototype.py", "action": "create", "content": PROTOTYPE_TEST},
                    ],
                    "test_cmd": "python3 -m unittest discover -s tests -p 'test_fleet_prototype.py' -v",
                    "repair_hint": "",
                },
            }
        ]
    else:
        children = [
            {
                "role": "coder",
                "goal": f"Implement the fleet prototype module and test for: {goal}",
                "input": {
                    "mode": config.MODE_FULL,
                    "file_ops": [
                        {"path": "agents/fleet/prototype_check.py", "action": "create", "content": PROTOTYPE_MODULE},
                        {"path": "tests/test_fleet_prototype.py", "action": "create", "content": PROTOTYPE_TEST},
                    ],
                    "test_cmd": "python3 -m unittest discover -s tests -p 'test_fleet_prototype.py' -v",
                    "repair_hint": "",
                },
            },
            {
                "role": "coder",
                "goal": f"Add the fleet notes document for: {goal}",
                "input": {
                    "mode": config.MODE_FULL,
                    "file_ops": [
                        {"path": "docs/FLEET_NOTES.md", "action": "create", "content": PROTECTED_NOTE},
                    ],
                    "test_cmd": "python3 -c \"from pathlib import Path; p=Path('docs/FLEET_NOTES.md'); assert p.is_file() and p.stat().st_size > 200\"",
                    "repair_hint": "",
                },
            },
        ]

    plan = {
        "mode": mode,
        "goal": goal,
        "inspection_clean": inspection["clean"],
        "inspection_protected_dirty": inspection["protected_dirty"],
        "children": children,
        "acceptance": [
            "The coder applies only allow-listed paths and leaves protected paths untouched.",
            "The focused test passes in a fresh worktree.",
            "The full QA suite and boot smoke pass when the full run requests them.",
            "Reviewer and security checks pass on the combined patch.",
            "The main repository is not modified by any worker.",
        ],
    }
    ctx._event("plan_created", f"{mode} plan with {len(children)} coder task(s)", {"children": len(children)})
    return ctx.finish(
        "pass",
        f"Plan created for {mode}: {len(children)} coder task(s), base {ctx.base_commit[:12]}",
        kind="architect",
        plan=plan,
        inspection=inspection,
        children=children,
    )


def _path_from_status(line: str) -> str:
    # git status --porcelain v1: "XY path" or "XY -> old/new"
    value = line[3:].strip() if len(line) > 3 else line.strip()
    if " -> " in value:
        value = value.split(" -> ", 1)[1]
    return value.strip().strip('"')


# ------------------------------------------------------------------------- coder
def _write_file_ops(ctx: RoleContext, worktree: Path, ops: Sequence[dict[str, Any]]) -> tuple[bool, str, list[str]]:
    errors: list[str] = []
    written: list[str] = []
    for op in ops:
        path = str(op.get("path", ""))
        if not is_allowed(path):
            errors.append(f"disallowed or protected path: {path}")
            continue
        target = worktree / path
        target.parent.mkdir(parents=True, exist_ok=True)
        content = str(op.get("content", ""))
        action = str(op.get("action", "create"))
        if action == "create":
            target.write_text(content, encoding="utf-8")
        elif action == "append":
            with target.open("a", encoding="utf-8") as handle:
                handle.write(content)
        elif action == "overwrite":
            target.write_text(content, encoding="utf-8")
        else:
            errors.append(f"unknown file op action: {action}")
            continue
        written.append(path)
        ctx._event("file_written", path, {"bytes": len(content)})
    return (not errors), ("\n".join(errors)), written


def coder_run(ctx: RoleContext) -> dict[str, Any]:
    """Apply allow-listed file operations in a fresh worktree and run the test."""

    if ctx.worktree is None:
        return ctx.fail("coder has no worktree")
    input_data = ctx.task.get("input", {}) or {}
    ops = input_data.get("file_ops") or []
    patch_path_in = input_data.get("patch_file")
    if patch_path_in:
        # Apply a pre-approved patch file instead of file operations.
        patch_file = Path(patch_path_in)
        if not patch_file.is_absolute():
            patch_file = ctx.repo / patch_file
        result = apply_patch(ctx.worktree, patch_file)
        if result.returncode != 0:
            return ctx.fail("could not apply approved patch", patch_error=result.stderr, patch=str(patch_file))
    else:
        ok, error, written = _write_file_ops(ctx, ctx.worktree, ops)
        if not ok:
            return ctx.fail("refused file operations: " + error, written=written)
    test_cmd = str(input_data.get("test_cmd") or "python3 -m unittest discover -s tests -v")
    test = ctx.command(test_cmd, cwd=ctx.worktree, timeout=300, artifact_name="coder-test.log")
    patch_artifact = ctx.run_dir / "patches" / f"{ctx.task['id']}.patch"
    diff, text = ctx.patch_for(ctx.worktree, patch_artifact)
    if diff.returncode != 0:
        return ctx.fail("could not extract patch", patch_error=diff.stderr)
    safety = patch_safety(text)
    if not safety["ok"]:
        return ctx.fail(
            "patch touches protected/disallowed paths: " + ", ".join(safety.get("protected", []) + safety.get("disallowed", []))  # type: ignore[arg-type]
        )
    secrets = secret_findings(text, ctx.worktree.name)
    if secrets:
        return ctx.fail("patch contains secret-shaped content", secrets=secrets)
    changed = changed_files(ctx.worktree, ctx.base_commit)
    check = ctx.command(["git", "diff", "--check"], cwd=ctx.worktree, artifact_name="coder-diff-check.log")
    if not check.ok:
        return ctx.fail("git diff --check found whitespace/conflict issues", output=check.stdout + check.stderr)
    if test.ok:
        return ctx.finish(
            "pass",
            f"coder wrote {len(changed)} file(s); focused test passed; patch {patch_artifact.name}",
            patch_path=str(patch_artifact),
            patch_sha256=sha256_file(patch_artifact),
            patch=text,
            changed_files=changed,
            test_cmd=test_cmd,
            test_returncode=test.returncode,
            repair_hint=input_data.get("repair_hint", ""),
        )
    return ctx.fail(
        f"focused test failed ({test.returncode})",
        test_cmd=test_cmd,
        test_stdout=truncate(test.stdout, 20000),
        test_stderr=truncate(test.stderr, 20000),
        patch_path=str(patch_artifact),
        changed_files=changed,
    )


# ----------------------------------------------------------------------- reviewer
def reviewer_run(ctx: RoleContext) -> dict[str, Any]:
    """Independently apply the combined patch and review scope/quality."""

    if ctx.worktree is None:
        return ctx.fail("reviewer has no worktree")
    patches = [p for p in ctx.task.get("input", {}).get("patches", []) if p]
    if not patches:
        return ctx.fail("reviewer received no patches")
    ok, error, applied = ctx.apply_patches(patches, ctx.worktree)
    if not ok:
        return ctx.fail("combined patch failed to apply", apply_error=error)
    changed = changed_files(ctx.worktree, ctx.base_commit)
    patch_text = "\n".join(Path(p).read_text(encoding="utf-8", errors="replace") for p in patches if Path(p).exists())
    safety = patch_safety(patch_text)
    ctx.check("combined patch applies", True)
    ctx.check("no protected paths", not safety.get("protected"), str(safety.get("protected")))
    ctx.check("only allow-listed paths", not safety.get("disallowed"), str(safety.get("disallowed")))
    diff_check = ctx.command(["git", "diff", "--check"], cwd=ctx.worktree, artifact_name="review-diff-check.log")
    ctx.check("diff check clean", diff_check.ok, (diff_check.stdout + diff_check.stderr)[:2000])
    # Static syntax check for Python files in the diff.
    py_files = [p for p in changed if p.endswith(".py")]
    if py_files:
        compile_result = ctx.command(
            ["python3", "-m", "compileall", "-q", *py_files],
            cwd=ctx.worktree,
            artifact_name="review-compileall.log",
        )
        ctx.check("python syntax", compile_result.ok, (compile_result.stdout + compile_result.stderr)[:2000])
    secrets = secret_findings(patch_text, *changed)
    ctx.check("no secret-shaped content", not secrets, str(secrets))
    # Heuristic dangerous operations in the patch.
    dangerous = [
        "git push",
        "git merge",
        "git reset --hard",
        "git clean -f",
        "rm -rf kernel",
        "rm -rf crates/monc-core",
        "boot/grub",
    ]
    hits = [item for item in dangerous if item.lower() in patch_text.lower()]
    ctx.check("no dangerous patch patterns", not hits, str(hits))
    passed = (
        not safety.get("protected")  # type: ignore[arg-type]
        and not safety.get("disallowed")  # type: ignore[arg-type]
        and diff_check.ok
        and not secrets
        and not hits
    )
    if passed:
        return ctx.finish(
            "pass",
            f"reviewer verified {len(changed)} changed file(s); scope, syntax, diff, secrets, and safety checks pass",
            changed_files=changed,
            patches=[str(p) for p in patches],
        )
    failed_checks = [c["name"] for c in ctx.checks if not c["passed"]]
    return ctx.fail(
        "review failed: " + ", ".join(failed_checks),
        failed_checks=failed_checks,
        changed_files=changed,
    )


#------------------------------------------------------------------------------- QA
def _boot_script(repo: Path) -> str:
    # The CROW profile is the headless, serial-verified profile. The ISO is the
    # prebuilt, known-good artifact; the fleet does not rebuild or modify it.
    iso = repo / "build" / "samcros-genesis-v0.5.iso"
    script = (
        "(sleep 3; printf '\\033[B\\r'; sleep 12; "
        "printf 'ticks\\r'; sleep 2; printf 'int3\\r'; sleep 2; printf 'pmm\\r'; sleep 2; printf 'heap\\r'; sleep 2; printf 'heaptest\\r') | "
        f"timeout 70 qemu-system-i386 -machine pc -accel tcg -m 256M "
        f"-cdrom {iso} -boot d -nographic -monitor none -no-reboot"
    )
    return script


def _boot_checks(log_text: str) -> dict[str, bool]:
    lower = log_text.lower()
    return {
        "crow_prompt": "crow>" in lower or "crw>" in lower or "shell ready" in lower,
        "no_fatal": "fatal" not in lower,
        "ticks_advanced": bool(re.search(r"ticks[: ]+(\d+)", log_text)) and int(re.search(r"ticks[: ]+(\d+)", log_text).group(1)) > 1000,
        "bp_handled": "#bp" in lower or "exception #bp" in lower,
        "pmm": "pmm" in lower and "2048" in lower,
        "heap": "heap" in lower and "258777088" in lower,
        "heaptest": "heaptest" in lower and "8/8" in lower,
    }


def qa_run(ctx: RoleContext) -> dict[str, Any]:
    """Run the full suite, and optionally the CROW boot smoke, on a fresh worktree."""

    if ctx.worktree is None:
        return ctx.fail("qa has no worktree")
    input_data = ctx.task.get("input", {}) or {}
    patches = [p for p in input_data.get("patches", []) if p]
    if not patches:
        return ctx.fail("qa received no patches")
    ok, error, applied = ctx.apply_patches(patches, ctx.worktree)
    if not ok:
        return ctx.fail("combined patch failed to apply", apply_error=error)
    full_cmd = str(input_data.get("full_test_cmd") or config.FULL_SUITE_CMD)
    full = ctx.command(full_cmd, cwd=ctx.worktree, timeout=600, artifact_name="qa-full-tests.log")
    ctx.check("full test suite", full.ok, (full.stdout + full.stderr)[-4000:])
    tests = [
        {"name": "full suite", "ok": full.ok, "detail": truncate((full.stdout + full.stderr)[-4000:], 4000)},
    ]
    boot_ok = False
    boot_log = ""
    boot_attempts = int(input_data.get("boot_attempts") or config.BOOT_ATTEMPTS)
    if input_data.get("boot", False):
        last: CommandResult | None = None
        for attempt in range(1, max(1, boot_attempts) + 1):
            log_path = ctx.artifact(f"boot-attempt-{attempt}.log")
            ctx._event("boot_start", f"CROW boot attempt {attempt}/{boot_attempts}")
            # Run the scripted boot via a small shell script so the pipe is reproducible.
            script = ctx.artifact(f"boot-attempt-{attempt}.sh")
            script.write_text(_boot_script(ctx.repo) + "\n", encoding="utf-8")
            last = ctx.command(["bash", str(script)], cwd=ctx.worktree, timeout=120, artifact_name=None)
            log_text = last.stdout + "\n" + last.stderr
            boot_log = log_text
            checks = _boot_checks(log_text)
            boot_ok = all(checks.values())
            ctx._event("boot_attempt", f"attempt {attempt}", {"checks": checks, "ok": boot_ok})
            if boot_ok:
                break
        if boot_ok:
            ctx.check("CROW boot smoke", True, f"attempt {attempt} passed")
        else:
            ctx.check("CROW boot smoke", False, (boot_log[-4000:] if boot_log else "no boot output"))
            tests.append({"name": "CROW boot smoke", "ok": False, "detail": truncate(boot_log[-4000:], 4000)})
    else:
        ctx.check("CROW boot smoke", True, "not requested for this run")
    passed = full.ok and boot_ok and all(t["ok"] for t in tests)
    summary = (
        f"QA: full suite {'passed' if full.ok else 'failed'}"
        + ("; CROW boot smoke passed" if boot_ok else "")
        + ("" if input_data.get("boot", False) else "; boot not requested")
    )
    if passed:
        return ctx.finish(
            "pass",
            summary,
            tests=tests,
            boot={"ok": boot_ok, "requested": bool(input_data.get("boot", False)), "log": boot_log[-20000:]},
            patch_paths=[str(p) for p in patches],
        )
    return ctx.fail(
        "QA failed: " + summary,
        tests=tests,
        boot={"ok": boot_ok, "requested": bool(input_data.get("boot", False)), "log": boot_log[-20000:]},
        full_stdout=truncate(full.stdout, 20000),
        full_stderr=truncate(full.stderr, 20000),
    )


# ---------------------------------------------------------------------- security
def security_run(ctx: RoleContext) -> dict[str, Any]:
    """Scan the combined patch for secrets, protected paths, and dangerous ops."""

    if ctx.worktree is None:
        return ctx.fail("security has no worktree")
    patches = [p for p in ctx.task.get("input", {}).get("patches", []) if p]
    if not patches:
        return ctx.fail("security received no patches")
    ok, error, applied = ctx.apply_patches(patches, ctx.worktree)
    if not ok:
        return ctx.fail("combined patch failed to apply", apply_error=error)
    patch_text = "\n".join(Path(p).read_text(encoding="utf-8", errors="replace") for p in patches if Path(p).exists())
    safety = patch_safety(patch_text)
    ctx.check("no protected paths", not safety.get("protected"), str(safety.get("protected")))
    ctx.check("only allow-listed paths", not safety.get("disallowed"), str(safety.get("disallowed")))
    secrets = secret_findings(patch_text, "\n".join(Path(p).read_text(encoding="utf-8", errors="replace") for p in patches if Path(p).exists()))
    ctx.check("no secret-shaped content", not secrets, str(secrets))
    dangerous_patterns = {
        "git push": r"\bgit\s+push\b",
        "git merge": r"\bgit\s+merge\b",
        "git reset --hard": r"\bgit\s+reset\s+--hard\b",
        "git clean -f": r"\bgit\s+clean\s+-f",
        "protected delete": r"(?i)\b(rm|rmdir|del|truncate)\b[^\n;]{0,120}\b(kernel|crates/monc-core|boot/grub)\b",
        "curl pipe": r"\bcurl\s+[^|]*\|\s*(ba)?sh\b",
        "chmod 777": r"chmod\s+777\b",
        "env overwrite": r"\.env\b",
    }
    hits = [name for name, pattern in dangerous_patterns.items() if re.search(pattern, patch_text, re.IGNORECASE)]
    ctx.check("no dangerous patch patterns", not hits, str(hits))
    diff_check = ctx.command(["git", "diff", "--check"], cwd=ctx.worktree, artifact_name="security-diff-check.log")
    ctx.check("diff check clean", diff_check.ok, (diff_check.stdout + diff_check.stderr)[:2000])
    passed = not safety.get("protected") and not safety.get("disallowed") and not secrets and not hits and diff_check.ok
    if passed:
        return ctx.finish(
            "pass",
            f"security scan passed for {len(safety.get('paths', []))} path(s); no secrets, protected writes, or dangerous patterns",
            paths=safety.get("paths", []),
            patches=[str(p) for p in patches],
        )
    return ctx.fail(
        "security failed: " + ", ".join(
            ([f"protected:{p}" for p in safety.get("protected", [])]  # type: ignore[arg-type]
             + [f"disallowed:{p}" for p in safety.get("disallowed", [])]  # type: ignore[arg-type]
             + [f"secret:{s}" for s in secrets]
             + [f"pattern:{h}" for h in hits])
        ),
        protected=safety.get("protected", []),
        disallowed=safety.get("disallowed", []),
        secrets=secrets,
        hits=hits,
    )