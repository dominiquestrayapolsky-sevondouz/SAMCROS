# SAMCROS Builder Architecture

**Status:** Proposed architecture / Phase 0 scaffold  
**Scope:** Linux-based interactive system builder, integrated with monC and developed alongside the native SAMCROS kernel.

## 1. Purpose

SAMCROS Builder is an interactive platform for importing supported Linux distribution inputs, inspecting their composition, planning changes, and producing reproducible bootable system images. It is not a universal decompiler. A distribution is a composition of kernel, packages, repositories, package metadata, init system, libraries, drivers, firmware, configuration, bootloader, and integration tooling. The Builder imports and adapts those inputs using distribution-specific tools.

The first practical targets are Debian/Ubuntu and Arch Linux. They must use separate adapters because their package formats, repository metadata, package managers, hooks, and conventions differ.

## 2. Two-track strategy

### Track A — Linux-based Builder

This is the fastest path to a useful, testable SAMCROS system. It can run on a supported Linux host or build environment and produce Linux-based SAMCROS images without depending on unfinished native-kernel subsystems.

### Track B — Native SAMCROS Genesis

Continue the custom kernel, CROW runtime, device model, graphics, process isolation, services, and agent runtime as an independent track. The Builder may target native SAMCROS images once the required kernel interfaces exist.

The tracks share profiles, manifests, capability descriptions, evidence formats, and user-facing concepts, but neither track is blocked on the other.

## 3. High-level pipeline

```text
User → Interactive Builder → Source Importer → System Inventory
                                    ↓
                         Dependency / Capability Graph
                                    ↓
                         monC Plan + Policy Broker
                                    ↓
                         Human-reviewed Build Plan
                                    ↓
                     Distribution-specific Adapter
                                    ↓
                      Isolated Build Workspace
                                    ↓
                      Image Assembly Pipeline
                                    ↓
                      Static Checks + QEMU Tests
                                    ↓
                     Artifact + Provenance Manifest
```

## 4. Components

### 4.1 Interactive Builder UI

Guides the user through source selection, system inspection, component selection, compatibility review, build configuration, execution, and test results. Every proposed modification must be previewable as a diff. The UI must show unsupported components and unresolved dependencies rather than silently dropping them.

### 4.2 Source importer

Accepts supported root filesystem archives, package manifests, repository metadata, configuration bundles, and distribution images. Initial imports are read-only. The importer records source identity, architecture, digest, origin, and detected distribution family.

### 4.3 Distribution adapters

Each adapter owns native package-manager and distribution integration. Initial adapters:

- Debian/Ubuntu: dpkg/APT metadata and native tooling.
- Arch Linux: pacman repository metadata and native tooling.

Adapters expose a common semantic interface but do not pretend their package models are identical. Additional distributions require their own adapter and conformance fixtures.

### 4.4 System graph

Models packages, versions, dependencies, conflicts, libraries, services, kernel and modules, firmware, devices, boot requirements, desktop components, and provenance. Distinguish package-level compatibility from kernel-driver, firmware, and physical-device compatibility.

### 4.5 monC semantic and policy layer

monC provides versioned identities, typed operation descriptions, capability declarations, compatibility claims, policy decisions, lifecycle states, and evidence. monC is not itself a package manager, kernel driver, or privileged execution engine.

### 4.6 Build planner and executor

The planner produces a typed, deterministic plan and human-readable diff. The executor consumes only approved plans, runs native adapter tools in isolated workspaces, records logs and input digests, and checks postconditions. Avoid raw shell strings as the semantic representation of operations.

### 4.7 Image assembly

Assembles the selected kernel, bootloader, initramfs/root filesystem, configuration, and optional desktop. The first deliverable should use an established Linux kernel and boot pipeline rather than attempting to boot the existing SAMCROS microkernel as a Linux rootfs host.

### 4.8 Verification and provenance

Record build tool versions, source digests, package selections, adapter version, build plan, test results, and known limitations. A command starting is not a successful operation; success requires verified postconditions.

## 5. monC operation boundary

The AI layer may recommend component choices and explain conflicts. It cannot grant permissions or bypass deterministic policy. Privileged and destructive actions require explicit user approval and native operating-system authorization. Build execution must be isolated and least-privileged wherever possible.

## 6. First user journey

1. Select a supported source (initially Debian/Ubuntu rootfs or package manifest).
2. Import and inspect it without modifying the source.
3. Review detected architecture, kernel, init system, packages, dependencies, services, and device requirements.
4. Select components and target profile.
5. Generate a typed plan, dependency report, compatibility report, and proposed diff.
6. Run dry-run validation.
7. Approve execution.
8. Build in an isolated workspace.
9. Run static checks and QEMU boot smoke test.
10. Export the image and a manifest explaining exactly what was built and verified.

## 7. Repository layout proposal

```text
builder/                 interactive CLI/UI and workflow
adapters/common/         shared adapter contracts
adapters/debian/         Debian/Ubuntu integration
adapters/arch/           Arch integration
monc/core/               semantic and lifecycle integration
monc/schema/             versioned schemas
monc/policy/             deterministic policy broker
build-engine/planner/    typed build-plan generation
build-engine/resolver/   dependency and conflict resolution
build-engine/executor/   isolated execution
build-engine/provenance/ manifests, digests and evidence
image/                   boot/rootfs/profile assembly
tests/fixtures/          source and package fixtures
tests/integration/       adapter and builder integration
tests/qemu/              emulator smoke tests
tests/conformance/       monC and adapter contracts
kernel/                  existing native kernel track
crow/                    existing CROW track
services/                native and host services
docs/architecture/       architecture specifications
docs/decisions/          architecture decision records
```

## 8. Non-goals for Phase 0

- No package manager or distribution adapter implementation.
- No changes to kernel execution behavior.
- No claim of universal Ubuntu/Arch/hardware compatibility.
- No automatic destructive changes to source images.
- No AI-authorized privileged operations.
- No release or boot-tested claim without corresponding evidence.

## 9. Milestones

- Phase 0: baseline, documentation, and CI compile/validation gates.
- Phase 1: import, inspect, plan, and dry-run one Debian/Ubuntu source.
- Phase 2: monC v2 semantic integration and deterministic policy boundary.
- Phase 3: Debian/Ubuntu image build and QEMU smoke test.
- Phase 4: separate Arch adapter.
- Phase 5: interactive desktop workflow, saved profiles, agent assistance.
- Phase 6: continue native SAMCROS kernel and CROW maturity.
- Phase 7: unified builder targeting supported Linux and native SAMCROS outputs.

## 10. Definition of done

A supported source can be imported without mutation, inspected, configured, and converted into a reproducible build plan. Approved plans execute in isolation, produce an image, pass documented static and QEMU checks, and export a provenance manifest. Support claims are limited to tested distributions, versions, architectures, and hardware.
