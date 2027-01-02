# Changelog

## Unreleased

- Added GDT/IDT/PIC/PIT interrupt setup, 100 Hz timer ticks, and `ticks`/`int3` shell checks; verified in QEMU.
- Kept 8 MiB of PMM frames outside the heap and fixed the serial readline timeout/retry loop.
- Updated build status and verification records.
- Added the host-side multi-agent development system (`agents/`): architect/kernel/monC/CROW/builder/QA/integrator agents, bounded planning, redacted evidence, QA gating, and allow-listed feature-branch commits.
- Added 50 agent-system tests (64 total), startup/operating docs, and a commit-enabled end-to-end demo.
- P1: fixed the GRUB marker/ANSI-split first-boot flakiness (30/30 first-attempt stress), added boot stress, evidence hash verification/tampering test, CI stability job, and demo-e2e/evidence verification. Test totals are 65/65 (14 host + 51 agent-system).
- Hardened CROW boot entry selection (menu settling/default-aware) and removed literal secret-shaped strings from test fixtures by constructing them at runtime.

## v0.5.0

- Added the native monC command catalogue and structural validation path.
- Expanded CROW and monC prototype tooling and examples.
- Added kernel build validation and regression coverage.
- Updated project documentation for the v0.5.0 development baseline.

See [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md) for release-specific notes.
