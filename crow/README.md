# CROW

CROW v0.2 includes:
- A kernel-resident serial shell bootstrap in the CROW boot profile.
- Commands: `help`, `about`, `profile`, `cpu`, `mem`, `clear`, `halt`.
- A documented stack-machine bytecode ISA in `docs/CROW_ISA.md`.
- A Python bootstrap assembler at `tools/crowasm.py`.

The assembler is a host tool. A verified in-kernel VM, graphical terminal, keyboard driver, and native assembler are not yet implemented.
