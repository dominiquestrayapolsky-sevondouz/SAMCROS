# ADR-0002: monC v2.0 Integration Boundary

- **Status:** Proposed
- **Date:** 2026-12-30
- **Decision owners:** SAMCROS project maintainers

## Context

SAMCROS currently exposes a monC root catalogue and limited Point/Anchor structural checker. These do not implement a full language runtime or authorize system operations. The supplied monC v2.0 proposal introduces useful foundations for identity, capabilities, typed operation envelopes, lifecycle states, and evidence, but platform backends and broad conformance are not yet complete.

## Decision

Integrate monC v2.0 first in user space as a versioned semantic and policy-input layer. Preserve monC v1.0 semantics. Keep the kernel out of the initial integration and use deterministic policy checks before platform adapters can execute approved operations.

## Required boundaries

- AI can suggest, never authorize.
- `VALIDATED` is not `AUTHORIZED`.
- Native OS permissions remain authoritative.
- Every operation has a typed target, declared capability requirements, expected postconditions, and evidence.
- Unsupported or ambiguous operations fail closed.
- Platform adapters own distribution-specific behavior.

## Consequences

This keeps the kernel small, makes the Builder testable on existing Linux hosts, and allows monC to be shared across adapters without pretending that package managers or device drivers are interchangeable. It also creates a conformance burden: versioned schemas, golden fixtures, lifecycle tests, and explicit evidence levels are required before execution claims are made.

## Alternatives considered

- **Embed the full monC runtime in the kernel immediately:** rejected because the kernel lacks the isolation, process, and service foundations required for a safe general execution environment.
- **Use monC as an AI command language with direct shell dispatch:** rejected because model output must not become privileged execution authority.
- **Keep monC as documentation only:** rejected because its typed capability and evidence concepts can materially improve Builder correctness when implemented behind a strict boundary.
