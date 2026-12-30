# moncd — planned native monC system service

Status: interface specification only; not started by the v0.3 kernel.

Responsibilities:
1. Accept monC source from CROW and system clients.
2. Parse against the versioned monC grammar.
3. Produce a typed, inspectable operation plan (Caps).
4. Ask the deterministic policy engine to evaluate required capabilities.
5. Dispatch only approved operations through explicit SAMCROS service APIs.
6. Record evidence and return Evals to the originating Point.

Security contract:
- No direct kernel-memory access.
- No implicit root/sudo semantics.
- Every privileged operation declares capability, target, expected effect and postcondition.
- Default deny; unsupported operations reject.
- `=5` reflection loops must have retry, time, memory and energy budgets.
- Audit records are append-only.
- Backend failure is reported honestly; no success is inferred from dispatch alone.

Planned IPC: versioned request/response messages over a SAMCROS service channel.
Transport and ABI are intentionally not frozen in v0.3.
