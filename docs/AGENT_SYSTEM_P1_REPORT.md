# SAMCROS Agent System — P1 Stability Report

**Branch:** `p1-stability`
**Base:** `31a6c29` (final phase-2 evidence, includes feature `8c0019e`)
**Report date:** 2027-01-02
**Status:** P1 implementation and local verification complete. Final commit-enabled demo: `8dd5aad76a1ca3d18b0a5751adaad0b5d65c0d8e` on `p1-stability`; QA 16/16 with first attempt 1/1; integrator pass; snapshot `agents/evidence/runs/demo-20270102T182125Z/` (index manifest SHA-256 `54e95d68a40980a34d968855bb728aa9127ffc702efb927ea9c085a79e2eed97`); `make verify-evidence` checked 88 files with 0 errors. Final evidence commit: this commit (hash recorded in the final response).

## P1 scope

- Fix first-boot reliability.
- Integrate `demo-e2e`, CI, and evidence hashes.

## Root cause

The QA GRUB selection relied on contiguous substrings in the raw serial log. GRUB cursor positioning can split those strings:

- `Graphical Desktop` became `Graphic` + `al Desktop`.
- `Use the` became `Use th` + `e`.
- `highlighted` became `highlight` + `ed.`

When the marker was split, QA waited out the 8-second GRUB auto-boot and the menu selected the default `Graphical Desktop`; the boot then failed the CROW checks. The combined `\033[B\r` arrow+Enter could also race the menu. Baseline stress was **18/20** first-attempt passes; the intermediate stable-phrase marker gave **27/30**, then **19/20** because the phrase itself was split in run 18.

## Fix

- Wait for the GRUB menu instructions using a stable trailing phrase and **ANSI-normalized log matching** (`_strip_ansi` reconstructs `highlight` + `ed.` and similar fragments).
- Send Down separately, wait for the `*SAMCROS ? CROW Environment` highlight, fall back to Up/Down once, then send Enter. The default CROW path waits for the shell prompt before commands.
- Added `scripts/boot_stress.py` and `make boot-stress` (one first attempt per run; logs/report preserved).
- Added `scripts/verify_evidence.py`, `make verify-evidence`, and a verifier/tampering test.
- Added the CI `stability` job (tests, P2 interop/runtime, 5-run boot stress, commit-enabled demo-e2e with a smoke file, evidence verification, artifact upload). The CI builds the ISO with i686/grub/xorriso; the local prebuilt known-good ISO remains for local QA. The actual GitHub run was not performed (no push/CI run); the local equivalents pass.
- Makefile `DEMO_PATHS` includes `.github/workflows` and `scripts`; `demo-e2e` runs the evidence verifier after the demo.

## Stress results (first attempt only)

| Run | First-attempt passes | Notes |
|---|---|---|
| Baseline | 18/20 | runs 8/15 failed; logs preserved |
| Stable phrase (first marker fix) | 27/30 | runs 4/15/29 failed; logs preserved |
| ANSI-normalized stable phrase | 19/20 | run 18 failed (phrase split); log preserved |
| Final | **30/30** | run `20270102T181256Z`; report/logs preserved |

The final P1 evidence commit includes the baseline/intermediate/final reports/logs and `boot-stress-manifest.json` (204 files); old evidence is never overwritten.

## Demo-e2e / CI / evidence hashes

- Final commit-enabled demo after the P1 changes: `8dd5aad76a1ca3d18b0a5751adaad0b5d65c0d8e` on `p1-stability`; completed; QA 16/16 with first attempt 1/1; integrator pass; 7/20 tasks; depth 2/3; snapshot `agents/evidence/runs/demo-20270102T182125Z/` (index manifest SHA-256 `54e95d68a40980a34d968855bb728aa9127ffc702efb927ea9c085a79e2eed97`); `make verify-evidence` checked 88 files with 0 errors. Final evidence commit: this commit (hash recorded in the final response).
- `make verify-evidence` passes on the final evidence root; the new tampering test fails when a snapshot file changes. Old root evidence hashes remain unchanged; the final P1 snapshot/index and boot-stress manifest are added without overwriting prior evidence.
- CI `stability` job is added to `.github/workflows/ci.yml`: Python tests, P2 interop/runtime, boot stress 5, commit-enabled demo-e2e on `ci/p1-stability` with a smoke file, evidence verification, and artifact upload. The CI builds the ISO with i686/grub/xorriso; the local prebuilt ISO remains for local QA. The actual GitHub run was not performed (no push/CI run); the local equivalents pass.
- Final `make test`: **65/65** (14 host + 51 agent-system) after the verifier/tampering test. The final demo QA/integrator pass; protected files/ISO untouched; no push, merge, reset, deploy, amend, or destructive Git; clean tree; no secrets.

## Acceptance criteria

- [x] First-boot reliability: **30/30** first-attempt CROW boots; final demo QA first attempt 1/1.
- [x] `demo-e2e`: commit-enabled demo passes and publishes a new snapshot; final evidence commit includes it.
- [x] CI: stability job added; local equivalents pass; actual CI pending push/ISO artifact.
- [x] Evidence hashes: verifier passes; tampering test fails; final snapshot/index/boot-stress manifest; old evidence preserved.
- [x] Preserve existing functionality: 65/51; final demo QA/integrator pass; protected/ISO untouched; clean tree; no secrets; no destructive Git.

## Limitations

- The actual GitHub Actions run was not performed; it requires pushing the branch and running the CI `stability` job (which now builds the ISO and runs P2 interop/runtime).
- The CI job builds the ISO with i686/grub/xorriso and runs P2 interop/runtime; the repository ISO is ignored (`build/`, `*.iso`). The local prebuilt ISO remains for local QA.
- 30/30 is a finite stress result, not a mathematical guarantee; first-attempt reliability is strongly improved but not absolute.
- Final evidence commit: this commit (hash recorded in the final response); it contains the final demo snapshot/index, the boot-stress evidence/manifest, and this updated report/plan.
- P2 host-side interface/ABI/monC interop is implemented (`make p2-interfaces` 4/4) and documented; the runtime-boundary harness found a native monC shell-wiring limitation (`monc run/ingest/check` echo without output). P2 is not runtime-closed; the native wiring/kernel+ISO rebuild and P3/OS changes require explicit approval. See `docs/AGENT_SYSTEM_P2_REPORT.md`/`PLAN.md`.

## Next steps

1. The actual GitHub Actions run was not performed; it requires pushing the branch and running the CI `stability` job (which now builds the ISO and runs P2 interop/runtime).
2. Run a longer stress (100) and add the boot-stress manifest to the final evidence; the 100-run background stress is in progress.
3. P2 host-side interface/ABI/monC interop is implemented (`make p2-interfaces` 4/4); the runtime-boundary harness found the native monC shell-wiring limitation (`monc run/ingest/check` echo without output). The native wiring/kernel+ISO rebuild and P3/OS changes require explicit approval; see `docs/AGENT_SYSTEM_P2_REPORT.md`/`PLAN.md`.