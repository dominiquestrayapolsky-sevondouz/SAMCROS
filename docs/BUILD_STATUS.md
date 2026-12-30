# SAMCROS Genesis v0.5.0 — Build Status

**Release maturity:** Experimental developer source / release candidate. This document distinguishes source implementation from build, emulator, and hardware verification.

## Implemented in source

- 32-bit x86 Multiboot2 entry and bootstrap stack.
- GRUB BIOS boot configuration and ISO build target.
- COM1 serial initialization/logging and VGA text output.
- Defensive Multiboot2 boot-profile parsing.
- Basic CPUID vendor/signature reporting.
- Multiboot2 memory-map scan and usable-memory summary.
- CROW serial shell bootstrap and Python host assembler prototype.
- monC A–Z root catalogue, reference tooling, examples, and limited native structural checker.
- Python regression tests (14) and kernel ELF/Multiboot2 validation script.
- Rust monC core unit tests (10) and a C ABI smoke test (5 assertions).
- Version consistency check across `profiles.json`, `CHANGELOG.md`, and the README badge.
- Physical frame allocator (PMM) wired to the Multiboot2 memory map: 256 MiB window, with the first MiB, kernel image, and non-available regions reserved. C unit tests pass.
- Kernel heap (boundary tags, split and coalesce) on top of the PMM, with C tests covering splitting, coalescing, exhaustion, and double-free rejection.
- In-kernel `heaptest` shell command exercising allocation, full coalescing on free, and reallocation.
- GitHub Actions workflow: Python tests, version check, i686 kernel build/validation, and Rust tests/ABI smoke.

## Not implemented

- Paging, GDT/IDT, exception/IRQ handlers, timer and scheduler.
- General keyboard/mouse input, USB stack, PCI enumeration, storage drivers, and filesystems.
- Framebuffer mode setting, GPU acceleration, compositor, window manager, and graphical terminal.
- Kernel-resident verified CROW VM, native assembler, process model, and sandboxing.
- Full monC v2 runtime, capability broker, platform adapters, and privileged operation backends.
- Production agent runtime, ONE networking, and AI inference.
- UEFI boot and broad physical-hardware support.
- Interactive Linux distribution Builder and Debian/Ubuntu or Arch adapters.

## Verification levels

| Level | Meaning | Current status |
|---|---|---|
| Source present | Code or documentation exists in repository | Yes, for items listed above |
| Host tests | Python regression suite | Verified: 14/14 pass (2026-12-30) |
| Kernel compile | Freestanding ELF32 kernel compiles | Verified: builds with i686 cross-toolchain (2026-12-30) |
| ELF/Multiboot2 validation | Kernel image passes repository validator | Verified: validator passes (2026-12-30) |
| ISO assembly | GRUB rescue tooling creates ISO | Verified: ISO created, 10,379,264 bytes, boots in QEMU (2026-12-30) |
| QEMU boot | Actual boot observed in emulator with captured output | Verified: boots to CROW shell, serial capture shows banner, memory map, and prompt (2026-12-30) |
| Physical hardware | Boot and feature tests on declared hardware | Not established |

## Verification run — 2026-12-30

| Check | Command | Observed result |
|---|---|---|
| Version gate | `make version-check` | `version ok: 0.5.0` |
| Python suite | `make test` | 14 tests, OK |
| Rust suite | `make monc-rust-test` | 10 passed, 0 failed |
| ABI smoke | `make monc-abi-test` | 5/5 assertions, exit 0 |
| Kernel and ISO | `make iso` | `build/samcros-genesis-v0.5.iso`, sha256 starts `c0ea0f726fa4cdb35d6ec314` |
| QEMU boot (CROW) | `timeout 30 qemu-system-i386 -nographic ...` | Banner, CPU, 255 MiB usable, `crow>` prompt, no FATAL |
| PMM + heap wiring | boot plus interactive `pmm` / `heap` commands | PMM 65536 total, 0 free (heap owns the region); HEAP 267,202,560 free / total, no FATAL |
| Heap self-test | boot plus `heaptest` | 8/8 allocations, full reclaim to total, realloc 128 ok, no FATAL |

Boot was verified with QEMU 10.0.13 on the CROW profile. Physical hardware remains unverified.

A successful compile or valid Multiboot2 header is not proof of successful boot. A boot profile named `desktop` is not a completed graphical desktop. The `headless` profile is not a completed agent runtime.

## Next verification improvements

- Add ISO creation and a QEMU serial-output smoke test to CI, with recorded artifact digests.
- Add a release record per tag: tool versions, source commit, artifact digests, and test output.
- Verify boot on the declared Raspberry Pi / physical hardware target.
- Keep Python, Rust, and kernel jobs separate so failures point at one layer.
