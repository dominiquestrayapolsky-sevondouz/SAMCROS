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
- Python regression tests and kernel ELF/Multiboot2 validation script.
- GitHub Actions workflow for Python regression tests.

## Not implemented

- Paging, physical page allocator, heap allocator, GDT/IDT, exception/IRQ handlers, timer and scheduler.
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
| Host tests | Python regression suite | Previously observed passing in the audit environment |
| Kernel compile | Freestanding ELF32 kernel compiles | Previously observed passing in the audit environment |
| ELF/Multiboot2 validation | Kernel image passes repository validator | Previously observed passing in the audit environment |
| ISO assembly | GRUB rescue tooling creates ISO | Not rerun in the audit environment |
| QEMU boot | Actual boot observed in emulator with captured output | Not independently verified in the audit environment |
| Physical hardware | Boot and feature tests on declared hardware | Not established |

A successful compile or valid Multiboot2 header is not proof of successful boot. A boot profile named `desktop` is not a completed graphical desktop. The `headless` profile is not a completed agent runtime.

## Next verification improvements

- Add a CI kernel compile and ELF/Multiboot2 validation job using the i686 cross-toolchain.
- Keep Python regression tests as a separate job.
- Add ISO creation and QEMU smoke boot only when CI dependencies and reliable serial-output assertions are established.
- Record tool versions, source commit, artifact digests, and test output for each release candidate.
