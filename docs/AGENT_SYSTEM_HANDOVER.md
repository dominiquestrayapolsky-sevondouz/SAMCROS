# SAMCROS Agent System — Handover

**Status:** Working MVP, branch `feat/agent-system`, 2027-01-02.
**Scope:** Host-side Python tooling, external to SAMCROS. The kernel has no agent runtime; this system does not run inside the OS.
**Final commit:** The commit-enabled demo records the final commit hash and changed-file list in `agents/evidence/report.json` and `agents/evidence/manifest.json`; this handover is part of that commit. Do not rely on a hash in this file.

## Delivered

- `agents/` package with architect, kernel, monC, CROW, builder, QA, and integrator agents plus a coordinator/orchestrator.
- Repository-aware intake, hard budgets (depth 3, 5 children, 20 tasks, 2 retries), plan validation (self-replication, duplicate-goal loops, unknown agents, over-budget branches), retries with preserved commit side effects, findings, and status distinction (`completed`, `ready_for_integration`, `needs_changes`, `failed`).
- Append-only, redacted evidence (`evidence.jsonl`), reports, artifacts, and a published snapshot (`agents/evidence/`) with SHA-256/byte manifests.
- Git guard: feature branch only, protected branches refused, explicit allow-listed paths only, no unrelated staged/index changes, no push/merge/rebase/reset/clean/rm/mv/checkout-discard/amend/-a/--all/--force/--no-verify, secret scans of worktree/staged diff/message/logs, and no commit when any changed file is outside the allow-list.
- 50 agent-system tests; full `make test` is 64 tests (14 pre-existing host tests + 50 agent-system tests).
- `docs/AGENT_SYSTEM.md`, `docs/AGENT_SYSTEM_STARTUP.md`, updated `docs/BUILD_STATUS.md`, and this handover.

## Verification evidence (pre-demo)

- `make test`: **64 tests, OK** (14 pre-existing + 50 agent-system).
- `make version-check`: `version ok: 0.5.0`.
- `make monc-rust-test`: **10 passed, 0 failed**.
- `make monc-abi-test`: build and smoke exit 0.
- `make pmm-test`: all checks passed.
- `make heap-test`: all checks passed.
- `python3 -m agents demo --no-commit`: exit 0, `status: completed`, `qa: pass`, `integrator: pass`, 7/20 tasks, depth 2/3; QA review 16/16. A first boot attempt could fail and be retried within budget; the final verdicts pass and the failure history remains visible.
- CROW QEMU boot from the current prebuilt ISO: `Boot profile: CROW ENVIRONMENT`, `Kernel entry: PASS`, `CROW serial shell ready`, `crow>`, ticks 1364→1566, `EXCEPTION #BP ... handled`, PMM 65536 total/2048 free, heap 258,777,088 free, `heaptest` 8/8/realloc 128 ok/full reclaim, **0 FATAL**. Exit 124 is the expected blocked-shell timeout.
- Fresh changed-file secret scan: no secret-shaped hits. Test fixtures are constructed from parts so the committed sources do not contain literal credential-shaped strings.
- `agents/state` is untracked/ignored; the final commit should contain the system, tests, docs, and published evidence, not run artifacts.

## Final commit-enabled demo

Run from the repository root after the docs/state cleanup:

```bash
python3 -m agents demo \
  --branch feat/agent-system \
  --paths Makefile .gitignore agents tests README.md CHANGELOG.md \
           docs/AGENT_SYSTEM.md docs/AGENT_SYSTEM_STARTUP.md docs/AGENT_SYSTEM_HANDOVER.md \
           docs/AGENT_SYSTEM_NEXT_PLAN.md docs/AGENT_SYSTEM_PHASE_REPORT.md docs/BUILD_STATUS.md
```

The demo runs the verification plan and asks the integrator to commit only the allow-listed paths after QA passes. Expected: `status: completed`, `qa: pass`, `integrator: pass`, a non-null commit object, and a clean worktree (modulo ignored run artifacts).

Verify the commit with:

```bash
git show --stat --oneline HEAD
git show --name-only --pretty=format: HEAD
git status --short
```

Then:

1. Confirm the commit subject is `feat(agents): add SAMCROS multi-agent development system` and the paths are the intended handover files (not `agents/state/` run artifacts).
2. Re-run a fresh secret scan over the committed/changed files.
3. Re-run `make test` (expect 64/64 OK) and the individual Rust/ABI/PMM/heap targets.
4. Boot the current prebuilt ISO in QEMU with the CROW entry selected; assert the CROW banner/profile/kernel entry, `crow>`, two tick readings, `int3` recovery, PMM free frames, full heap reclaim, `heaptest` 8/8/realloc, and no `FATAL`.
5. Check `agents/evidence/manifest.json` hashes and the final report/evidence status.

## Changed-file map

New/modified handover files (the final commit's `git show --stat` is authoritative):

- Core: `agents/__init__.py`, `__main__.py`, `budget.py`, `cli.py`, `errors.py`, `evidence.py`, `gitguard.py`, `intake.py`, `models.py`, `orchestrator.py`, `plan.py`, `repo.py`, `util.py`.
- Agents: `agents/agents/{__init__,base,architect,kernel,monc,crow,builder,qa,integrator}.py`.
- Tests: `tests/agents_support.py`, `test_agents_budget.py`, `test_agents_cli.py`, `test_agents_evidence.py`, `test_agents_gitguard.py`, `test_agents_intake.py`, `test_agents_orchestrator.py`.
- Docs: `docs/AGENT_SYSTEM.md`, `docs/AGENT_SYSTEM_STARTUP.md`, `docs/AGENT_SYSTEM_HANDOVER.md`, updated `docs/BUILD_STATUS.md`, `README.md`, `CHANGELOG.md`.
- Published evidence: `agents/evidence/` (latest report, JSONL, manifest, artifacts). `agents/state/` is untracked/ignored.
- `.gitignore` keeps `agents/state/` out of commits.

## Known limitations

- **QA boot retry:** the first CROW boot attempt can fail and be retried within the 2-retry budget; the final QA pass is authoritative, but single-attempt reliability is not guaranteed.
- **GRUB default mismatch:** the repo defaults to the desktop entry (`default=0`); CROW is entry 1. The QA selects CROW explicitly. The desktop/framebuffer profile is not headless-verified.
- **No kernel runtime / no autonomous patches:** the agent system is host-side and verifies/reports; it does not rewrite kernel/Rust/CROW source or run inside the OS.
- **No push/merge/deploy:** the system never pushes, merges, or deploys; a human must review and integrate.
- **Evidence snapshot:** `agents/state/` run artifacts are ignored; `agents/evidence/` is a published snapshot. Redaction is pattern-based; review novel logs before sharing.
- **Repo-specific QA assumptions:** the boot checker expects the CROW entry to be selectable and parses the GRUB default; changes to menu entries/order may require updating the QA logic.
- **History:** the feature branch may contain earlier sync/chore commits from development; the final feature commit and its diff are the reviewable handover. History is not rewritten.

## Reproduce

```bash
cd /root/projects/SAMCROS
git status --short
make test
make monc-rust-test && make monc-abi-test && make pmm-test && make heap-test
python3 -m agents demo --no-commit --no-boot
# then the commit-enabled command above
```

See [AGENT_SYSTEM_STARTUP.md](AGENT_SYSTEM_STARTUP.md) for the full operating guide and troubleshooting.