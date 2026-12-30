# Genesis v0.2 build status

## Implemented in source
- Multiboot2 entry and 16 KiB bootstrap stack.
- COM1 serial initialization and logging.
- VGA text console.
- Boot profile parsing with defensive Multiboot2 tag bounds checks.
- Basic CPUID vendor/signature report.
- Multiboot2 memory-map scan and usable-memory summary.
- CROW serial shell bootstrap with help/about/profile/cpu/mem/clear/halt.
- Distinct startup behavior for desktop, CROW, and headless profiles.
- CROW bytecode ISA specification and Python bootstrap assembler.

## Not implemented
- Paging, heap allocator, GDT/IDT, exception/IRQ handlers, PIT scheduler.
- PS/2/USB keyboard and mouse, storage/filesystems, PCI enumeration.
- Framebuffer mode setting, GPU acceleration, compositor/window manager.
- Kernel-resident CROW VM, native CROW assembler, process model, sandboxing.
- Rust kernel components, monC runtime, ONE networking, AI inference.
- UEFI boot.

## Validation required on the Android build host
The source bundle must be compiled and tested on the user's Debian/Termux environment. A successful link is not the same as a successful boot. Record exact build and QEMU output in the release log.
