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
- Python regression suite (14) plus 51 agent-system tests (65 total), and kernel ELF/Multiboot2 validation script.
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
| Host tests | Python regression suite + agent-system tests | Verified: 65/65 pass (14 pre-existing + 51 agent-system; 2027-01-02) |
| Kernel compile | Freestanding ELF32 kernel compiles | Verified: builds with i686 cross-toolchain (2026-12-30, re-verified 2027-01-02) |
| ELF/Multiboot2 validation | Kernel image passes repository validator | Verified: validator passes (2026-12-30) |
| ISO assembly | GRUB rescue tooling creates ISO | Verified: prebuilt v0.5.0 ISO is 10,416,128 bytes, sha256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`; the CROW GRUB entry boots headless when selected (current `grub.cfg` defaults to entry 0, Graphical Desktop). |
| QEMU boot | Actual boot observed in emulator with captured output | Verified: CROW entry selected from the GRUB menu; banner/profile/kernel entry, `crow>`, GDT/IDT/PIT, no FATAL (2027-01-02). The current `grub.cfg` default=0 is the desktop entry; the CROW entry is index 1. |
| Physical hardware | Boot and feature tests on declared hardware | Not established |

## Verification run — 2027-01-02

| Check | Command | Observed result |
|---|---|---|
| Version gate | `make version-check` | `version ok: 0.5.0` |
| Python suite | `make test` | 65 tests, OK (14 host + 51 agent-system) |
| Rust suite | `make monc-rust-test` | 10 passed, 0 failed |
| ABI smoke | `make monc-abi-test` | build and smoke exit 0 |
| Kernel and ISO | `make iso CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld` | Current prebuilt `build/samcros-genesis-v0.5.iso`: 10,416,128 bytes, sha256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`. A rebuild can change the hash (tooling/timestamps); this handover preserves the prebuilt image. |
| QEMU boot (CROW) | headless QEMU with serial capture; CROW entry selected from the GRUB menu | banner, CROW profile, PMM 65536 total / 2048 free (8 MiB), `GDT ok`, `IDT ok`, `interrupts enabled`, `crow>` prompt, ticks 1364→1566, `EXCEPTION #BP` handled, full heap reclaim, `heaptest` 8/8/realloc 128 ok, no FATAL |
| Timer | interactive `ticks` twice | 1364 then 1566 across a ~2 s gap (~100 Hz) |
| Fault recovery | interactive `int3` | `EXCEPTION #BP (breakpoint): handled, returning.` then `int3 returned; kernel still running.` |
| PMM + heap | interactive `pmm`, `heap`, `heaptest` | PMM 65536 total / 2048 free; HEAP 258,777,088 free / total; heaptest 8/8, full reclaim, realloc 128 ok |
| FATAL scan | serial log grep | 0 matches |
| Agent-system demo (no commit) | `python3 -m agents demo --no-commit` | `status: completed`, `qa: pass`, `integrator: pass`, 7/20 tasks, depth 2/3, QA 16/16; final commit-enabled demo verified separately |

Boot was verified with QEMU on the CROW profile under TCG with 256 MiB of guest RAM. Physical hardware remains unverified.

A successful compile or valid Multiboot2 header is not proof of successful boot. A boot profile named `desktop` is not a completed graphical desktop. The `headless` profile is not a completed agent runtime.

## Host-side agent system (MVP)

The `agents/` package is a host-side Python MVP, external to SAMCROS. It implements the architect/kernel/monC/CROW/builder/QA/integrator roles, repository-aware intake, depth-3/5-child/20-task/2-retry budgets, plan validation (including self-replication and loop guards), redacted append-only evidence with SHA-256 manifests, an independent QA review, and a git guard that commits only explicit allow-listed paths on a non-protected feature branch.

- 51 agent-system tests; full `make test` is 65/65 (14 host + 51 agent-system).
- `make boot-stress` passes 30/30 first-attempt CROW boots (baseline 18/20; intermediate 27/30 and 19/20 preserved); `make verify-evidence` passes and the tampering test fails; CI `stability` job is added. `python3 -m agents demo --no-commit` completed with `qa: pass` and `integrator: pass`; the commit-enabled demo is the final handover step.
- The QA boot waits for a stable GRUB phrase with ANSI-normalized matching, selects CROW via separate Down/wait-for-highlight/Enter, and waits for the shell prompt on a default CROW boot. First-attempt reliability is 30/30 in the final stress; single-attempt reliability is improved but not a mathematical guarantee.
- The current `boot/grub/grub.cfg` uses `set default=0` (Graphical Desktop); CROW is entry 1. The QA selects CROW explicitly. Changing the default would alter boot behavior and was not done.
- The OS has no kernel-resident agent runtime; this system is host-side only. It does not push, merge, deploy, or commit to protected branches, and it does not auto-apply code patches.

See [AGENT_SYSTEM.md](AGENT_SYSTEM.md) and [AGENT_SYSTEM_STARTUP.md](AGENT_SYSTEM_STARTUP.md) for architecture, usage, and the commit gate.

## Next verification improvements

- Add ISO creation and a QEMU serial-output smoke test to CI, with recorded artifact digests.
- Add a release record per tag: tool versions, source commit, artifact digests, and test output.
- Verify boot on the declared Raspberry Pi / physical hardware target.
- Keep Python, Rust, and kernel jobs separate so failures point at one layer.
- Make the QA CROW boot pass on the first attempt (currently a first-attempt failure can be retried within budget).
- Add the commit-enabled demo/evidence manifest and the 50 agent-system tests to CI with recorded artifact digests.