# SAMCROS Agent System — Startup and Operating Guide

**Status:** MVP, implemented on `feat/agent-system`, 2027-01-02.  
**Scope:** Host-side Python tooling that plans, delegates, tests, records evidence, and commits allow-listed changes. It is **external to SAMCROS**; the kernel has no agent runtime and Hermes/this system does not run inside the OS.

This guide is the shortest path from a clean shell to a verified run. The design and agent details are in [AGENT_SYSTEM.md](AGENT_SYSTEM.md).

## 1. Requirements

- Python 3.10 or newer (the package uses modern annotations). No third-party Python packages.
- Git with a working identity for commits.
- Optional, only for build/boot demos: QEMU (`qemu-system-i386`), an i686 cross toolchain, GRUB/ISO tooling, and Cargo for the Rust checks.
- A git worktree. The system refuses protected branches and will not push, merge, deploy, or reset.

Check the tools:

```bash
python3 --version
git --version
qemu-system-i386 --version | head -1   # optional
make version-check                     # from the repository root
```

## 2. 60-second smoke test

From the repository root:

```bash
# Verify without committing or booting; this runs the suite and records evidence.
python3 -m agents demo --no-commit --no-boot

# Or run the full verification, including the headless CROW boot smoke test.
python3 -m agents demo --no-commit
```

Expected on success: `status: completed`, `qa: pass`, `integrator: pass`, a budget of 7/20 tasks at depth 2/3, and a report path. Exit code is 0 for `completed` or `ready_for_integration`, 1 for `failed`/`needs_changes`, and 2 for a safety/validation error.

The `--no-commit` flag is important for a first run: it exercises the entire pipeline but leaves the working tree and branch untouched. Inspect the report and evidence, then decide whether to commit.

## 3. Command reference

All commands accept `--repo PATH` (default `.`) and `--json` for machine-readable output.

### `intake` — create a read-only task specification

```bash
python3 -m agents intake \
  --repo . \
  --text "Verify the kernel build and run the full test suite." \
  --paths agents tests \
  --apply-commit \
  --json
```

`intake` snapshots the repository (branch, HEAD, dirty state, inventory, Makefile targets), detects the relevant agent families, applies safety/prohibition checks, and writes a task spec under `agents/state/tasks/`. It does not execute anything. `--apply-commit` only records that a commit is requested; it does not authorize a commit by itself.

### `run` — execute a task with bounded delegation

```bash
python3 -m agents run \
  --repo . \
  --task-id <id-from-intake> \
  --branch feat/agent-system \
  --paths agents tests \
  --apply-commit \
  --no-boot \
  --run-id my-run
```

Or provide the task text directly:

```bash
python3 -m agents run --repo . --text "Audit the build and test pipeline." --no-boot --no-publish
```

Useful flags:

- `--paths` — explicit commit paths. Every changed file must be covered; unrelated changes block the commit by design.
- `--apply-commit` — request a commit after QA passes. `--no-apply-commit` overrides a recorded request.
- `--no-boot` — skip the QEMU CROW boot smoke test.
- `--rebuild-iso` — rebuild the ISO before verification. Back up the current ISO first; see [AGENT_SYSTEM.md](AGENT_SYSTEM.md#build-and-boot).
- `--no-publish` — keep evidence in the run directory only.
- `--run-id` — override the run directory name.

`run` returns after the orchestrator finishes. The report and evidence are written under `agents/state/runs/<run-id>/`; evidence is published to `agents/evidence/` unless `--no-publish` is used.

### `status` and `report`

```bash
python3 -m agents status --repo . --json
python3 -m agents report --repo . --run-id <run-id>
```

`status` lists recent runs with task/status/branch/commit. `report` prints the human-readable report. The machine-readable report includes task findings, QA/integrator reviews, changed files, budget usage, and the commit object when one was made.

### `demo` — end-to-end verification/commit demo

```bash
# Verification only (no commit, no boot for speed)
python3 -m agents demo --repo . --no-commit --no-boot

# Full verification with boot, no commit
python3 -m agents demo --repo . --no-commit

# Verify and commit the allow-listed handover on the feature branch
python3 -m agents demo --repo . \
  --branch feat/agent-system \
  --paths .gitignore agents tests README.md CHANGELOG.md \
           docs/AGENT_SYSTEM.md docs/AGENT_SYSTEM_STARTUP.md docs/BUILD_STATUS.md
```

The demo uses a verification plan (kernel, monC, CROW, builder, QA with an integrator child), runs the independent suite and boot smoke test when enabled, and asks the integrator to commit only the allow-listed paths after QA passes. `--no-commit` is the default-safe choice for a first run.

The demo's default path list includes `.gitignore`, `agents`, `tests`, the two agent-system docs, `README.md`, and `docs/BUILD_STATUS.md`. Pass explicit `--paths` if you have also changed `CHANGELOG.md` or other files; the commit will refuse to run if any changed file is outside the list.

## 4. Safety model (what the system will and will not do)

**Will:**

- Work on an isolated feature branch (default `feat/agent-system`).
- Plan within hard budgets: depth 3, 5 children per task, 20 total tasks, 2 retries per task.
- Validate the plan before execution and reject self-replication, duplicate (agent, goal) loops, unknown agents, over-budget children/tasks/depth, and invalid branches.
- Run independent checks and record a QA review before any commit.
- Scan the worktree, staged diff, commit message, and boot log for secret-shaped content; refuse the commit if a secret is found.
- Commit only explicit paths on a non-protected branch, and only when every changed file is allow-listed and the index has no unrelated staged work.
- Publish redacted evidence with SHA-256 manifests.

**Will not:**

- Push, merge, rebase, reset, clean, remove/rename files, checkout discarded changes, amend, or commit with `-a/--all/--force/--no-verify`.
- Commit to `main`, `master`, `release`, or `stable`.
- Commit when unrelated user changes are present, or when a secret is detected.
- Apply automatic code patches or rewrite kernel/Rust/CROW source. The MVP verifies and reports; implementation changes require explicit allow-listed paths or human-approved patches.
- Make system changes, install packages, or escalate privileges.
- Treat validation as authorization. A passing QA review is not permission to touch paths outside the explicit allow-list.

If a commit is refused because of unrelated changes, preserve those changes. Commit or stash them in a separate, reviewed step; do not ask the agent to overwrite them.

## 5. Reading a run

Report statuses:

- `completed` — all tasks succeeded, QA and integrator reviews passed, and any requested commit was applied.
- `ready_for_integration` — checks passed, but no commit was applied (for example, no commit requested or the commit was intentionally skipped).
- `needs_changes` — QA/integration review found issues; no commit (or a commit was withheld).
- `failed` — a task failed after retries, or the plan was rejected by the budget/plan validator.

A run may show warnings from a retried attempt even when the final review passes. The report includes the final review and the full task findings; read the findings rather than assuming the first attempt is the result. `commit: None` means no commit was made, not that the run failed.

Evidence layout:

```
agents/state/runs/<run-id>/
  evidence.jsonl        # append-only, redacted, one JSON object per line
  report.json           # machine-readable final report
  report.md             # human-readable report
  artifacts/            # command logs, boot serial log, patches, changed files
agents/evidence/
  evidence.jsonl        # published copy of the latest run
  report.json / report.md
  manifest.json         # SHA-256/byte sizes of the published files
  artifacts/            # published artifacts (for example the boot log)
```

`agents/state/` is gitignored. Published evidence in `agents/evidence/` is intentional and can be allow-listed for a commit. The manifest hashes are of the published files; verify with `sha256sum` if you need independent confirmation.

## 6. Build and boot

Build/boot verification is separate from the agent-system unit tests. The current prebuilt ISO is `build/samcros-genesis-v0.5.iso` (10,416,128 bytes, SHA-256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`). The repository's `boot/grub/grub.cfg` currently uses `set default=0`, which is the Graphical Desktop entry; the CROW entry is index 1. The QA agent selects the CROW entry from the GRUB menu for headless boot. If you change the default to CROW (index 1), the QA detects that and does not send a menu selection.

Manual CROW boot (the menu must be allowed to settle; the Down/Enter selects the second entry):

```bash
( sleep 3; printf '\033[B\r'; sleep 15;
  printf 'ticks\r'; sleep 2; printf 'ticks\r'; sleep 2;
  printf 'int3\r'; sleep 2; printf 'pmm\r'; sleep 2;
  printf 'heap\r'; sleep 2; printf 'heaptest\r' ) |
timeout 45 qemu-system-i386 -machine pc -accel tcg -m 256M \
  -cdrom build/samcros-genesis-v0.5.iso -boot d -nographic \
  -monitor none -no-reboot
```

A `timeout` exit status of 124 is expected: the CROW shell blocks after the prompt. Assert on `Boot profile: CROW ENVIRONMENT`, `Kernel entry: PASS`, `CROW serial shell ready`, `crow>`, a two-reading tick delta near 100 Hz, `EXCEPTION #BP ... handled`, PMM free frames > 0, full heap reclaim, and `heaptest` 8/8 with `realloc 128: 1 ok`. There must be no `FATAL`.

The desktop/framebuffer profile is not headless-verified (`-nographic` supplies no framebuffer); the verified profile is CROW. See [BUILD_STATUS.md](BUILD_STATUS.md) for the current matrix and the recorded boot log details.

## 7. Troubleshooting

- **Integrator refuses with `outside allow-list: <path>`**: the working tree has a changed file not covered by `--paths`. Either add it to `--paths` if it is part of the intended change, or leave it out and commit it separately. The system will not overwrite unrelated work.
- **Integrator refuses with `unrelated changes present`**: same cause; there are modified/untracked files outside the allow-list. Preserve them and commit them in a separate review.
- **`Evidence recorded` check fails**: the run directory has no non-empty `evidence.jsonl` before the integrator runs. Normally the architect writes a plan note first; when constructing a plan manually, log a plan/note entry or ensure evidence is enabled.
- **Boot checks fail but the suite passes**: the ISO is missing, the GRUB default/menu selection did not reach CROW, or the serial log lacks the expected markers. Check `agents/state/runs/<run-id>/artifacts/boot/qemu-crow-serial.log`; use the manual CROW boot above. The desktop profile is not a substitute for the CROW serial shell.
- **Retry warnings appear but the final QA passes**: the first attempt hit a transient issue; the system retried within the 2-retry budget. The final review is authoritative; the findings remain visible for audit.
- **`make test` failures**: read the report findings and the underlying command output. The agent-system tests use temporary git repos and do not modify the SAMCROS source.

## 8. What to send back after a run

For a handover, include: the task ID/run ID, the report status, QA/integrator verdicts, the commit hash and `git show --stat` (if committed), the evidence manifest path, and any warnings/limitations. Do not paste secrets; the evidence is redacted, but review any new logs before sharing them.

See [AGENT_SYSTEM.md](AGENT_SYSTEM.md) for architecture, agent responsibilities, budgets, evidence format, and known limitations.