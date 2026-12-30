# monC — native SAMCROS language

monC is included in SAMCROS and exposed in the booted CROW environment.

Commands:
    monc help
    monc list
    monc roots
    monc info A
    monc info Z
    monc demo
    monc check Point>Anchor>1

All 26 roots are catalogued in `docs/MONC_LANGUAGE_REFERENCE.md`.

Implementation boundary: CROW provides root discovery, descriptions and a minimal
ternary checker. It does not yet execute each root as an OS operation. Device, storage,
scheduler, network, process, GPU and privilege backends must exist before those effects
can be honestly implemented. No fake success is returned.
