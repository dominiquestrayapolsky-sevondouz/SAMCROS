"""Builder agent: build inputs, toolchain, profiles, GRUB defaults, and ISO artifacts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from ..models import AgentResult
from .base import Agent

CROSS = {
    "CC": "i686-linux-gnu-gcc",
    "AS": "i686-linux-gnu-as",
    "LD": "i686-linux-gnu-ld",
}


class BuilderAgent(Agent):
    name = "builder"
    role = "Inspects build inputs and toolchain, rebuilds the ISO when requested, and reports profile/GRUB/evidence-state facts."
    allowed_commands = ("make", "python3", "sha256sum", "grub-mkrescue", "xorriso")

    def run(self, task: Any, context: Any) -> AgentResult:
        input_data = task.input or {}
        rebuild = bool(input_data.get("rebuild_iso", False))
        findings_before = len(task.findings)

        targets = self.repo.make_targets()
        self.info(
            task,
            "Builder targets discovered",
            ", ".join(t for t in targets if t in {"iso", "kernel", "validate", "test"})
            or "no build targets found",
        )

        # Toolchain presence is checked without installing anything.
        tools = {
            "grub-mkrescue": shutil_which("grub-mkrescue"),
            "xorriso": shutil_which("xorriso"),
            "i686 gcc": shutil_which(CROSS["CC"]),
            "i686 as": shutil_which(CROSS["AS"]),
            "i686 ld": shutil_which(CROSS["LD"]),
            "qemu-system-i386": shutil_which("qemu-system-i386"),
        }
        missing = [name for name, path in tools.items() if not path]
        if missing:
            self.warn(task, "Missing build/boot tools", ", ".join(missing))
        else:
            self.info(task, "Build/boot tools present", ", ".join(tools))

        # Profiles and GRUB entries.
        profiles = self._load_profiles()
        grub = self._try_read("boot/grub/grub.cfg") or ""
        entries = self._parse_grub(grub)
        default_profile = self._default_profile(grub, entries)
        if profiles:
            missing_profiles = sorted(set(profiles) - {entry["profile"] for entry in entries})
            if missing_profiles:
                self.warn(
                    task,
                    "GRUB profiles do not cover profiles.json",
                    f"Missing GRUB entries for: {', '.join(missing_profiles)}",
                )
            else:
                self.info(task, "GRUB covers all declared profiles", ", ".join(sorted(profiles)))
        else:
            self.warn(task, "profiles.json missing or invalid", "Cannot compare GRUB entries to declared profiles")

        if default_profile and default_profile != "crow":
            self.warn(
                task,
                f"GRUB default is {default_profile.upper()}, not the headless CROW profile",
                "The default desktop profile needs a graphical harness; CROW is the profile that reaches a serial prompt under -nographic. "
                "Documentation must not claim the default is CROW.",
            )
        elif default_profile == "crow":
            self.info(task, "GRUB default is the CROW profile", "Headless serial boot is the default profile")

        # Reconcile a known stale BUILD_STATUS claim if present.
        build_status = self._try_read("docs/BUILD_STATUS.md") or ""
        if re.search(r"default[^\n]{0,80}CROW", build_status, re.I) and default_profile != "crow":
            self.warn(
                task,
                "BUILD_STATUS appears to claim a CROW default",
                "The document says the default boots CROW, but boot/grub/grub.cfg defaults to "
                f"{default_profile or 'an unknown profile'}. Reconcile the document with the actual GRUB default.",
            )

        # ISO: rebuild on request or when absent. Always back up before a rebuild.
        iso_before = self.repo.iso_info()
        iso_after = iso_before
        rebuild_needed = rebuild or iso_before is None
        if rebuild_needed:
            backup = self.repo.backup_iso(self.run_dir / "backups")
            if backup:
                self.info(task, "Existing ISO backed up before rebuild", backup)
            else:
                self.info(task, "No existing ISO to back up", "Rebuild will create a fresh artifact")
            result = self.command(
                task.id,
                ["make", "iso", f"CC={CROSS['CC']}", f"AS={CROSS['AS']}", f"LD={CROSS['LD']}"],
                timeout=300,
                summary="Build bootable ISO",
            )
            if not result.ok:
                self.fail(task, "ISO build failed", (result.stderr or result.stdout).strip()[:2000])
                return self.result(task, "fail", "ISO build failed", data={"iso_before": iso_before, "iso_after": None})
            self.info(task, "ISO build succeeded", result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "exit 0")
            iso_after = self.repo.iso_info()
        elif iso_before:
            self.info(task, "Existing ISO artifact found", f"{iso_before['path']} ({iso_before['size']} bytes, sha256 {iso_before['sha256'][:16]}...)")
        else:
            self.warn(task, "ISO artifact missing", "Run the Builder with rebuild_iso or run `make iso`")

        if iso_after:
            self.info(
                task,
                "Current ISO digest",
                f"{iso_after['path']} ({iso_after['size']} bytes, sha256 {iso_after['sha256']})",
            )

        # The desktop profile cannot be proven under -nographic; record that boundary.
        self.warn(
            task,
            "Graphical/desktop framebuffer profile is not headless-verified",
            "The GRUB desktop entry may start, but a framebuffer/compositor is not implemented and -nographic has no display. "
            "CROW is the verified serial profile.",
        )

        ok = iso_after is not None and not missing and not any(
            f.severity == "high" for f in task.findings[findings_before:]
        )
        return self.result(
            task,
            "ok" if ok else "warn",
            "Build inputs, profiles, and ISO state verified" if ok else "Build verification has warnings or failed",
            data={
                "targets": targets,
                "tools": tools,
                "grub_entries": entries,
                "default_profile": default_profile,
                "profiles": sorted(profiles) if isinstance(profiles, dict) else [],
                "iso_before": iso_before,
                "iso_after": iso_after,
            },
        )

    def _load_profiles(self) -> dict:
        try:
            data = json.loads(self.repo.read_text("system/profiles/profiles.json"))
            return data.get("profiles", {})
        except (FileNotFoundError, OSError, ValueError, AttributeError):
            return {}

    def _parse_grub(self, cfg: str) -> list[dict[str, str]]:
        entries: list[dict[str, str]] = []
        # Match menuentry blocks loosely but reliably for the checked-in GRUB file.
        for match in re.finditer(r"menuentry\s+'([^']*)'\s+--id\s+(\w+)\s*\{(.*?)\n\}", cfg, re.S):
            label, entry_id, body = match.groups()
            profile_match = re.search(r"profile=(\w+)", body)
            entries.append(
                {
                    "label": label,
                    "id": entry_id,
                    "profile": profile_match.group(1) if profile_match else "unknown",
                }
            )
        return entries

    def _default_profile(self, cfg: str, entries: list[dict[str, str]]) -> str | None:
        match = re.search(r"^\s*set\s+default\s*=\s*'?([0-9]+)'?", cfg, re.M)
        if not match:
            return None
        index = int(match.group(1))
        if 0 <= index < len(entries):
            return entries[index]["profile"]
        return None

    def _try_read(self, relative: str) -> str | None:
        try:
            return self.repo.read_text(relative, max_bytes=400_000)
        except (FileNotFoundError, OSError):
            return None


def shutil_which(name: str) -> str | None:
    import shutil

    return shutil.which(name)