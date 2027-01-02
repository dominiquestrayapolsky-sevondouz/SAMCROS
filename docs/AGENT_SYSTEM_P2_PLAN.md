# SAMCROS Agent System — P2 Implementation Plan

**Base:** `31a6c29` / P1 `d033dda` on `p1-stability`
**Phase:** P2 kernel interfaces/ABI/syscalls/runtime boundaries and monC interoperability.
**Status:** Host-side interface/ABI/monC interop is implemented and passing; the runtime-boundary harness found a native monC shell-wiring limitation. P2 is not closed; the native wiring/kernel+ISO rebuild and P3/OS changes require explicit approval.

## Baseline

- `p1-stability` at `d033dda`; P1 final demo `8dd5aad`, P1 evidence `54a7b18`, manifest-path fix `d033dda`.
- `make test`: 65/65 (14 host + 51 agent-system); `monc-rust-test` 10/10; `monc-abi-test` 5/5; prebuilt ISO known-good SHA `b36c001c…`.
- Protected: `kernel/src/kernel.c`, `crates/monc-core/src/lib.rs`, `boot/grub/grub.cfg`, the ISO. No rebuild/replace without approval.
- P2 host-side slice does not modify kernel/Rust/CROW/GRUB/ISO.

## Implementation results

1. **Interface/ABI contract — closed (host-side).** Added `docs/p2/INTERFACE_CONTRACT.md` and `docs/p2/RUNTIME_BOUNDARY.md`; documented C ABI v1, Rust core, Python monC, native runtime, status/error semantics, limits, no-authorization, fail-closed, capability broker, and the native `monc check` structural/anchor-only limitation.
2. **Python/C ABI monC interop — closed (host-side).** Added P2 fixtures (`anchor_status.tsv`, full programs), C ABI harness (`tests/p2/monc_p2_interop.c`), interop script (`scripts/monc_interop.py`), and `tests/test_p2_interfaces.py` (4/4). `make p2-interfaces` passes; no authorization; unsupported fails closed.
3. **Runtime boundary harness — implemented; native monC wiring FAILS.** Added `scripts/p2_runtime_boundary.py`/`make p2-runtime`; the boot proves CROW/PMM/heap/ticks/int3/heaptest; native `monc run/ingest/check` echo without output. The harness is correct; the native shell wiring is the blocker.
4. **Makefile/CI/demo wiring — added.** `make p2-interfaces`, `make p2-runtime`, `make p2-e2e`; CI builds the ISO with i686/grub/xorriso and runs P2 interop/runtime; `DEMO_PATHS` includes P2 files/docs.
5. **P2 report/plan/evidence — in progress.** This report/plan, the runtime report/log, and the final P2 evidence commit; the final response asks for the specific native wiring/kernel+ISO approval.

## Acceptance criteria

- [x] Host-side C/Rust/Python/monC interface/ABI contract and interop tests pass; no authorization/unsupported fail-closed.
- [ ] Native runtime boundary: `monc run/ingest/check` execute/deny/grants on the CROW profile; currently FAIL due the shell wiring.
- [ ] P2 full closure: native wiring fix + rebuild/test; then P3/OS changes with explicit approval.
- [ ] `make test` remains 65/65; no protected file/ISO changes without approval; clean tree; no secrets; no destructive Git.

## Safety / non-goals

- No push, merge, reset, deploy, amend, or destructive Git without approval.
- No kernel/Rust/CROW/GRUB/ISO modifications without explicit approval; the P2 host-side slice preserves them.
- No overwrite of existing evidence; new snapshots are additive.
- No secrets in logs/evidence/patches/commits; redact.
- Validation is not authorization; the native wiring fix/P3 still needs explicit approval.

## Next steps

1. Report the runtime-boundary finding and request approval for the native monC shell wiring + kernel/ISO rebuild.
2. After approval, wire the native monC dispatch/commands, rebuild/test, rerun `make p2-runtime`, and close P2.
3. P3 process/memory/scheduling/IPC/syscalls/runtime implementation with explicit approval.
4. Longer stress/CI/evidence; P2 report/plan/evidence commit; final response.