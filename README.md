# SAMCROS Genesis

**Experimental agentic operating-system foundation · Release v0.5.0**

SAMCROS (System Architecture for Modular Computing, Runtime, Orchestration and Services) is an experimental, local-first operating-system project exploring a modular kernel foundation, the CROW low-level interface, and monC command semantics.

> **Status:** experimental research / development software. This is not a production-ready operating system and must not be used for safety-critical workloads.

## Project goals

- Build a portable OS foundation with a clear separation between kernel mechanisms and higher-level services.
- Explore **CROW**, a hybrid assembly / terminal-oriented instruction and command environment.
- Explore **monC**, a structured command language with explicit validation states.
- Keep the architecture modular so future hardware, runtime, graphics, and agent services can be developed independently.
- Prefer local execution and explicit permission boundaries.

## What is in v0.5.0

- 32-bit x86 Multiboot2 kernel bootstrap and linker layout.
- C kernel source with early console, CPU diagnostics, and native monC command catalogue.
- CROW assembler prototype and example program.
- Python monC reference tooling and native monC structural checks.
- Build validation script, regression tests, architecture notes, and Android/Termux build guidance.

### Current limitations

This release is a foundation, not a complete OS. It does not provide a production desktop, general-purpose driver stack, process isolation, complete memory management, a hardened security model, or a finished agent runtime. CPU diagnostics are informational and do not imply broad hardware support. A monC validation result is not authorization to execute a privileged operation.

## Repository layout

| Path | Purpose |
| --- | --- |
| `kernel/` | x86 boot entry, kernel source, linker script, Multiboot2 definitions |
| `crow/` and `tools/crowasm.py` | CROW documentation and assembler prototype |
| `monc/`, `interfaces/monc/`, `tools/monc.py` | monC documentation, interface notes, reference tooling |
| `services/` | Early service design notes |
| `system/` | System profiles and configuration |
| `boot/` | GRUB boot configuration |
| `examples/` | CROW and monC examples |
| `tests/` | Regression tests |
| `docs/` | Architecture, build status, roadmap, and language references |

## Build and test

### Host-side tests

Requires Python 3.10+.

```bash
python3 -m unittest discover -s tests -v
```

### Kernel build

Requires an i686 cross-compiler, assembler, linker, Make, and GRUB tooling appropriate to your host.

```bash
make clean
make kernel CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
make validate CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
```

See [Android / Termux build notes](docs/ANDROID_BUILD.md) for the Android ARM64 + Debian proot workflow. See [Build status](docs/BUILD_STATUS.md) for known constraints.

## Documentation

- [Release notes](docs/RELEASE_NOTES.md)
- [Roadmap](docs/ROADMAP.md)
- [CROW ISA notes](docs/CROW_ISA.md)
- [monC language reference](docs/MONC_LANGUAGE_REFERENCE.md)
- [Native monC notes](docs/NATIVE_MONC.md)
- [Build status](docs/BUILD_STATUS.md)
- [Security policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)

## Security and privacy

SAMCROS v0.5.0 is not a hardened operating system. Do not store real credentials in the repository or use it to protect sensitive workloads. See [SECURITY.md](SECURITY.md) for responsible vulnerability reporting and current limitations.

## Contributing

Issues and focused pull requests are welcome. Please include reproduction steps, host/toolchain details, test results, and a concise explanation of the change. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

No open-source license has been selected for this repository yet. Until a license is added by the maintainer, all rights are reserved by default; public visibility does not itself grant permission to reuse, modify, or redistribute the code.
