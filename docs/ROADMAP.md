# SAMCROS Roadmap

This roadmap separates the practical Linux-based Builder from the native SAMCROS kernel. A milestone is complete only when its acceptance tests and limitations are documented.

## Phase 0 — Baseline and repository hygiene

- Reconcile release/version documentation with Genesis v0.5.0.
- Publish Builder architecture and monC integration contract.
- Record architecture decisions for parallel tracks and monC boundaries.
- Expand CI to run Python tests, compile the 32-bit kernel, and validate ELF/Multiboot2 output.
- Establish evidence labels: source-present, compiled, statically validated, emulator-tested, and hardware-tested.

**Exit gate:** documentation matches the repository; CI compiles and validates the kernel as well as running regression tests.

## Phase 1 — Interactive Builder proof of concept

- Build a guided CLI workflow with an optional lightweight graphical UI.
- Import one Debian/Ubuntu rootfs or package manifest read-only.
- Inspect architecture, packages, dependencies, init system, kernel, and services.
- Generate a typed plan, human-readable diff, and machine-readable manifest.
- Support dry-run without modifying source input.

**Exit gate:** import → inspect → plan → dry-run works on fixtures and one supported real source.

## Phase 2 — monC v2 semantic integration

- Implement the smallest required Rust semantic core for identities, capabilities, operation envelopes, lifecycle states, and evidence.
- Preserve v1.0 compatibility with golden fixtures.
- Add deterministic policy broker and typed operation plans.
- Ensure parser and validator have no privileged side effects.

**Exit gate:** schema, conformance, lifecycle, policy-denial, and evidence tests pass.

## Phase 3 — Debian/Ubuntu image adapter

- Use native APT/dpkg metadata and tooling.
- Resolve pinned packages, dependencies, and conflicts.
- Build a root filesystem in an isolated workspace.
- Assemble a Linux-kernel-based bootable image.
- Add reproducible build manifests and QEMU smoke tests.

**Exit gate:** clean-workspace image build and QEMU boot test with captured logs.

## Phase 4 — Arch adapter

- Integrate pacman and Arch repository metadata separately.
- Handle package dependencies, hooks, services, and boot configuration.
- Reuse shared monC and build-plan contracts.

**Exit gate:** Arch image builds and passes the platform-neutral verification contract.

## Phase 5 — Interactive desktop and agent assistance

- Component selection and dependency visualization.
- Saved profiles, build history, logs, and rollback/rebuild path.
- Agent suggestions for selection and troubleshooting.
- Explicit approval and deterministic policy for privileged operations.

**Exit gate:** complete interactive build with inspectable changes and reproducible output.

## Native SAMCROS Genesis track — parallel

- GDT/IDT, exception handling, interrupt controllers, timers.
- Physical memory manager, paging, and heap.
- Keyboard/input abstraction, PCI discovery, storage, filesystem, and device model.
- CROW VM, bytecode verification, syscall boundary, and native command environment.
- Process model, scheduling, isolation, and capability enforcement.
- Framebuffer, graphics stack, and graphical terminal.
- Native service manager and least-privilege agent runtime.

Each subsystem needs tests and emulator/physical evidence before it is marked complete.

## Phase 7 — Unified SAMCROS experience

- Shared profiles, capability model, evidence format, and Builder experience.
- Builder targets supported Linux-based and native SAMCROS images.
- Published support matrix for source distributions, versions, architectures, and hardware.
- Signed artifacts and reproducible build records.

**End goal:** users select a supported source, configure a system interactively, build it, boot it, and verify what was actually produced.
