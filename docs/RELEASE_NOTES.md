# SAMCROS Genesis v0.5.0

- Added all 26 established monC A–Z roots to the native CROW command catalogue.
- Added `monc list`, `monc roots`, `monc info A` through `monc info Z`.
- Expanded root documentation, numeric/symbol reference and ternary Anchor rules.
- Added catalogue regression tests.

The kernel provides a built-in root catalogue and minimal Point/Anchor checker. It does
not yet execute all 26 root side effects because required device, storage, scheduler,
network, process, GPU and privilege backends do not all exist.
