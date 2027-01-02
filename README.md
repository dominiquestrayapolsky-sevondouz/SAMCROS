# 🖥️ SAMCROS Genesis

<p align="center">
  <strong>THE MODULAR · LOCAL-FIRST · AGENTIC OS EXPERIMENT</strong><br>
  <em>Build the foundation. Compose the system. Keep control local.</em>
</p>

<p align="center">
  <a href="https://github.com/dominiquestrayapolsky-sevondouz/SAMCROS/actions/workflows/ci.yml"><img src="https://github.com/dominiquestrayapolsky-sevondouz/SAMCROS/actions/workflows/ci.yml/badge.svg?branch=main" alt="SAMCROS checks"></a>
  <img src="https://img.shields.io/badge/version-0.5.0-blue" alt="Version 0.5.0">
  <img src="https://img.shields.io/badge/target-x86%20Multiboot2-lightgrey" alt="x86 Multiboot2">
  <img src="https://img.shields.io/badge/status-experimental-orange" alt="Experimental">
  <img src="https://img.shields.io/badge/license-AGPL--3.0-green" alt="AGPL 3.0">
</p>

<p align="center">
  <a href="#-download-samcros">⬇️ Download</a> ·
  <a href="#-quick-start">🚀 Quick start</a> ·
  <a href="docs/ROADMAP.md">🧭 Roadmap</a> ·
  <a href="docs/BUILD_STATUS.md">🧪 Build status</a> ·
  <a href="docs/ANDROID_BUILD.md">📱 Android build</a>
</p>

---

> ## ⚡ GENESIS v0.5.0 — EXPERIMENTAL DEVELOPER RELEASE
>
> SAMCROS is an operating-system research project. This repository provides the kernel source, boot configuration, language prototypes, and development tools.
>
> **There is no prebuilt, boot-tested ISO published yet.** Download the source package below and build the bootable image locally.

## ⬇️ Download SAMCROS

<p align="center">
  <a href="https://github.com/dominiquestrayapolsky-sevondouz/SAMCROS/archive/refs/heads/main.zip">
    <img src="https://img.shields.io/badge/⬇️_DOWNLOAD-SOURCE_ZIP-2563EB?style=for-the-badge" alt="Download source ZIP">
  </a>
  &nbsp;
  <a href="https://github.com/dominiquestrayapolsky-sevondouz/SAMCROS/archive/refs/heads/main.tar.gz">
    <img src="https://img.shields.io/badge/📦_DOWNLOAD-SOURCE_TAR.GZ-374151?style=for-the-badge" alt="Download source TAR.GZ">
  </a>
</p>

| Package | What's included | Availability |
|---|---|---|
| 📦 Source ZIP | Complete source snapshot of the `main` branch | ✅ Download now |
| 📦 Source TAR.GZ | Same source, compressed as TAR.GZ | ✅ Download now |
| 💿 Bootable ISO | `samcros-genesis-v0.5.iso` | 🛠️ Build locally; no hosted ISO yet |
| 🖥️ Desktop installer / live image | Graphical desktop and installer | 🔭 Future development |

**Important:** The download buttons provide source code, not an installable ISO image. A versioned, boot-tested ISO will be attached here when one is ready for distribution.

## 🧬 What is SAMCROS?

**SAMCROS** stands for **System Architecture for Modular Computing, Runtime, Orchestration and Services**.

SAMCROS is an experimental, local-first operating-system foundation exploring how a modular kernel, native command environments, system services, and future agent orchestration can work together as one coherent system.

### 🌌 Design principles

- 🧩 **Modular by design** — separate kernel mechanisms, interfaces, tools, and services.
- 🏠 **Local-first control** — prioritize local execution and explicit permission boundaries.
- ⚙️ **Native system language experiments** — develop CROW and monC as integrated parts of the environment.
- 🧠 **Agent-ready direction** — create architectural foundations for future orchestration, not pretend that a finished agent runtime already exists.
- 🔭 **Extensible over time** — evolve toward broader hardware, graphics, runtime, and device capabilities.

## 🚀 Genesis v0.5.0 — What's inside?

| Component | v0.5.0 status |
|---|---|
| 🧱 Kernel foundation | 32-bit x86 Multiboot2 bootstrap and C kernel |
| 🔌 Boot path | GRUB BIOS configuration and ISO build target |
| 🖥️ Early console | VGA text output and serial logging |
| 🔍 Hardware diagnostics | Basic CPUID and Multiboot2 memory-map reporting |
| 🐦 CROW | Python assembler prototype and example program |
| 🔣 monC | Python reference tooling, native structural checks, and command catalogue |
| 🧪 Quality | 65 Python tests (14 host + 51 agent-system), 10 Rust tests, ABI smoke, kernel validation, version gate, and GitHub Actions (Python, kernel, Rust, stability) |
| 🤖 Host-side agent system | Implemented MVP (`agents/`): 7 agents, budgets, redacted evidence, QA gate, and allow-listed commits; external to the OS |

### 🛠️ Current implementation boundaries

Genesis v0.5.0 is a **kernel and language-tooling foundation**, not a daily-driver operating system. It does not yet provide a production desktop, general-purpose driver stack, complete memory management, process isolation, a hardened security model, or a finished agent runtime.

Paging, heap allocation, interrupt handling, scheduling, storage, and broad device support remain future work. Hardware diagnostics are informational and do not imply broad hardware compatibility. A monC validation result is not authorization to execute a privileged operation. A host-side MVP agent system (`agents/`) exists outside the OS; the kernel itself has no agent runtime and this system does not run inside the kernel.

> 🧪 **Verified on 2027-01-02:** `make version-check` reports `0.5.0`, `make test` passes 65/65 (14 host + 51 agent-system), `make monc-rust-test` passes 10/10, `make monc-abi-test` passes 5/5, `make pmm-test` and `make heap-test` pass, and the prebuilt `build/samcros-genesis-v0.5.iso` is 10,416,128 bytes (SHA-256 `b36c001ce11c4f834d1e3018d9e3a0e0818a9dbb3c7654a7736128c1aecb3576`). A QEMU CROW boot (entry selected from the GRUB menu; the repo default is the desktop entry) reached `crow>`, showed ticks 1364→1566, handled `int3`, reported PMM 2048 free frames, full heap reclaim, `heaptest` 8/8/realloc 128 ok, and no `FATAL`. The host-side agent system also passes `python3 -m agents demo --no-commit` with QA/integrator pass. See [BUILD_STATUS](docs/BUILD_STATUS.md) and [AGENT_SYSTEM](docs/AGENT_SYSTEM.md). The chosen next milestone is in [ADR-0002](docs/decisions/ADR-0002-kernel-memory-foundation.md).

## ⚡ Quick start

### 1️⃣ Get the source

Download the ZIP above, or clone the repository:

```bash
git clone https://github.com/dominiquestrayapolsky-sevondouz/SAMCROS.git
cd SAMCROS
```

### 2️⃣ Run the test suite

Requires Python 3.10 or newer, plus Cargo for the Rust checks:

```bash
make test              # version gate + Python suite (14 tests)
make monc-rust-test    # Rust monC core (10 tests)
make monc-abi-test     # C ABI smoke test (5 assertions)
make pmm-test          # frame allocator unit tests (C)
```

### 3️⃣ Build the kernel

The kernel target is 32-bit x86. Use an i686 cross-compiler, assembler, linker, and Make:

```bash
make clean
make kernel CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
make validate CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
```

Kernel output: `build/samcros-kernel.elf`

### 4️⃣ Create a bootable ISO

The ISO target additionally requires GRUB rescue tooling and `xorriso`:

```bash
make iso CC=i686-linux-gnu-gcc AS=i686-linux-gnu-as LD=i686-linux-gnu-ld
```

Expected output: `build/samcros-genesis-v0.5.iso`

The Makefile validates the kernel before creating the ISO. A successful compile or link is not, by itself, proof that the image boots correctly on every machine.

### 5️⃣ Boot it in QEMU

On a host with QEMU's i386 system emulator:

```bash
qemu-system-i386 \
  -machine pc -accel tcg -m 256M \
  -cdrom build/samcros-genesis-v0.5.iso \
  -boot d -nographic -serial mon:stdio -monitor none -no-reboot
```

💡 In `-nographic` mode, use the serial terminal; the VGA text display is not visible in that mode.

### 6️⃣ Use the host-side agent system (MVP)

The `agents/` package is host-side Python, external to the OS. It turns a repository-aware task into a bounded plan, runs specialized agents and independent QA, records redacted evidence, and commits only allow-listed paths on a feature branch.

```bash
python3 -m agents demo --no-commit --no-boot   # fast verification
python3 -m agents demo --no-commit             # with CROW boot
python3 -m agents demo --branch feat/agent-system \
  --paths .gitignore agents tests README.md CHANGELOG.md \
           docs/AGENT_SYSTEM.md docs/AGENT_SYSTEM_STARTUP.md docs/BUILD_STATUS.md
```

The last form requests a commit only after QA passes. See [AGENT_SYSTEM.md](docs/AGENT_SYSTEM.md) and [AGENT_SYSTEM_STARTUP.md](docs/AGENT_SYSTEM_STARTUP.md). The system never pushes, merges, deploys, or commits to protected branches.

## 📱 Build on Android / Termux

SAMCROS can be developed on an Android ARM64 device using Termux and Debian proot. The host is ARM64; the kernel target remains 32-bit x86, so a cross-toolchain is required.

👉 **[Open the Android ARM64 + Termux + Debian build guide](docs/ANDROID_BUILD.md)**

The guide covers the cross-compiler, GRUB BIOS module files, ISO utilities, copying the image to Android Downloads, and launching QEMU.

## 🗂️ Project map

| Directory | Purpose |
|---|---|
| `kernel/` | Boot entry, kernel source, linker script, Multiboot2 definitions |
| `boot/` | GRUB boot configuration |
| `crow/` and `tools/crowasm.py` | CROW documentation and assembler prototype |
| `monc/`, `interfaces/monc/`, `tools/monc.py` | monC language and reference tooling |
| `crates/monc-core` | Rust monC semantic core and host C ABI |
| `scripts/` | Version consistency check |
| `services/` | Early service design |
| `system/` | System profiles and configuration |
| `examples/` | CROW and monC examples |
| `tests/` | Regression tests, including the 50 agent-system tests |
| `agents/` | Host-side multi-agent planner/executor, evidence, and gated commits |
| `docs/` | Architecture, build status, release notes, and roadmap |

## 📚 Documentation

- 📰 [Release notes](docs/RELEASE_NOTES.md)
- 🧭 [Development roadmap](docs/ROADMAP.md)
- 🧪 [Current build status and limitations](docs/BUILD_STATUS.md)
- 🤖 [Host-side multi-agent system](docs/AGENT_SYSTEM.md)
- 🚀 [Agent system startup/operating guide](docs/AGENT_SYSTEM_STARTUP.md)
- 📱 [Android / Termux build guide](docs/ANDROID_BUILD.md)
- 🐦 [CROW ISA notes](docs/CROW_ISA.md)
- 🔣 [monC language reference](docs/MONC_LANGUAGE_REFERENCE.md)
- 🧩 [Native monC notes](docs/NATIVE_MONC.md)
- 🤖 [Discord bot and notifications](docs/DISCORD_BOTS.md)
- 🧠 [Decision records](docs/decisions/)
- 🛡️ [Security policy](SECURITY.md)
- 🤝 [Contributing guide](CONTRIBUTING.md)

## 🛡️ Safety and project status

SAMCROS is experimental software. Do not use it for safety-critical workloads, as a security boundary, or to store sensitive data. It is not a replacement for a mature general-purpose operating system. Review the build status and security policy before testing.

## 🤝 Contributing

Bug reports, reproducible test cases, documentation improvements, and focused pull requests are welcome. Include your host architecture, toolchain versions, exact commands, and complete error output when reporting build problems.

See [CONTRIBUTING.md](CONTRIBUTING.md).

## 📜 License

SAMCROS is published under the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See [LICENSE](LICENSE) for the full license text.

---

<p align="center">
  <strong>🖥️ SAMCROS GENESIS</strong><br>
  <em>Experimental OS foundation · v0.5.0 · Built in the open</em><br><br>
  <sub>⚡ Modular · 🏠 Local-first · 🧠 Agentic direction</sub>
</p>
