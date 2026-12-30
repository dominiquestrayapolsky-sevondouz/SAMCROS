# ADR-0001: Linux Builder and Native Kernel as Parallel Tracks

- **Status:** Proposed
- **Date:** 2026-12-30
- **Decision owners:** SAMCROS project maintainers

## Context

SAMCROS Genesis v0.5.0 has a 32-bit x86 Multiboot2 kernel bootstrap, serial/VGA output, diagnostics, CROW tooling, and early monC tooling. It does not yet have the memory management, interrupt handling, device drivers, storage/filesystems, process isolation, scheduler, graphical compositor, or agent runtime required for a daily-driver OS.

Waiting for all native-kernel subsystems before delivering a useful system would delay practical progress. Existing Linux distributions already provide mature kernels, drivers, package managers, filesystems, and desktop environments that can support an early SAMCROS user experience.

## Decision

Develop two parallel tracks:

1. A Linux-based interactive SAMCROS Builder that imports supported distribution inputs, inspects them, plans changes, and builds reproducible images using distribution-specific adapters.
2. The native SAMCROS Genesis kernel and CROW runtime, developed independently toward a self-hosted operating system.

The tracks share profiles, manifests, capability semantics, provenance, and user-facing workflows where appropriate.

## Consequences

- A useful Linux-based SAMCROS system can arrive before the native kernel is complete.
- Debian/Ubuntu and Arch require separate adapters.
- Distribution support must be explicit and evidence-based.
- Native kernel work remains a first-class project objective, not abandoned or replaced.
- The Builder must not claim that importing a distribution is universal binary decompilation.

## Alternatives considered

- **Native-kernel-only:** preserves a single implementation path but delays practical usability until substantial driver and runtime work is complete.
- **Fork one distribution:** may produce an early image but weakens the cross-distribution Builder goal and ties the architecture to one package ecosystem.
- **Universal decompiler:** rejected as technically misleading; Linux distributions are compositions of packages, metadata, configuration, kernels, drivers, and integration tooling.
