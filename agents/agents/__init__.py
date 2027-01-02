"""The seven SAMCROS development agents plus construction helpers."""

from __future__ import annotations

from pathlib import Path

from ..evidence import EvidenceLog
from ..repo import Repository
from .architect import ArchitectAgent
from .base import Agent
from .builder import BuilderAgent
from .crow import CrowAgent
from .integrator import IntegratorAgent
from .kernel import KernelAgent
from .monc import MonCAgent
from .qa import QAAgent

AGENT_NAMES = ("architect", "kernel", "monc", "crow", "builder", "qa", "integrator")


def build_agents(
    repo: Repository,
    log: EvidenceLog,
    run_dir: str | Path,
) -> dict[str, Agent]:
    run_path = Path(run_dir)
    return {
        "architect": ArchitectAgent(repo, log, run_path),
        "kernel": KernelAgent(repo, log, run_path),
        "monc": MonCAgent(repo, log, run_path),
        "crow": CrowAgent(repo, log, run_path),
        "builder": BuilderAgent(repo, log, run_path),
        "qa": QAAgent(repo, log, run_path),
        "integrator": IntegratorAgent(repo, log, run_path),
    }


def get_agent(name: str, repo: Repository, log: EvidenceLog, run_dir: str | Path) -> Agent:
    agents = build_agents(repo, log, run_dir)
    if name not in agents:
        raise KeyError(f"unknown agent: {name}")
    return agents[name]