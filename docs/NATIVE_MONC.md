# Native monC shell bootstrap — v0.4

The booted CROW shell now exposes `monc` as a built-in command. It is implemented
inside the freestanding kernel shell and does not require Python or a separate install.

Commands:
- `monc help`
- `monc demo`
- `monc check Point>Anchor<0`
- `monc check Point>Anchor=5`
- `monc check Point>Anchor>1`

The kernel parser is intentionally a small integration bootstrap. It checks for Point
and Anchor and recognizes the three established ternary decisions. It does not parse
the complete monC alphabet, compile programs, call system APIs, access devices, or grant
privileges. A `VALIDATED` result is a syntax/policy precondition only, not authorization
or execution. Unsupported/ambiguous syntax is rejected.
