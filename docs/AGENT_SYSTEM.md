# SAMCROS Host-Side Multi-Agent Development System

**Status:** Working MVP, implemented on `feat/agent-system`, 2027-01-02.
**Scope:** A Python host-side package (`agents/`) that turns a repository-aware task into a bounded plan, delegates it to specialized agents, runs independent checks, records redacted evidence, reviews the result, and commits only explicit allow-listed paths. It is **external to SAMCROS**: Hermes/this system runs on the host, and the kernel has no agent runtime. The OS remains a kernel/language-tooling foundation.

This document describes the implementation. The startup/operating guide is [AGENT_SYSTEM_STARTUP.md](AGENT_SYSTEM_STARTUP.md). Build/boot status is in [BUILD_STATUS.md](BUILD_STATUS.md).

---

## 1. What it is and is not

**Is:**

- A repository-aware task intake that records the branch, HEAD, dirty state, inventory, Makefile targets, and suggested agents.
- A planner/executor with hard recursion budgets, retries, findings, and QA/integrator reviews.
- Seven agent roles plus a coordinator: architect, kernel, monC, CROW, builder, QA, and integrator.
- An append-only, redacted evidence log with SHA-256 manifests and a publishable evidence directory.
- A git guardrail that commits only explicit paths on a non-protected feature branch, after QA passes, with no secrets and no unrelated changes.

**Is not:**

- A kernel-resident agent runtime or an OS service. SAMCROS v0.5.0 has no agent runtime in the kernel; this is host-side tooling.
- An autonomous code generator. The MVP does not rewrite kernel/C/Rust/CROW source automatically. It inspects, verifies, reports, and commits allow-listed changes when a human has requested them.
- A deployment, push, merge, or release system. It never pushes or merges; merging into `main` requires a human.
- A security boundary or a replacement for review. Validation is not authorization; a passing QA review does not grant permission to touch paths outside the allow-list.
- A guarantee that every possible task is supported. Unknown/unsupported work is reported as such rather than fabricated.

---

## 2. Architecture

```
task text
  -> intake (repo snapshot, safety, suggestions, options, allowed paths)
  -> spec (read-only JSON under agents/state/tasks/)
  -> architect (plan: coordinator + agents, acceptance, risks)
  -> plan validator (budgets, agent names, self-replication, loops)
  -> orchestrator (execute tree, retry, findings, reviews, budget accounting)
       |-> kernel / monC / crow / builder / QA / integrator agents
       |-> evidence log (commands, findings, reviews, notes; redacted)
       |-> QA review (independent suite + optional CROW boot)
       |-> integrator review (allow-list, secrets, evidence, branch, commit)
  -> report (status, tasks, findings, reviews, changed files, commit, budget)
  -> publish evidence (agents/evidence with manifest) and/or commit
```

### Core modules

| Module | Responsibility |
|---|---|
| `agents/intake.py` | Read-only task intake; repo snapshot; safety/prohibition detection; agent detection; allowed paths; options; spec ID. |
| `agents/budget.py` | `RunBudget`: depth 3, 5 children, 20 tasks, 2 retries; duplicate-task and retry-limit enforcement. |
| `agents/plan.py` | `Plan`/`PlanNode`; `validate_plan` enforces agent names, depth, child count, total tasks, self-replication, and duplicate (agent, goal) loops. |
| `agents/orchestrator.py` | Executes the plan tree, retries failed attempts up to the budget, collects findings, stores QA/integrator reviews, builds the report, publishes evidence, and applies the commit decision. |
| `agents/agents/base.py` | `Agent` base class: registry metadata, allowed commands, `run`, `result`, logging helpers. |
| `agents/agents/architect.py` | Chooses a verification/implementation/generic plan; writes the plan note; reports plan stats. |
| `agents/agents/kernel.py` | Kernel build/ELF/Multiboot2 validation and relevant checks. |
| `agents/agents/monc.py` | monC Python reference tests, Rust core, C ABI smoke, and compatibility checks. |
| `agents/agents/crow.py` | CROW assembler tests/examples and assembler checks. |
| `agents/agents/builder.py` | Build tools, ISO/profile/GRUB state, and rebuild behavior when requested. |
| `agents/agents/qa.py` | Independent suite, CROW headless boot smoke test, timer/fault/heap checks, and the QA review. |
| `agents/agents/integrator.py` | QA/allow-list/secret/evidence/branch review, patch mode, and allow-listed commit. |
| `agents/evidence.py` | Append-only JSONL, redaction, SHA-256, publish/copy artifacts, manifest. |
| `agents/gitguard.py` | Branch allowlist, safe git subcommand allowlist, explicit-path staging/commit, secret scans, no destructive operations. |
| `agents/repo.py` | Git metadata, changed files, diff, Makefile targets, inventory, ISO path. |
| `agents/cli.py` | `intake`, `run`, `status`, `report`, `demo`; option merging; JSON/summary output; exit codes. |
| `agents/models.py`, `util.py`, `errors.py` | Data models, command/result/evidence helpers, redaction/hash utilities, error types. |

The orchestrator is the only component that runs tasks; agents are invoked by name and must be registered. A plan containing an unknown agent is rejected before execution.

---

## 3. Agents

| Agent | Role | Typical checks | Output / gate |
|---|---|---|---|
| `architect` | Turn the task into a bounded plan; state acceptance criteria and risks. | Plan validation; repo-aware plan selection. | Plan + stats; no shell changes. |
| `kernel` | Verify the kernel build and ELF/Multiboot2 validation; inspect relevant kernel behavior. | `make kernel`/`make validate` with i686 tools when requested; repository validator. | Findings and command evidence; no commit. |
| `monc` | Verify monC Python reference, Rust core, C ABI, and compatibility. | `make monc-rust-test`, `make monc-abi-test`, Python/monC checks. | Findings/command evidence; no commit. |
| `crow` | Verify the CROW assembler tests, examples, and assembler behavior. | `make crow-test`/assembler checks; example assembly when requested. | Findings/command evidence; no commit. |
| `builder` | Verify build tools, ISO artifact, profiles, and GRUB state; rebuild only when requested. | Tool/ISO/profile/GRUB checks; optional ISO rebuild. | Findings/warnings (including the desktop-default note); no commit. |
| `qa` | Run the independent suite and optional CROW boot smoke test; produce the QA review. | `make version-check`, `make test`, Rust/ABI/PMM/heap; QEMU CROW boot with ticks/`int3`/PMM/heap/`heaptest`; 16 checks in the full smoke. | QA review (pass/fail) with checks; gates the integrator. |
| `integrator` | Review evidence and commit only allow-listed paths on a feature branch. | QA verdict, branch, changed files vs allow-list, secrets, evidence, no merge/push/deploy/amend; patch mode when no commit is requested. | Integrator review; optional commit object. |

The QA agent runs the suite independently of the individual implementers; the integrator reviews the QA verdict and the worktree. The integrator's commit is the only write operation in the normal flow, and it is gated by the git guard.

### Plan shapes

- **Verification** (the demo/default): kernel, monC, crow, builder, and QA; QA has an integrator child. The integrator receives `apply_commit`, `paths`, and the QA verdict.
- **Implementation**: inspect kernel/monC/CROW/build inputs, then QA/integrator; the MVP does not auto-apply patches, so this plan reports findings and proposed changes rather than silently rewriting work.
- **Generic**: QA (with an integrator child) for tasks outside the built-in specialized checks.

Plans include acceptance criteria and risks. The architect logs the plan in evidence before execution.

---

## 4. Budgets, retries, and failure behavior

Hard limits (validated before any child executes):

- Max depth: **3**
- Max children per task: **5**
- Max total tasks: **20**
- Max retries per task: **2** (3 attempts total)

The validator rejects:

- Unknown agents.
- Self-replication (an agent as its own descendant).
- Duplicate `(agent, goal)` pairs along a path (loop guard).
- More than 5 children, depth > 3, or > 20 tasks.
- Invalid branch names / protected branches at commit time.

Execution semantics:

- A task failing an attempt is retried up to the budget; each attempt is recorded with findings. The final result includes the last attempt and the finding history.
- Retry exhaustion marks the task failed; the report status becomes `failed` (or `needs_changes` if the failure is a review gate rather than an execution failure).
- A plan/budget rejection fails the root before children run; the report shows the root error and no partial child tasks.
- The integrator preserves a commit made in an earlier attempt across a retry (stored on the task input) so a post-commit evidence/retry does not report `commit: None` or lose the commit.
- Report statuses: `completed`, `ready_for_integration`, `needs_changes`, `failed`. `commit: None` means no commit was applied; it is not by itself a failure.

The demo may show warnings from an earlier boot attempt if the QA task retried; the final QA/integrator verdicts and the full findings are authoritative. The current QA boot has a menu-settling delay and a default-aware selection; a transient first-attempt boot failure can still be retried within budget.

---

## 5. Evidence and redaction

- `agents/state/runs/<run-id>/evidence.jsonl` is append-only: one JSON object per line with `schema`, `id`, `ts`, `task_id`, `agent`, `kind`, `summary`, and `data`.
- Entry kinds include command results, findings, reviews, and notes. Raw command stdout/stderr and artifacts are stored under `artifacts/`; the JSONL references them.
- Evidence is redacted before writing. `agents/util.py` redacts common secret shapes (API keys/tokens/passwords, Bearer values, private-key blocks) and any values supplied via environment secret settings; findings record labels/patterns, not values.
- `EvidenceLog.publish` copies the redacted JSONL, report, and artifacts into `agents/evidence/`, writes `report.json`/`report.md`, and creates `manifest.json` with SHA-256 and byte sizes for every published file. The manifest is self-consistent and can be verified.
- `agents/state/` is gitignored; `agents/evidence/` is the intended publishable snapshot. If you commit evidence, review it first; the published copy is a snapshot, not a live tail.
- The secret scanner also scans boot logs and commit messages. Test fixtures are assembled from parts so the repository's own test sources do not contain literal secret-shaped strings that the guard would misclassify.

---

## 6. Git safety and commit behavior

The system operates on an isolated feature branch (default `feat/agent-system`). It refuses protected branches (`main`, `master`, `release`, `stable`) and invalid branch names.

Allowed git operations are narrow:

- Read-only: `status`, `diff`, `log`, `show`, `rev-parse`, `ls-files`, `ls-tree`, `cat-file`, `describe`, `remote`, `show-ref`.
- Branch creation: `git switch -c <new-feature-branch>` only.
- Staging: `git add -- <explicit paths>` only; `-A/--all/.` is forbidden.
- Commit: `git commit -m <message>` with explicit paths; no `-a/--all/--amend/-f/--force/--no-verify`.
- Unstaging: `git restore --staged -- <paths>` only.

Forbidden: `push`, `merge`, `rebase`, `reset`, `clean`, `rm`, `mv`, `checkout` (including discarding), and any other subcommand not in the allowlist.

Commit preconditions:

1. Current branch is non-protected and valid.
2. Every supplied path exists and is inside the allow-list.
3. Every changed/untracked file is inside the allow-list; unrelated changes block the commit so user work is preserved.
4. The index has no staged changes outside the allow-list.
5. The worktree content, staged diff, and commit message contain no secret-shaped content.
6. The staged diff has no whitespace errors.

The commit message for the integrator is fixed: `feat(agents): add SAMCROS multi-agent development system`. The commit object includes the hash, subject, paths, branch, timestamp, and output (truncated). No push, merge, deploy, or amend occurs. The user reviews `git show --stat`/diff before merging; the system does not merge.

Patch/report mode (no commit requested) writes `artifacts/integrator.patch` and `artifacts/changed-files.txt` and records the changed-file list without writing.

---

## 7. CLI and demo

```bash
# Read-only intake
python3 -m agents intake --repo . --text "..." --paths agents tests --apply-commit --json

# Execute a task (bounded; commit only if requested and QA passes)
python3 -m agents run --repo . --task-id <id> --branch feat/agent-system \
  --paths agents tests --apply-commit --no-boot

# Status/report
python3 -m agents status --repo . --json
python3 -m agents report --repo . --run-id <run-id>

# End-to-end demo
python3 -m agents demo --repo . --no-commit --no-boot     # fast verification
python3 -m agents demo --repo . --no-commit                # with CROW boot
python3 -m agents demo --repo . --branch feat/agent-system \
  --paths .gitignore agents tests README.md CHANGELOG.md \
           docs/AGENT_SYSTEM.md docs/AGENT_SYSTEM_STARTUP.md docs/BUILD_STATUS.md
```

`demo` runs the verification plan and the integrator. `--no-commit` is verification-only; the default (without `--no-commit`) requests a commit after QA passes. `--no-boot` skips QEMU; `--rebuild-iso` rebuilds the ISO (back up the current image first). Exit codes: 0 for `completed`/`ready_for_integration`, 1 for `failed`/`needs_changes`, 2 for safety/validation errors.

The demo's default path list is `.gitignore`, `agents`, `tests`, `docs/AGENT_SYSTEM.md`, `docs/AGENT_SYSTEM_STARTUP.md`, `README.md`, and `docs/BUILD_STATUS.md`. If you also change `CHANGELOG.md` or other files, pass them in `--paths`; otherwise the integrator will refuse the commit as an out-of-allow-list change. This is intentional: the commit must be explicit and reviewable.

---

## 8. Tests and current results

The agent system has 51 dedicated tests in `tests/test_agents_*.py`; the full `make test` suite is **65 tests** (14 pre-existing SAMCROS/host tests + 51 agent-system tests). Latest full run: **65 tests, OK** (2027-01-02).

| Test file | Coverage |
|---|---|
| `tests/test_agents_budget.py` (11) | Documented limits; depth/child/total/retry/duplicate enforcement; plan validation for self-replication, too many children, duplicate-agent goal loops, unknown agents. |
| `tests/test_agents_intake.py` (6) | Repo snapshot/Makefile targets; force-push refusal; prohibition-not-request; agent detection; allowed paths; empty task. |
| `tests/test_agents_evidence.py` (8) | Redaction of token/Bearer/private-key shapes; findings do not leak values; valid redacted JSONL; findings/reviews; publish redaction and hashes; SHA-256; non-destructive snapshot preservation and index; evidence hash verification/tampering. |
| `tests/test_agents_gitguard.py` (9) | Refuses commits on main; allow-list/unrelated changes; secret worktree/commit message; no-op commit; destructive git commands; branch guard; dotfile allow-listed path commits; generated boot-log whitespace allowed while source whitespace still refuses. |
| `tests/test_agents_dependencies.py` (5) | Dependency DAG validation (cycles, missing deps), Kahn execution order, blocked descendants, retry/commit preservation, and verification-plan edges (verifiers -> QA -> integrator). |
| `tests/test_agents_qa_retries.py` (3) | QA boot recovery on the second attempt, all-attempt failure recording, and no false recovery on a single successful attempt. |
| `tests/test_agents_orchestrator.py` (5) | Retry-success and retry-exhaustion budgets; plan rejection before execution; real integrator allow-listed commit; real integrator secret refusal with no commit. |
| `tests/test_agents_cli.py` (4) | CLI help; intake writes a read-only spec; run requires a task; status/report. |

Related host suites (separate from the 65 Python tests): Rust monC 10/10, C ABI smoke 5/5, PMM host tests pass, heap host tests pass, version gate 0.5.0, kernel/ISO build and validator. The full `make test` also runs the version gate and the pre-existing Python regression suite.

The real Integrator tests use temporary git repos and verify both the allow-listed commit and the secret refusal/no-commit paths. They do not modify the SAMCROS source or the prebuilt ISO.

### Build/boot evidence

- Prebuilt ISO: `build/samcros-genesis-v0.5.iso`, 10,416,128 bytes, SHA-256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`.
- The current `boot/grub/grub.cfg` uses `set default=0` (Graphical Desktop). The CROW entry is index 1. The QA agent selects the CROW entry from the GRUB menu; it detects a future default=1 and does not send a selection. A manual CROW boot with the menu settled produced: `Boot profile: CROW ENVIRONMENT`, `Kernel entry: PASS`, `CROW serial shell ready`, `crow>`, ticks 1364→1566 (~100 Hz), `EXCEPTION #BP ... handled`, PMM 65536 total/2048 free, heap 258,777,088 free, `heaptest` realloc 128 ok/full reclaim, no `FATAL`. The QA full smoke reports 16/16 checks pass (six suite checks plus boot markers/timer/fault/heap/heap-self-test/no-secrets).
- The desktop/framebuffer profile is not headless-verified; CROW is the verified serial profile. The builder records the desktop-default and framebuffer limitations as warnings, not failures.

See [BUILD_STATUS.md](BUILD_STATUS.md) for the full matrix and the recorded verification run.

---

## 9. Known limitations

- **MVP scope:** host-side orchestration and gated commits only; no kernel-resident agents, no automatic patch generation/application, no full monC v2 runtime, no scheduling/paging/filesystems/network in the OS.
- **No push/merge/deploy:** the system never pushes or merges; a human must review and merge. The feature branch is isolated, but the user must decide the integration path.
- **Desktop profile:** the GRUB default is the Graphical Desktop entry; only the CROW serial profile is headless-verified. The desktop/framebuffer path needs a graphical harness.
- **Boot timing/flakiness:** the QA boot selects the CROW entry after the GRUB menu settles; a transient first-attempt failure can trigger a retry within the 2-retry budget. The final report/verdicts are authoritative, but the warning history remains visible.
- **Evidence scope:** `agents/state/` run artifacts are gitignored; `agents/evidence/` is a published snapshot. The manifest hashes the published copy, not every intermediate file. Secrets are redacted by pattern; a novel secret format could evade detection, so review before committing/sharing.
- **Repo-specific assumptions:** the QA boot parses `boot/grub/grub.cfg` for the default index and expects the CROW entry to be selectable; changes to the menu/entries may require updating the QA logic.
- **No deployment/installation:** no system changes, package installs, privilege escalation, or production deploys are performed.
- **Audit trail:** the branch may contain earlier sync/chore commits from the development process; the final feature commit and its diff are the reviewable handover. The system does not rewrite history.

---

## 10. Changed-file map (handover guide)

New/modified files for this MVP (the final commit's `git show --stat` is authoritative):

- Core package: `agents/__init__.py`, `__main__.py`, `budget.py`, `cli.py`, `errors.py`, `evidence.py`, `gitguard.py`, `intake.py`, `models.py`, `orchestrator.py`, `plan.py`, `repo.py`, `util.py`.
- Agents: `agents/agents/{__init__,base,architect,kernel,monc,crow,builder,qa,integrator}.py`.
- Tests: `tests/agents_support.py`, `test_agents_budget.py`, `test_agents_cli.py`, `test_agents_dependencies.py`, `test_agents_evidence.py`, `test_agents_gitguard.py`, `test_agents_intake.py`, `test_agents_orchestrator.py`, `test_agents_qa_retries.py`.
- Docs: `docs/AGENT_SYSTEM.md`, `docs/AGENT_SYSTEM_STARTUP.md`, updated `docs/BUILD_STATUS.md`, `README.md`, `CHANGELOG.md`.
- Published evidence: `agents/evidence/` (latest run, manifest, artifacts), with `agents/state/` gitignored.
- `.gitignore` keeps `agents/state/` out of commits.

Do not treat this list as a substitute for the commit diff; review the final commit before merging.