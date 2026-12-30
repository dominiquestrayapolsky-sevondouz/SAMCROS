# monC Integration Contract for SAMCROS

**Status:** Proposed integration contract  
**Compatibility rule:** Preserve monC v1.0 meanings; version SAMCROS bindings and monC v2.0 integration separately.

## 1. Responsibility

monC is the semantic, capability, compatibility, policy-input, and evidence layer. It describes what an operation means, what target it concerns, what capabilities are declared, what constraints apply, and what evidence supports a result. It does not replace native OS authorization, package managers, drivers, or the kernel.

## 2. Compatibility

- monC v1.0 roots, symbols, numbers, and established semantics remain authoritative.
- v2.0 additions are versioned and must not silently redefine v1.0.
- Unresolved v1.0 workbook semantics remain explicitly provisional; implementations must not invent meanings to fill gaps.
- Every serialized plan declares its schema and language version.
- Golden fixtures must test accepted, rejected, held, and ambiguous inputs.

## 3. Core records

### Identity

Stable identifiers for source distributions, package records, services, devices, kernels, build targets, operations, and artifacts. Identities must include enough namespace/version context to avoid collisions.

### Capability descriptor

A descriptor states the subject, supported operation, target, version, constraints, provider, provenance, and evidence level. A declaration is not proof that a capability works on the current machine.

### Operation envelope

An operation envelope contains:

- Unique operation ID and schema version.
- Requested operation type and target identity.
- Typed parameters (not an opaque shell command as the semantic payload).
- Required capabilities and constraints.
- Source and provenance references.
- Requested approval level and dry-run mode.
- Expected postconditions and verification method.

### Evidence record

Evidence records source, tool and adapter versions, input digest, environment, test type, output, timestamp, and limitations. Distinguish declared, inferred, statically validated, emulator-tested, and hardware-tested evidence.

## 4. Operation lifecycle

Recommended states:

`CREATED → VALIDATED → AUTHORIZED → DISPATCHED → VERIFIED`

Terminal or exceptional outcomes include:

- `DENIED`: policy or approval denied the request.
- `UNSUPPORTED`: no compatible adapter/backend exists.
- `PARTIAL`: some postconditions passed, others did not.
- `TIMEOUT`: execution exceeded its deadline.
- `CONFLICT`: dependencies or constraints cannot be reconciled.
- `FAILURE`: execution or verification failed.
- `UNKNOWN`: evidence is insufficient to determine the outcome.

`VALIDATED` is not `AUTHORIZED`. `DISPATCHED` is not `VERIFIED`. No success state may be emitted merely because a process was started.

## 5. Policy and trust boundary

- AI may propose or explain a plan; it cannot authorize it.
- The deterministic policy broker evaluates declared capabilities and constraints.
- User approval is required for destructive, privileged, or externally consequential actions.
- Native OS permissions remain authoritative at execution time.
- Build execution uses isolated workspaces and least privilege.
- Unknown or ambiguous requests fail closed.
- A monC `Anchor` decision is not a substitute for OS permission checks.

## 6. Adapter contract

Each platform adapter declares:

1. Supported distribution families and versions.
2. Supported CPU architectures.
3. Supported source input types.
4. Package and service inventory capabilities.
5. Dependency and conflict resolution capabilities.
6. Build operations and their required privileges.
7. Known limitations and unsupported package hooks.
8. Evidence and test coverage.

Debian/Ubuntu and Arch are separate adapters. Shared interfaces do not imply shared package semantics.

## 7. Dry-run and execution

Every plan must support dry-run inspection. The dry-run output includes intended file/package/service changes, required privileges, source digests, unresolved dependencies, and expected postconditions. Execution consumes an approved typed plan, not a regenerated free-form AI instruction.

## 8. Conformance requirements

- Schema validation and version negotiation.
- Deterministic parsing and canonical serialization.
- Golden tests for v1.0 compatibility.
- Lifecycle transition tests, including invalid transitions.
- Policy-denied and unsupported-operation tests.
- Adapter fixture tests for dependencies and conflicts.
- Evidence validation and postcondition tests.
- No privileged side effects in parser or validator code.

## 9. Initial integration scope

Phase 0 defines this contract only. Phase 2 should implement the smallest Rust semantic core needed for identities, capability descriptors, operation envelopes, lifecycle outcomes, and evidence. A bridge to the Builder should be added only after the core types and conformance fixtures are stable.
