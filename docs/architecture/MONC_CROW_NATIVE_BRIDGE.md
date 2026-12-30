# monC Rust Core and CROW Integration Boundary

Status: implementation foundation; native bridge not yet implemented.

## Current implementation

- `crates/monc-core`: Rust semantic foundation.
- `tools/monc.py`: existing Python reference interpreter.
- `kernel/src/kernel.c`: freestanding CROW shell and limited monC checker.
- `services/moncd`: planned service interface, not a running service.

The Rust crate currently provides the A-Z root catalogue, root lookup,
prefix completion, the three established Anchor decisions, and typed
evaluation outcomes.

## Compatibility

The established monC v1.0 root meanings and Anchor decisions remain
unchanged.

The shared fixture at `tests/fixtures/monc_anchor_v1.tsv` is consumed by
both the Rust and Python test suites.

Unresolved grammar semantics remain provisional. This implementation
does not infer meanings for undocumented syntax.

## Trust boundary

The Rust semantic core does not authorize or dispatch system operations.

- Rejected means the candidate is stopped.
- Held means more evidence is required.
- Validated means only that the supported structure was recognized.
- Native authorization remains a separate OS responsibility.

AI-generated interpretations are proposals, not permissions.

## CROW integration direction

CROW remains the user-facing native terminal.

The intended future boundary is:

CROW input -> versioned monC interface -> semantic core ->
typed operation plan -> native policy authorization -> supported backend.

A first host-side C ABI v1 implementation exists and is covered
by a C smoke test. It is not yet declared a stable public ABI and is
not linked into the freestanding i686 kernel.

The current Rust crate uses the host Rust standard library and is not
ready to link into the freestanding kernel. A future native integration
must explicitly address the target architecture, runtime, allocation,
panic behaviour, ABI representation, and kernel linking constraints.

No direct kernel linking is claimed by this document.

## Verification

Run the Python regression suite:

    python3 -m unittest discover -s tests -v

Run the host-side C ABI smoke test:

    make monc-abi-test

Run the Rust semantic tests:

    make monc-rust-test

Both suites must pass before the integration foundation is considered
verified.
