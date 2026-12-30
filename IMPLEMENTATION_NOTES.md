# SAMCROS Phase 0 implementation batch

This package contains the approved Phase 0 documentation and CI changes for the SAMCROS repository.

## Target base

`main` at `a014541c2cbe5caafc5037e313ef289a03cfb663` (verified during preparation).

## Contents

- `.github/workflows/ci.yml` — Python regression job plus i686 kernel build and ELF/Multiboot2 validation job.
- `docs/architecture/SAMCROS_BUILDER_ARCHITECTURE.md` — dual-track Builder and native-kernel architecture.
- `docs/architecture/MONC_INTEGRATION_CONTRACT.md` — monC v1/v2 boundary, typed operations, lifecycle, evidence, and policy.
- `docs/decisions/ADR-0001-linux-builder-and-native-kernel-tracks.md` — architecture decision.
- `docs/decisions/ADR-0002-monc-v2-integration-boundary.md` — architecture decision.
- `docs/BUILD_STATUS.md` — corrected v0.5.0 status and verification labels.
- `docs/ROADMAP.md` — Builder phases and parallel native-kernel roadmap.

## Apply

Extract the archive into the root of a clean checkout of the target repository. Review the diff before committing. Do not extract into a different branch than the verified base without reconciling changes.

## Validation performed

Against the supplied SAMCROS Genesis v0.5.0 release-candidate source archive:

- `python3 -m unittest discover -s tests -v` — 13 tests passed.
- `make clean` — passed.
- `make kernel CC=gcc AS=as LD=ld` — passed.
- `make validate CC=gcc AS=as LD=ld` — passed; ELF32 little-endian i386 and Multiboot2 header validated.

The new GitHub Actions workflow itself has not yet run because GitHub branch creation was denied by the connected integration. ISO assembly and QEMU boot are not claimed as verified by this batch.

## GitHub access limitation

The connected GitHub integration returned HTTP 403 `Resource not accessible by integration` when asked to create the approved feature branch. No repository files, branches, commits, or pull requests were changed. Do not apply these changes directly to `main`; enable write access for the GitHub connection or apply the archive locally on a feature branch.
