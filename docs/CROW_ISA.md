# CROW-ISA v0.1 — bootstrap bytecode specification

This is a portable stack-machine bytecode for the first CROW toolchain. It is not the x86 CPU instruction set and is not yet executed by the kernel. A future CROW VM will interpret this bytecode in a sandbox.

## Encoding
- Byte order: little-endian.
- Opcode: 1 byte.
- Immediate operands: 32-bit unsigned little-endian.
- Branch operands: 32-bit absolute byte offset from the beginning of the program.
- Stack cells: 32-bit values.
- Program entry: byte offset 0 unless a future container header specifies otherwise.

## Instructions

| Opcode | Mnemonic | Encoding | Semantics |
|---:|---|---|---|
| 0x00 | NOP | opcode | No operation |
| 0x01 | HALT | opcode | Stop VM |
| 0x10 | PUSHI | opcode + u32 | Push immediate |
| 0x11 | DROP | opcode | Pop one |
| 0x12 | DUP | opcode | Duplicate top |
| 0x20 | ADD | opcode | Pop b,a; push a+b |
| 0x21 | SUB | opcode | Pop b,a; push a-b |
| 0x30 | OUT | opcode | Pop and emit low byte |
| 0x40 | JMP | opcode + u32 | Set instruction pointer |
| 0x41 | JZ | opcode + u32 | Pop; branch if zero |

## Assembler syntax
- Labels end in `:`.
- Mnemonics are case-insensitive.
- `PUSHI` accepts decimal or `0x` integer.
- `JMP` and `JZ` accept labels.
- `;` starts a comment.
- `.entry label` is accepted for documentation; current flat binary starts at offset zero, so entry labels must resolve to zero until the container format lands.

## ABI and safety direction
The VM will have a bounded operand stack, bounded instruction count, validated branch targets, no direct host pointers, and explicit host-call capabilities. No bytecode may access kernel memory directly.
