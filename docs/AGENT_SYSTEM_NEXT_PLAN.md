# SAMCROS Agent System — Next Implementation Plan

**Base:** `31a6c29` (final phase-2 evidence) on `feat/agent-system`; P1 work is isolated on `p1-stability`.
**Phase:** P1 stability (first-boot reliability, demo-e2e/CI/evidence hashes), then P2 kernel interfaces/ABI/syscalls/runtime.
**Status:** P1 implementation and local verification complete. Final commit-enabled demo `8dd5aad76a1ca3d18b0a5751adaad0b5d65c0d8e` on `p1-stability`; QA 16/16 first attempt 1/1; integrator pass; snapshot `agents/evidence/runs/demo-20270102T182125Z/`; index manifest SHA-256 `54e95d68a40980a34d968855bb728aa9127ffc702efb927ea9c085a79e2eed97`; `make verify-evidence` 88 files/0 errors. Final evidence commit: this commit (hash recorded in the final response). See `docs/AGENT_SYSTEM_P1_REPORT.md` and `agents/evidence/boot-stress/`.

## Baseline (verified)

- Branch `feat/agent-system`, clean working tree; `d3c034912eff` is an ancestor of HEAD.
- `make test`: 64 tests OK (14 pre-existing + 50 agent-system).
- Final feature commit `d3c0349` includes the git-guard dotfile fix, regression test, docs, and handover.
- Final evidence commit `ad7a905` publishes the final report/manifest/artifacts; the report names `d3c0349`.
- Prebuilt ISO SHA-256: `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`.
- Protected: `kernel/src/kernel.c`, `crates/monc-core/src/lib.rs`, `boot/grub/grub.cfg`, the ISO. No rebuild/replace without approval.
- Existing evidence at `agents/evidence/` is preserved; new runs must not overwrite it.

## Implementation results (phase 2)

All five priority areas were implemented and tested; the final commit-enabled demo is the last end-to-end verification.

1. **Dependency-aware planning/execution — closed.** `agents/plan.py` adds `execution_order` (Kahn over tree + `depends_on`, deterministic ready set, cycle detection) and `validate_plan` validates the combined DAG. The orchestrator executes in that order, gates each node on dependency success, marks unmet dependents `blocked` with zero attempts, and blocks their tree descendants. `Task.attempt_history` (with `commit_input`) records every attempt; retry preserves the integrator `_commit_info`. Tests cover order, cycles, missing deps, blocked descendants, independent branches, retry-then-succeed, and the default verification-plan edges.
2. **Retry/recovery and commit preservation — closed.** Attempt history is in the report; a commit before a retry remains visible in `attempt_history[].commit_input` and the final attempt commit. The 2-retry budget is unchanged. Tests assert the first failed attempt, the successful retry, and that the dependent runs only after the committer succeeds.
3. **Multi-attempt QA — closed.** QA boot defaults to 2 attempts (`--boot-attempts` overrides). Each attempt gets a serial log; a later pass records a medium “Boot recovered on retry” finding and the attempt count; all failures record every attempt. The QA summary reports the attempt. A single successful attempt records no recovery.
4. **Non-destructive evidence snapshots — closed.** `EvidenceLog.publish_snapshot` writes `agents/evidence/runs/<run_id>/` plus a root `index.json`; existing snapshot files/manifests are never modified. The orchestrator records `published_snapshot` in the report. The final evidence commit adds the new snapshot while preserving the old root snapshot.
4. **P1 stability — closed locally and in the final evidence commit.** Final demo `8dd5aad76a1ca3d18b0a5751adaad0b5d65c0d8e`; QA 16/16 first attempt 1/1; integrator pass; snapshot `agents/evidence/runs/demo-20270102T182125Z/`; index manifest SHA-256 `54e95d68a40980a34d968855bb728aa9127ffc702efb927ea9c085a79e2eed97`; `make verify-evidence` 88 files/0 errors; boot stress final 30/30 (baseline 18/20; intermediate 27/30/19/20 preserved); CI stability job builds the ISO and runs P2 interop/runtime; the 100-run stress is running. P2 host-side interop is 4/4; the runtime-boundary harness found the native monC shell-wiring limitation; P2 is not runtime-closed and the native wiring/kernel+ISO rebuild/P3/OS changes require explicit approval. Final evidence commit: this commit (hash recorded in the final response).
5. **Explicit dependencies/reproducible demo — closed.** The architect links verifiers -> QA -> integrator in verification/implementation plans; the generic plan links integrator -> QA. The no-commit demo passed with QA 16/16, integrator pass, 7/20 tasks, depth 2/3, boot attempt 1, and a new published snapshot. The old root evidence hashes were unchanged.

Test totals: **65 tests** (14 pre-existing host + 51 agent-system), including 5 dependency tests, 3 QA-retry tests, the extra evidence snapshot/verifier-tampering tests, and the generated-log gitguard test. `make test` passes 65/65. The final commit-enabled demo completed with commit `8c0019e2eddfe4016a6d42ae7bb774424350167a`, QA 16/16 (boot recovered on attempt 2/2), integrator pass, and final snapshot `agents/evidence/runs/demo-20270102T171223Z/`; the final evidence commit adds that snapshot/index and this updated plan/report. Failed final-demo attempts are preserved in chore `25396c6`; old evidence is preserved. P1 final first-attempt stress is 30/30; `make verify-evidence` passes and the tampering test fails; the CI stability job is added. See `docs/AGENT_SYSTEM_P1_REPORT.md`.

## Gaps to close

1. **Dependencies are planned but not executed in dependency order.** `PlanNode.depends_on` exists and `validate_plan` checks that IDs exist, but the orchestrator runs the tree recursively in tree order. There is no cycle detection over dependencies and no explicit dependency gating. A node can run before a cross-branch dependency, and a failed dependency does not block its dependents.
2. **Retry history is implicit.** The orchestrator retries a task and records findings, but the report does not expose a stable attempt history; commit/side-effect state is only preserved via the integrator's `_commit_info` input. A retry after a commit should not re-commit.
3. **QA has one boot attempt per task.** The orchestrator can retry the whole QA task, but there is no in-task boot attempt loop, per-attempt log/hash, or explicit recovery record. A transient boot failure costs a full suite rerun.
4. **Evidence publication overwrites the published snapshot.** `EvidenceLog.publish` writes `evidence.jsonl`, `report.json`, `report.md`, and `manifest.json` into `agents/evidence`. That is useful for a release snapshot but violates “never overwrite existing evidence” for new runs.
5. **The default plan relies on tree order, not explicit dependencies.** The verification plan lists kernel/monc/crow/builder then QA then integrator, but does not encode the dependencies; a future plan edit could break the guarantee.

## Implementation plan

### A. Dependency-aware planning and execution

- Add `execution_order(plan)` in `agents/plan.py`: Kahn topological sort over tree edges (parent before child) and `depends_on` edges (dependency before dependent). Return a deterministic order and expose it in plan metadata/stats.
- Harden `validate_plan`: detect cycles in the combined graph (tree + dependencies) and report the cycle path; keep the existing limits, agent-name, self-replication, duplicate-goal, and missing-dependency checks.
- Replace recursive execution with an ordered executor:
  - Execute the coordinator root, then each non-root node in dependency order.
  - Before running a node, verify every dependency is `succeeded`; if not, mark the node `blocked`, record the unmet dependencies, and block its tree descendants without running them.
  - If a task permanently fails, later dependents are blocked; independent tasks may still complete. Report status distinguishes `blocked` from `failed`/`completed`.
  - Preserve parent/child IDs and the budget; blocked nodes are still represented in the report with zero attempts.
- Add tests: dependency order, cycle rejection, missing dependency rejection, failed dependency blocks dependents, independent branches still run, retry-then-succeed allows dependents.

### B. Retry and recovery

- Add `attempt_history` to `Task`: one entry per attempt with attempt number, status, summary, commit (if any), and any changed files/side-effect marker. Include it in task dicts and the run report.
- Preserve commit/side-effect state across retries: the integrator's `_commit_info` remains in task input; the executor must not clear it on retry. Add a test where a commit exists before a retry and the task succeeds, asserting no second commit and the history shows the prior commit.
- Add a bounded deterministic backoff (already 0.25 s; keep or make attempt-scaled) and record every retry reason. Keep the 2-retry limit and task-level retry behavior.

### C. Multi-attempt QA reliability

- Add a QA boot attempt loop (default 2 attempts, configurable via task input `boot_attempts`): each attempt gets its own serial log/sha256 and command evidence; attempts stop early if one passes.
- If an attempt passes after earlier failures, QA passes but records a recovery finding and the full attempt history. If all attempts fail, QA fails with every attempt’s findings; the orchestrator may retry the QA task within its budget.
- Keep the 16 QA checks for the successful attempt; expose `boot.attempts`, `boot.passed_attempt`, and per-attempt logs/sha256 in the report. Add a test with a flaky boot (first fail, second pass) and an all-fail case.

### D. Non-destructive evidence snapshots

- Add `EvidenceLog.publish_snapshot(destination_root, run_id, report)`: writes a new `runs/<run_id>/` snapshot (evidence.jsonl, report.json/md, artifacts, manifest.json) and a root `index.json` listing snapshots. Existing snapshot files are never modified.
- Orchestrator publishes to `agents/evidence/runs/<run_id>` and records `published_snapshot` in the report. The existing root snapshot (`agents/evidence/`) remains the prior release.
- Add a test: publish two snapshots; assert the first snapshot’s files/hashes are unchanged and the index has both entries.
- Add the final new snapshot to a final evidence commit; do not rewrite the old `agents/evidence/` root files.

### E. Explicit dependencies and reproducible demo

- Update the architect verification/implementation plans so QA explicitly depends on kernel/monc/crow/builder and the integrator explicitly depends on QA. Keep the tree structure but encode the edges.
- Add a `demo-e2e` Makefile target (or documented exact command) using the new dependency-aware plan and a dedicated run ID; the demo publishes a new evidence snapshot, not the old root.
- Add a dependency-plan test that asserts QA runs after all four verifiers and the integrator after QA.

### F. Documentation and final report

- Update `docs/AGENT_SYSTEM.md`, `docs/AGENT_SYSTEM_STARTUP.md`, `docs/BUILD_STATUS.md`, README, and CHANGELOG with the new execution/retry/QA/evidence behavior, the new test count, and the reproducible demo command.
- Add `docs/AGENT_SYSTEM_PHASE_REPORT.md` with baseline, changes, changed files, commits, test/boot results, limitations, and next steps.
- Run `make test`, the full QA boot, secret scans, and the final commit-enabled demo on the committed tree. Verify `git show --stat`, the new evidence snapshot, and a clean tree.

## Safety and non-goals

- No push, merge, reset, deploy, amend, or destructive Git operations.
- No changes to kernel, Rust core, CROW, GRUB, or the ISO without explicit approval.
- No overwrite of existing evidence; new snapshots are additive.
- No secrets in logs, evidence, patches, or commits.
- No autonomous kernel/Rust/CROW source rewrites; changes are scoped, allow-listed, and reviewed.
- Validation is not authorization; the integrator gate remains separate.

## Acceptance criteria

- All existing and new tests pass; dependency order/cycle/blocking/retry/QA-attempt/evidence-snapshot tests are green.
- Full QA boot passes (including the new attempt path), and a fresh CROW boot passes all markers.
- Final commit-enabled demo completes with QA pass, integrator pass, a real commit, and a new non-destructive evidence snapshot; old evidence is preserved.
- Final report includes changed files, commits, test results, limitations, and next steps; working tree is clean; no protected files changed.