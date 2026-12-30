# ADR-0002: Kernel Memory Foundation as the Next Milestone

- **Status:** Accepted
- **Date:** 2026-12-30
- **Decision owners:** SAMCROS project maintainers

## Context

SAMCROS Genesis v0.5.0 has a 32-bit x86 Multiboot2 bootstrap, serial/VGA output,
CROW shell tooling, and a tested Rust monC core. The kernel already parses the
Multiboot2 memory map and reports total usable memory (`kernel/src/kernel.c`),
but it has no physical page allocator, no kernel heap, no GDT/IDT, no interrupt
or timer support, and no scheduler or process model.

Without an allocator, every later subsystem (drivers, filesystem, process model)
must hand-roll its own storage, and there is no way to reason about exhaustion.
Without GDT/IDT and a timer, the kernel cannot recover from faults or make
progress, so memory work would be hard to exercise safely.

## Decision

Make kernel memory the next milestone, in this order:

1. Physical page allocator (PMM) driven by the Multiboot2 memory map, with
   available frames allocated and reserved frames excluded.
2. A simple kernel heap (free-list or bump-with-reclaim) built on the PMM.
3. GDT/IDT registration and a minimal timer/PIC or APIC path so faults and
   ticks are observable before any scheduler exists.

Scope deliberately excludes paging with user-address spaces, the scheduler,
drivers, and filesystems. Those depend on this foundation but should not be
designed ahead of it.

## Consequences

- Later components get a single, testable allocation path instead of private
  ad-hoc storage.
- Allocator logic can be unit-tested on the host with a fake frame array before
  any QEMU run, which keeps iteration fast.
- A QEMU boot smoke test that prints allocated/free frame counts becomes the
  acceptance signal for the milestone.
- The Linux Builder track is unaffected and continues in parallel.

## Alternatives considered

- **monC/CROW VM first:** the Rust core is tested, but a kernel-resident VM
  still needs an allocator and interrupts to be meaningful.
- **Drivers first:** storage/input work without memory management compounds
  ad-hoc allocation and is harder to test.
- **Scheduler first:** a scheduler without a heap or IDT is not simulatable.

## First tasks

1. Add a host-testable frame allocator (bitmap or free list) with a fake frame
   array; unit test allocation, freeing, and double-free rejection.
2. Wire it to the Multiboot2 memory map; mark usable RAM and exclude reserved
   regions; print a summary over serial.
3. Add the kernel heap on top; expose it behind one interface used by later
   code.
4. Add GDT/IDT and a timer tick; then a QEMU smoke test asserting the printed
   allocator summary and a fault-recovery check.