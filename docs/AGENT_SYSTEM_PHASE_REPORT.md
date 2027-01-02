# SAMCROS Agent System — Phase 2 Report

**Branch:** `feat/agent-system`
**Base:** `d3c034912eff` (feature commit)
**Prior HEAD:** `ad7a905` (final evidence snapshot)
**Report date:** 2027-01-02
**Status:** Phase 2 implementation complete; final commit-enabled demo and final evidence commit are the last verification. This section is updated with the final commit/snapshot after they run.

## Scope

The five requested priorities were advanced without rewriting the existing agent system or modifying the kernel, Rust core, CROW, GRUB, or ISO:

1. Improve recursive agent orchestration and task delegation.
2. Add dependency-aware planning and execution.
3. Improve retry/recovery and multi-attempt QA reliability.
4. Strengthen integration, evidence collection, and regression testing.
5. Prepare a reproducible end-to-end demo.

## Baseline

- Branch `feat/agent-system`; clean working tree at `ad7a905`.
- `make test`: 54 tests OK (14 pre-existing host + 40 agent-system).
- Feature commit `d3c0349` and evidence commit `ad7a905` were on the branch; the working tree was clean before phase 2 changes.
- Prebuilt ISO: 10,416,128 bytes, SHA-256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`; not rebuilt or replaced.
- `kernel/src/kernel.c`, `crates/monc-core/src/lib.rs`, and `boot/grub/grub.cfg` were not modified.
- Existing evidence at `agents/evidence/` was preserved; the final run publishes a new snapshot under `agents/evidence/runs/` and updates only the additive `index.json`.

## Implementation

### Dependency-aware planning and execution

- `agents/plan.py`: added `execution_order(plan)` using Kahn’s algorithm over tree edges and `depends_on`, with a deterministic ready set and cycle detection; `validate_plan` now validates the combined DAG (cycles, missing dependencies, self-replication, duplicate-agent goals, budget/limits); `plan_stats` reports dependencies and the execution order.
- `agents/orchestrator.py`: replaced tree-order execution with the DAG order, keyed tasks by plan node ID (fixes the old tree-keyed `KeyError`), gates each node on dependency success, marks unmet dependents `blocked` with zero attempts, blocks their tree descendants, and records `blocked` findings. The root status distinguishes `blocked` from `failed`/`completed`.
- `agents/models.py`: added `Task.attempt_history` and included it in task serialization.
- `agents/orchestrator.py`: attempt history records status, summary, commit, commit input, changed files, and review verdict; the executor no longer clears the integrator’s `_commit_info` on retry.
- `agents/agents/architect.py`: added `_link_dependencies` so verification/implementation plans explicitly set QA dependencies on kernel/monc/crow/builder and the integrator dependency on QA; the generic plan links integrator -> QA.

### Retry, recovery, and attempt history

- `agents/orchestrator.py`: `_record_attempt` writes each attempt’s number/status/summary/commit/commit_input/changed_files/review verdict; a commit before a retry remains visible in `commit_input` and the final attempt result.
- `agents/agents/qa.py`: QA boot now loops up to 2 attempts by default (`boot_attempts`, configurable via `--boot-attempts`). Each attempt writes `qemu-crow-serial-attempt-N.log`; a later pass records a medium “Boot recovered on retry” finding, the attempt count, and the final QA summary. All failures retain every attempt’s findings. A single successful attempt records no recovery.
- `agents/intake.py` and `agents/cli.py`: `boot_attempts` default 2, `--boot-attempts` for `intake`/`run`/`demo`, and options plumbing through architect/intake/QA.

### Evidence snapshots and integration

- `agents/evidence.py`: added `publish_snapshot(destination_root, run_id, report, snapshot_path=...)`, which writes a new `runs/<run_id>/` snapshot plus a root `index.json`; existing snapshot files/manifests are never modified. The index is an additive pointer file, not evidence.
- `agents/orchestrator.py`: publishes a new snapshot after a run, records `published_snapshot`, includes it in the report/evidence files, and writes the report again with that path. The old root `agents/evidence/` snapshot remains intact.
- `tests/test_agents_dependencies.py` (5 tests): dependency DAG/cycle/missing-dependency rejection, Kahn execution order, blocked descendants with zero attempts, independent branches, retry-then-succeed/commit preservation, and verification-plan edges (verifiers -> QA -> integrator).
- `tests/test_agents_qa_retries.py` (3 tests): recovery on the second attempt, all-attempt failure recording, and no false recovery on a single attempt.
- `tests/test_agents_evidence.py` (7 tests): added the two-snapshot non-destructive preservation/index test.
- `tests/test_agents_gitguard.py` (9 tests): the earlier dotfile allow-listed path commit test remains; the new test allows trailing whitespace in generated QEMU serial logs while still refusing whitespace in source, and the count reflects 9.

### Reproducible demo and docs

- `Makefile`: added `make demo-e2e`, which runs the commit-enabled demo with the allow-list for code/tests/docs/phase report/Makefile and the default branch `feat/agent-system`.
- `docs/AGENT_SYSTEM.md`: test counts (63 total / 49 agent-system) and the new dependency/QA-retry/evidence-snapshot test rows.
- `README.md`, `CHANGELOG.md`, `docs/BUILD_STATUS.md`, `docs/AGENT_SYSTEM_HANDOVER.md`, and `docs/AGENT_SYSTEM_NEXT_PLAN.md`: updated counts and phase results.
- `docs/AGENT_SYSTEM_NEXT_PLAN.md`: status changed to implemented with results; the final commit-enabled demo/evidence commit remains the last verification.
- `docs/AGENT_SYSTEM_PHASE_REPORT.md`: this report.

## Verification (no-commit demo)

No-commit demo run: `demo-20270102T165409Z`

- Exit 0, `status: completed`.
- `qa: pass`, QA review 16/16; `integrator: pass`; no commit applied (`commit: None`).
- 7/20 tasks, depth 2/3.
- QA boot attempt 1 passed; no recovery needed; the report records `attempts=1`, `passed_attempt=1`.
- Published snapshot: `agents/evidence/runs/demo-20270102T165409Z/` with `report.json`, `report.md`, `evidence.jsonl`, `manifest.json`, and artifacts.
- Root index: `agents/evidence/index.json` lists the new snapshot; old root files (`manifest.json`, `report.json`, `report.md`, `evidence.jsonl`) were byte-identical before/after (recorded SHA-256 values: manifest `1434eb866b5c17cd94249fe6346a7727e832b00a0c35389d622e95b5033482d2`, report `50deaad48db26ab6a9b9ae42b4c59e891ad1afab011609a71cd6195d42d0f5f4`, report.md `c96bc14e7d01a9c0e046d250ed551c6fe822859973b72ffab4d953ddb7b597da`, evidence.jsonl `80a842cc03492c436772faaab54acf5000396fa1caf74b7eca982cdf9efe96b0`).
- `make test`: 64/64 OK (14 pre-existing + 50 agent-system), including the new dependency/QA/evidence/gitguard-log tests.
- Fresh secret scan over the new/changed files: no secret-shaped hits (the final commit-enabled run also scans the staged diff/message and evidence).

## Final commit-enabled verification

The final commit-enabled demo completed successfully.

- Final feature commit: `8c0019e2eddfe4016a6d42ae7bb774424350167a` on `feat/agent-system` (21 files, 1033 insertions/71 deletions). It includes the dependency/retry/QA/evidence implementation, the generated-log gitguard fix and regression test, the 64/50 test counts, the Makefile `demo-e2e` target, the phase report/plan, and the updated docs. It contains no kernel/Rust/CROW/GRUB/ISO changes and does not include the final snapshot (published after the commit).
- Final demo run: `demo-20270102T171223Z`; `status: completed`, `qa: pass` (QA review 16/16), `integrator: pass`, 7/20 tasks, depth 2/3, commit `8c0019e2eddfe4016a6d42ae7bb774424350167a`.
- Final QA boot: the first attempt failed (high banner/prompt/ticks/fault/heap findings), and the second attempt passed; the report records `Boot recovered on retry` (2/2), `attempts=2`, `passed_attempt=2`, and the attempt summary. The final QA verdict is pass; the first-attempt failure is preserved as a known limitation (single-attempt boot reliability is not guaranteed).
- Final published snapshot: `agents/evidence/runs/demo-20270102T171223Z/` with `report.json`, `report.md`, `evidence.jsonl`, `manifest.json`, and artifacts. The root index lists it with `report_status: completed` and manifest SHA-256 `b534f9dde29dae263f8a5dd4c1f2fb12d94dfbaed463656dbd6b27f2dd8423c8`.
- Failed final-demo attempts `demo-20270102T170147Z` and `demo-20270102T170317Z` are preserved in evidence chore `25396c6` ("chore: publish failed final-demo attempts"); their QEMU logs had terminal trailing whitespace. The commit gate now allows trailing whitespace in generated QEMU serial logs under `agents/evidence/runs/**/artifacts/**/*.log` while still refusing source/docs whitespace (new gitguard test); the final commit-enabled demo passed.
- Intermediate no-commit evidence is in chore `02c8a73` ("chore: publish phase-2 no-commit evidence"). The final evidence commit adds the final snapshot/index and updates this report/plan; the old root `agents/evidence/` files remain byte-identical (SHA-256 values recorded above).
- Final verification: `make test` 64/64 (14 pre-existing + 50 agent-system); final QA 16/16 with the recorded boot retry; old root evidence hashes unchanged; ISO SHA-256 and protected files untouched; no push, merge, reset, deploy, amend, or destructive Git operation; no secrets. This final evidence commit is the final HEAD and contains the final snapshot/index and this updated report/plan.

## P1 stability — final results

- Root cause: brittle raw-log GRUB markers split by cursor positioning; baseline first-attempt stress 18/20; intermediate 27/30 and 19/20; final 30/30 with a stable phrase and ANSI-normalized matching.
- Fix: stable phrase + `_strip_ansi`, separate Down/wait-for-CROW-highlight/Enter, default CROW waits for the shell prompt.
- Final commit-enabled demo: `8dd5aad76a1ca3d18b0a5751adaad0b5d65c0d8e` on `p1-stability`; QA 16/16 with first attempt 1/1; integrator pass; 7/20 tasks; depth 2/3; snapshot `agents/evidence/runs/demo-20270102T182125Z/`; index manifest SHA-256 `54e95d68a40980a34d968855bb728aa9127ffc702efb927ea9c085a79e2eed97`; `make verify-evidence` 88 files/0 errors.
- Evidence hashes: boot-stress evidence/manifest `agents/evidence/boot-stress-manifest.json` (204 files) plus the final snapshot/index; old root evidence unchanged; tampering test fails; `make test` 65/65.
- CI: `stability` job added to `.github/workflows/ci.yml` (tests, P2 interop/runtime, 5-run boot stress, commit-enabled demo-e2e with smoke, verify evidence, upload artifacts; builds the ISO with i686/grub/xorriso; requires the prebuilt ISO for local QA). The actual GitHub run was not performed (no push/CI run); local equivalents pass.
- Final evidence commit: this commit (hash recorded in the final response); P1 acceptance criteria met locally; P2 host-side interop is 4/4, but the runtime-boundary harness found the native monC shell-wiring limitation; P2 is not runtime-closed; the native wiring/kernel+ISO rebuild and P3/OS changes require explicit approval.
- Limitations/next steps: actual CI needs push/ISO artifact; 30/30 is a finite stress result; warnings: kernel-resident CROW VM not implemented, GRUB default remains desktop entry 0, desktop/framebuffer not headless-verified. P2 after approval; optionally a 100/200-run stress and CI run.

- The agent system is a host-side MVP external to SAMCROS; it does not run inside the kernel. No in-kernel agent runtime is claimed.
- The QA boot defaults to 2 attempts; the final commit-enabled demo's first boot attempt failed and the second passed, so the final QA verdict is pass with a recorded recovery. Single-attempt boot reliability remains a known limitation.
- The headless desktop/framebuffer profile is not boot-verified under `-nographic`; CROW is the verified headless profile. The current GRUB default remains entry 0 (Graphical Desktop); this repo’s `grub.cfg` was not modified.
- Automated code generation/rewriting is out of scope for this MVP; the system reports findings/patches and commits only allow-listed paths after QA.
- The final feature commit contains the implementation/tests/docs; the final snapshot/index and this updated report/plan are in the final evidence commit. Failed final-demo attempts are preserved in chore `25396c6`; existing evidence is never overwritten.
- A release/CI integration for the new tests/evidence manifest is a next step, not yet wired.

## Next steps

1. Final commit-enabled demo completed: `make demo-e2e` produced commit `8c0019e2eddfe4016a6d42ae7bb774424350167a`, QA/integrator pass, and snapshot `agents/evidence/runs/demo-20270102T171223Z/` (QA boot recovered on attempt 2/2).
2. This report/plan and the final snapshot/index are committed in the final evidence commit (this commit); the old root evidence and failed attempts remain preserved.
3. Final verification: `make test` 64/64, final QA 16/16 with the recorded boot retry, `git show --stat`, clean tree, protected files untouched, ISO SHA unchanged, and a fresh secret scan.
4. Wire `demo-e2e`/evidence snapshots into CI with recorded digests; optionally add a kernel runtime/scheduler/desktop harness next.
5. Continue with the existing roadmap (scheduler/paging, desktop framebuffer harness) only with explicit approval for OS/build changes.