# SAMCROS Genesis v0.5.0 — Build Status

**Release maturity:** Experimental developer source / release candidate. This document distinguishes source implementation from build, emulator, and hardware verification.

## Implemented in source

- 32-bit x86 Multiboot2 entry and bootstrap stack.
- GRUB BIOS boot configuration and ISO build target.
- COM1 serial initialization/logging and VGA text output.
- Defensive Multiboot2 boot-profile parsing.
- Basic CPUID vendor/signature reporting.
- Multiboot2 memory-map scan and usable-memory summary.
- Physical frame allocator (PMM) wired to the Multiboot2 memory map: 256 MiB window, with the first MiB, kernel image, and non-available regions reserved; 8 MiB of headroom is kept outside the heap. C unit tests pass.
- Kernel heap (boundary tags, split and coalesce) on top of the PMM, with C tests covering splitting, coalescing, exhaustion, and double-free rejection.
- In-kernel `heaptest` shell command exercising allocation, full coalescing on free, and reallocation.
- GDT with kernel code/data descriptors (ring 0), IDT with 48 exception/IRQ gates, PIC remapping, PIT channel 0 at 100 Hz, a tick counter, and `#BP`/`#OF` recovery with fatal-fault reporting.
- CROW shell `ticks` and `int3` commands that expose the timer and exercise fault recovery through the IDT.
- CROW serial shell bootstrap and Python host assembler prototype.
- monC A–Z root catalogue, reference tooling, examples, and limited native structural checker.
- Python regression suite (14) plus 39 agent-system tests (53 total), and kernel ELF/Multiboot2 validation script.
- Rust monC core unit tests (10) and a C ABI smoke test (5 assertions).
- Version consistency check across `profiles.json`, `CHANGELOG.md`, and the README badge.
- GitHub Actions workflow: Python tests, version check, i686 kernel build/validation, and Rust tests/ABI smoke.

## Not implemented

- Paging, scheduler, and general keyboard/mouse input, USB stack, PCI enumeration, storage drivers, and filesystems.
- Framebuffer mode setting, GPU acceleration, compositor, window manager, and graphical terminal.
- Kernel-resident verified CROW VM, native assembler, process model, and sandboxing.
- Full monC v2 runtime, capability broker, platform adapters, and privileged operation backends.
- Production/kernel-resident agent runtime, ONE networking, and AI inference. A host-side MVP agent system (`agents/`) is implemented and tested, but it is external to the OS and does not run in the kernel.
- UEFI boot and broad physical-hardware support.
- Interactive Linux distribution Builder and Debian/Ubuntu or Arch adapters.

## Verification levels

| Level | Meaning | Current status |
|---|---|---|
| Source present | Code or documentation exists in repository | Yes, for items listed above |
| Host tests | Python regression suite + agent-system tests | Verified: 53/53 pass (14 pre-existing + 39 agent-system; 2027-01-02) |
| Kernel compile | Freestanding ELF32 kernel compiles | Verified: builds with i686 cross-toolchain (2026-12-30, re-verified 2027-01-02) |
| ELF/Multiboot2 validation | Kernel image passes repository validator | Verified: validator passes (2026-12-30) |
| ISO assembly | GRUB rescue tooling creates ISO | Verified: prebuilt v0.5.0 ISO is 10,416,128 bytes, sha256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`; the CROW GRUB entry boots headless when selected (current `grub.cfg` defaults to entry 0, Graphical Desktop). |
| QEMU boot | Actual boot observed in emulator with captured output | Verified: CROW entry selected from the GRUB menu; banner/profile/kernel entry, `crow>`, GDT/IDT/PIT, no FATAL (2027-01-02). The current `grub.cfg` default=0 is the desktop entry; the CROW entry is index 1. |
| Physical hardware | Boot and feature tests on declared hardware | Not established |

## Verification run — 2027-01-02

| Check | Command | Observed result |
|---|---|---|
| Version gate | `make version-check` | `version ok: 0.5.0` |
| Python suite | `make test` | 14 tests, OK |
| Rust suite | `make monc-rust-test` | 10 passed, 0 failed |
| ABI smoke | `make monc-abi-test` | build and smoke exit 0 |
| Kernel and ISO | `make iso CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld` | `build/samcros-genesis-v0.5.iso`, sha256 `1d8b2637b56934d5decd8f96fdd686320d0dc72d0166a6df095967c608d46cc2` |
| QEMU boot (CROW) | headless QEMU with serial capture | banner, CROW profile, PMM 65536 total / 2048 free (8 MiB), `GDT ok`, `IDT ok`, `interrupts enabled`, `crow>` prompt, no FATAL |
| Timer | interactive `ticks` twice | 766 then 1067 across a ~3 s gap (~100 Hz) |
| Fault recovery | interactive `int3` | `EXCEPTION #BP (breakpoint): handled, returning.` then `int3 returned; kernel still running.` |
| PMM + heap | interactive `pmm`, `heap`, `heaptest` | PMM 65536 total / 2048 free; HEAP 258,777,088 free / total; heaptest 8/8, full reclaim, realloc 128 ok |
| FATAL scan | serial log grep | 0 matches |

Boot was verified with QEMU on the CROW profile under TCG with 256 MiB of guest RAM. Physical hardware remains unverified.

A successful compile or valid Multiboot2 header is not proof of successful boot. A boot profile named `desktop` is not a completed graphical desktop. The `headless` profile is not a completed agent runtime.

## Next verification improvements

- Add ISO creation and a QEMU serial-output smoke test to CI, with recorded artifact digests.
- Add a release record per tag: tool versions, source commit, artifact digests, and test output.
- Verify boot on the declared Raspberry Pi / physical hardware target.
- Keep Python, Rust, and kernel jobs separate so failures point at one layer.