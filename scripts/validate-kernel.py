#!/usr/bin/env python3
import struct
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise SystemExit("usage: validate-kernel.py build/samcros-kernel.elf")
p = Path(sys.argv[1])
data = p.read_bytes()
if data[:4] != b"\x7fELF":
    raise SystemExit("FAIL: not an ELF file")
if data[4] != 1 or data[5] != 1:
    raise SystemExit("FAIL: expected ELF32 little-endian")
if len(data) < 52:
    raise SystemExit("FAIL: truncated ELF header")
machine = struct.unpack_from("<H", data, 18)[0]
if machine != 3:
    raise SystemExit(f"FAIL: expected EM_386 (3), got {machine}")
magic = struct.pack("<I", 0xE85250D6)
limit = min(len(data), 32768)
pos = data.find(magic, 0, limit)
if pos < 0:
    raise SystemExit("FAIL: Multiboot2 magic not found in first 32 KiB")
if pos % 8:
    raise SystemExit("FAIL: Multiboot2 header is not 8-byte aligned")
if pos + 16 > len(data):
    raise SystemExit("FAIL: truncated Multiboot2 header")
arch, length, checksum = struct.unpack_from("<III", data, pos + 4)
if arch != 0:
    raise SystemExit(f"FAIL: unsupported Multiboot2 architecture field {arch}")
if length < 16 or pos + length > len(data):
    raise SystemExit("FAIL: invalid Multiboot2 header length")
if (0xE85250D6 + arch + length + checksum) & 0xFFFFFFFF:
    raise SystemExit("FAIL: Multiboot2 checksum mismatch")
print(f"PASS: ELF32 little-endian i386; Multiboot2 header at file offset {pos:#x}; length {length}")
