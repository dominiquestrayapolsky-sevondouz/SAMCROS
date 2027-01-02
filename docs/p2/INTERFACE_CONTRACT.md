# P2 Interface / ABI / monC Contract

**Scope:** host-side interface/ABI/runtime boundaries and monC interoperability. This slice does not modify the kernel, Rust core, CROW, GRUB, or ISO.

## Interfaces

### C ABI v1 (`crates/monc-core/include/monc_abi.h`)

- `uint32_t monc_abi_version(void)` — ABI version `1`.
- `int32_t monc_evaluate_anchor_v1(const uint8_t *input, size_t input_len, MoncAbiResult *output)` — evaluates one Anchor decision.
- Statuses: `REJECTED`, `HELD`, `VALIDATED`; errors: `INVALID_ARGUMENT`, `UNSUPPORTED_INPUT`.
- Input max 16 bytes; NULL/invalid arguments rejected; `authorized` is always 0.
- The ABI never authorizes or dispatches an operation.

### Rust monC core (`crates/monc-core`)

- 26-root catalogue, `AnchorDecision` (`<0`, `=5`, `>1`), `EvaluationStatus` (`Rejected`, `Held`, `Validated`), `evaluate`, root lookup/completion.
- No authorization/backend dispatch; `make monc-rust-test` 10/10.

### Python monC reference (`tools/monc.py`)

- Parses `Point`, `Anchor`, `Caps`; evaluates to `rejected`/`held`/`validated`; no backend dispatch/authorization.
- Unsupported/ambiguous syntax fails closed; `make monc-test`/fixtures pass.

### Native monC runtime (`kernel/src/moncrt.c`)

- Parser for `Point`/`Anchor`/`Caps` (16 caps, 160-char point, 8-char anchor); capability broker default deny with granted caps; 16-step budget; tools `mem.info`, `pmm.info`, `heap.info`, `heap.test`, `agent.status`, `screen.info`, `log.append`.
- `monc run <name>` executes named plans (`probe`, `selftest`, `deny`, `full`); `monc ingest` executes a full program from serial until `.`; `monc check` is structural/anchor-only; `monc demo` safe ternary outcomes.
- `VALIDATED` is not `AUTHORIZED`; native execution requires a granted capability; denied/unknown tools fail closed.

## Interop boundaries

- Python and Rust agree on Anchor decisions; the C ABI is the C/Rust bridge and anchors only; the full-plan native runtime is exercised via `monc run`/`monc ingest`.
- `monc check` does not validate Caps/Point fully; it is a structural/anchor smoke. Full-plan checks use `monc ingest`/`monc run`.
- The P2 harness (`make p2-interfaces`) verifies Python/C ABI statuses, no authorization, and unsupported fail-closed. The runtime boundary harness (`make p2-runtime`) verifies the native runtime; currently the native monC shell wiring is the remaining blocker.

## Not in P2

- Syscall/process/memory-isolation/scheduling/IPC implementation (P3).
- Any kernel/Rust/CROW/GRUB/ISO modification without explicit approval.
- Authorization/dispatch by the reference layers; native execution remains capability-gated.