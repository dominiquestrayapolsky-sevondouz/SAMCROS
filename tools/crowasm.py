#!/usr/bin/env python3
import argparse
import struct
import sys
from pathlib import Path

OPS = {
    "NOP": (0x00, 0), "HALT": (0x01, 0), "DROP": (0x11, 0),
    "DUP": (0x12, 0), "ADD": (0x20, 0), "SUB": (0x21, 0),
    "OUT": (0x30, 0), "PUSHI": (0x10, 4), "JMP": (0x40, 4), "JZ": (0x41, 4),
}

def parse(src):
    labels, instructions = {}, []
    for line_no, raw in enumerate(src.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if line.lower().startswith(".entry "):
            continue
        if ":" in line:
            label, rest = line.split(":", 1)
            label = label.strip()
            if not label or label in labels:
                raise ValueError(f"line {line_no}: invalid or duplicate label {label!r}")
            labels[label] = None
            line = rest.strip()
            if not line:
                continue
        parts = line.split()
        op = parts[0].upper()
        if op not in OPS:
            raise ValueError(f"line {line_no}: unknown instruction {op}")
        _, operand_size = OPS[op]
        if len(parts) != (2 if operand_size else 1):
            raise ValueError(f"line {line_no}: wrong operand count for {op}")
        instructions.append((line_no, op, parts[1] if operand_size else None, labels))
    offset = 0
    for line_no, op, operand, _ in instructions:
        # Labels are captured in source order below by a second pass.
        offset += 1 + OPS[op][1]
    # Rebuild offsets while preserving label positions.
    labels = {}
    records = []
    offset = 0
    for line_no, raw in enumerate(src.splitlines(), 1):
        line = raw.split(";", 1)[0].strip()
        if not line or line.lower().startswith(".entry "):
            continue
        if ":" in line:
            label, rest = line.split(":", 1)
            label = label.strip()
            if label in labels:
                raise ValueError(f"line {line_no}: duplicate label {label}")
            labels[label] = offset
            line = rest.strip()
            if not line:
                continue
        parts = line.split()
        op = parts[0].upper()
        if op not in OPS:
            raise ValueError(f"line {line_no}: unknown instruction {op}")
        operand_size = OPS[op][1]
        if len(parts) != (2 if operand_size else 1):
            raise ValueError(f"line {line_no}: wrong operand count for {op}")
        records.append((line_no, op, parts[1] if operand_size else None))
        offset += 1 + operand_size
    out = bytearray()
    for line_no, op, operand in records:
        opcode, operand_size = OPS[op]
        out.append(opcode)
        if operand_size:
            if op in ("JMP", "JZ"):
                if operand not in labels:
                    raise ValueError(f"line {line_no}: undefined label {operand}")
                value = labels[operand]
            else:
                value = int(operand, 0)
            if not 0 <= value <= 0xFFFFFFFF:
                raise ValueError(f"line {line_no}: operand out of u32 range")
            out.extend(struct.pack("<I", value))
    return bytes(out)

def main():
    ap = argparse.ArgumentParser(description="CROW bootstrap bytecode assembler")
    ap.add_argument("source")
    ap.add_argument("-o", "--output", required=True)
    args = ap.parse_args()
    try:
        binary = parse(Path(args.source).read_text(encoding="utf-8"))
        Path(args.output).write_bytes(binary)
        print(f"CROW: assembled {len(binary)} bytes -> {args.output}")
    except (OSError, ValueError) as exc:
        print(f"CROW assembler error: {exc}", file=sys.stderr)
        raise SystemExit(1)

if __name__ == "__main__":
    main()
