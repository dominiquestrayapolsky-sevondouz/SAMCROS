# Changelog

## Unreleased

- Added GDT/IDT/PIC/PIT interrupt setup, 100 Hz timer ticks, and `ticks`/`int3` shell checks; verified in QEMU.
- Kept 8 MiB of PMM frames outside the heap and fixed the serial readline timeout/retry loop.
- Updated build status and verification records.

## v0.5.0

- Added the native monC command catalogue and structural validation path.
- Expanded CROW and monC prototype tooling and examples.
- Added kernel build validation and regression coverage.
- Updated project documentation for the v0.5.0 development baseline.

See [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md) for release-specific notes.
