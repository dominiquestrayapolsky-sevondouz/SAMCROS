# monC — native SAMCROS language interface

monC is a built-in system language in SAMCROS. It is shipped in the source/release tree,
has a stable command-line tool, and is intended for system services, applications,
automation, and agent requests.

## Pipeline
Point (context) → Alphabet/root resolution → Symbols/numbers → Anchor decision
→ Caps (typed operation plan) → capability-checked backend → Evals/result → Point.

## Compatibility
The monC v1.0 language and its meanings remain authoritative. SAMCROS bindings are
versioned separately and must not redefine v1.0 roots, symbols, numbers, or ternary
semantics. Any unresolved v1.0 workbook semantics remain explicitly provisional.

## Ternary decision
- `<0`: reject; do not execute.
- `=5`: reflect/hold; preserve candidate and request more evidence.
- `>1`: validate/continue only if the operation is supported and permitted.

An AI/matcher may propose an interpretation. It cannot authorize execution.
The deterministic policy layer makes the final decision.

## v0.3 scope
The reference interpreter supports a small explicit structural form for Point, Anchor,
and Caps. It is a bootstrap, not a claim that the entire monC alphabet has been
implemented. Unsupported roots and unrecognized syntax fail closed.
