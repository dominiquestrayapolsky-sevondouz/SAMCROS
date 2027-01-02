# P2 Runtime Boundary

**Scope:** host-side agent QA boot against the prebuilt known-good ISO; no OS rebuild/ISO modification in this slice.

## Kernel/runtime boundaries

- Multiboot2 bootstrap, CROW serial shell, GDT/IDT/PIC/PIT, PMM, heap, and the agent runtime.
- PMM/heap: PMM free frames > 0; heap full reclaim; `heaptest` 8/8/realloc 128; no FATAL.
- Interrupts: ticks advance at 100 Hz; `#BP` handled and the kernel returns.
- Agent/monC runtime: native plans, capability broker, budget, tools; denied capabilities; full-plan ingest; `monc check` structural/anchor-only.

## P2 harness

`make p2-runtime` boots CROW, waits for `crow>`, runs `ticks`, `int3`, `pmm`, `heap`, `heaptest`, `monc run probe/selftest/deny/full`, `monc ingest` (granted/denied), and `monc check` (`>1`, `<0`, `>9`). It writes a JSON report/log and exits nonzero on any boundary failure.

Expected results:

- Boot/profile/kernel entry/shell/no FATAL: PASS.
- Ticks/fault recovery/PMM/heap/heaptest: PASS.
- Native monC plans/ingest/check: must show `DONE`/`DENIED`/check statuses. The current build echoes the commands but produces no output, so the native monC check is FAIL; the harness is correct and the missing shell wiring is the blocker.

## Fix / approval

- Wire `moncrt_dispatch`/native monC commands into the CROW serial shell, rebuild the ISO, and rerun `make p2-runtime`.
- This is a kernel/ISO change; it requires explicit approval. Until then P2 is host-side complete but not runtime-closed.
- P3 adds syscall/process/memory-isolation/scheduling/IPC/runtime implementation with explicit approval.