# SAMCROS Agent System — P2 Kernel Interfaces / ABI / Runtime Report

**Branch:** `p1-stability`
**Base:** `31a6c29` (final phase-2 evidence) through P1 `d033dda`
**Report date:** 2027-01-02
**Status:** Host-side P2 interface/ABI/monC interoperability is **PASS**; the P2 runtime-boundary harness **found a real native monC wiring limitation** and is **not closed**. The native monC commands echo in the CROW serial shell but do not execute; fixing the wiring requires a kernel/ISO rebuild, which was not performed without explicit approval.

## P2 scope

- Establish the C/Rust/Python/monC interfaces, ABI, syscall/runtime boundaries, and monC interoperability contract.
- Optimise monC interoperability across the Python reference, Rust core, C ABI, and native runtime.
- Preserve existing functionality and the strict no-kernel/Rust/CROW/GRUB/ISO-modification rule unless explicitly approved.

## Host-side results

- `make p2-interfaces` — **PASS** (4/4 tests):
  - Python reference: `<0` rejected, `=5` held, `>1` validated; full programs `granted_mem`/`granted_heap`/`denied_cap` validated (the reference does not execute or authorize), `held` held, `rejected` rejected, `unsupported` fails closed.
  - C ABI v1 harness: anchors `<0`/`=5`/`>1` match statuses, `authorized` is 0, NULL/invalid/unsupported inputs rejected.
  - The interop script reports the boundary: validation is not authorization; native execution requires granted capabilities; no kernel/Rust/CROW/GRUB/ISO modified.
- Existing `make test` remains **65/65**; `make monc-rust-test` **10/10**; `make monc-abi-test` **5/5**; `make monc-test`/native-monC source tests pass.
- Docs: `docs/p2/INTERFACE_CONTRACT.md`, `docs/p2/RUNTIME_BOUNDARY.md`, `docs/AGENT_SYSTEM_P2_PLAN.md`.

## Runtime-boundary finding

`make p2-runtime` boots the prebuilt ISO into CROW and exercises timers/faults/PMM/heap/heaptest **and** native monC commands:

- Boot/profile/kernel entry/shell/no FATAL: PASS.
- Ticks advance 100 Hz; `#BP` handled and kernel returns: PASS.
- PMM 65536 total/2048 free; heap full reclaim 258777088/258777088: PASS.
- Heap self-test 8/8/realloc 128: PASS.
- **Native monC: FAIL** — `monc run probe/selftest/deny/full`, `monc ingest`, and `monc check` are echoed by the shell but produce no output. The serial log shows `monc run probe\r` followed immediately by `crow>`; no `monC: DONE`, `DENIED`, or check result.
- The runtime harness is correct; the native monC runtime (`kernel/src/moncrt.c`) is not reachable/dispatched from the CROW serial shell. The existing `moncrt.c` and its parser/broker are present, but the shell wiring is missing/not effective in this build.

## Acceptance status

- [x] Host-side C/Rust/Python/monC interface and ABI boundary contract; Python/C ABI anchor/full-plan interop; no authorization.
- [x] Docs/tests/Makefile/CI targets for P2 interop and runtime boundary.
- [ ] Native runtime boundary: native monC commands must execute/deny/grants; currently FAIL due the shell wiring.
- [ ] P2 full closure requires the native wiring fix + rebuild/test, and then P3/OS changes (process/memory/scheduling/IPC/syscalls) with explicit approval.

## Limitations / next steps

1. **Native monC shell wiring:** wire `moncrt_dispatch`/native monC commands into the CROW serial shell, rebuild the ISO, rerun `make p2-runtime`; requires explicit kernel/ISO approval. This is the remaining P2 blocker.
2. **P2 report/plan/evidence:** record the host-side pass/runtime finding; publish a P2 evidence commit; the final response asks for the specific approval for the native wiring/kernel+ISO rebuild.
3. **P3/OS changes:** process management, memory isolation, scheduling, IPC, syscalls, and the runtime boundary implementation need explicit approval; P2 host-side interop is not authorization to modify the kernel/ISO.
4. Longer stress/CI: the 100-run boot stress is running; CI is updated to build the ISO and run P2 interop/runtime; actual CI run/push pending.
5. Remaining P1 warnings (kernel-resident CROW VM, GRUB default desktop, desktop/framebuffer unheadless) are deferred to later phases/roadmap; the P2 native monC wiring is a separate blocker.

## Evidence

- Host-side interop report: `scripts/monc_interop.py` output; `tests/test_p2_interfaces.py` 4/4.
- Runtime boundary report/log: `agents/state/p2-runtime/20270102T183636Z/report.json` and `p2-runtime-serial.log` (FAIL at native monC; boot/PMM/heap/heaptest PASS).
- No kernel/Rust/CROW/GRUB/ISO modified in this P2 host-side slice.