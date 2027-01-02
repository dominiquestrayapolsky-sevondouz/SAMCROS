"""Persistent Sourcery-style background agent fleet for SAMCROS.

Host-side, external to the kernel. The fleet uses a shared SQLite queue,
isolated git worktrees, bounded recursive task discovery, lease-based recovery,
and a Discord control plane.

Safety boundaries:
- Never push, merge, reset, deploy, or commit.
- Never modify protected kernel/Rust/CROW/GRUB/ISO paths.
- Never apply a patch outside the allow-listed writer paths.
- Never treat a passing test as authorization for a new path.
"""

from __future__ import annotations

__version__ = "0.1.0"
SCHEMA = "samcros-fleet/1"

__all__ = ["__version__", "SCHEMA"]