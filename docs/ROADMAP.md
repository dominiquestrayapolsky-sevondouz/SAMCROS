# SAMCROS Genesis roadmap

## v0.2 — Foundation (this release)
Serial diagnostics, VGA text console, CPU identification, Multiboot2 memory-map reporting, distinct profile entry paths, CROW shell bootstrap, CROW ISA specification and host assembler.

## v0.3 — Protected execution foundation
GDT, IDT, exception reporting, PIC/PIT, physical page-frame allocator, kernel heap, keyboard input and test harnesses.

## v0.4 — Graphics and device discovery
Multiboot framebuffer handoff where available, framebuffer console, PCI enumeration, display abstraction, input abstraction, first device model.

## v0.5 — CROW runtime
Kernel-resident CROW VM, bytecode verifier, syscall boundary, native CROW command environment, filesystem-backed scripts.

## v0.6 — Isolation and scheduling
Task model, context switching, scheduler, user/kernel separation, capability-based access control and agent sandbox design.

## Later
Rust subsystem migration after stable C ABI boundaries; monC compatibility services; ONE networking; distributed multi-provider AI; graphical desktop and GPU drivers.

Each milestone must have a reproducible build, validation, emulator test and documented limitations before it is called complete.
