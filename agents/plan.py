"""Task-tree planning and validation.

The orchestrator executes a tree, not a flat list. Every node is a task except
the optional root coordinator. Validation happens before execution so a bad
plan cannot consume the run budget or spawn a self-replicating agent.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from .budget import RunBudget
from .errors import PlanValidationError


@dataclass
class PlanNode:
    agent: str
    goal: str
    input: dict = field(default_factory=dict)
    children: list["PlanNode"] = field(default_factory=list)
    depends_on: list[str] = field(default_factory=list)
    id: str = ""

    def __post_init__(self) -> None:
        if not self.id:
            self.id = f"node-{abs(hash((self.agent, self.goal))) % 10**12:04x}"


@dataclass
class Plan:
    root_goal: str
    root: PlanNode
    acceptance: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        _assign_ids(self.root)

    def nodes(self) -> list[PlanNode]:
        out: list[PlanNode] = []

        def walk(node: PlanNode) -> None:
            out.append(node)
            for child in node.children:
                walk(child)

        walk(self.root)
        return out

    def by_id(self) -> dict[str, PlanNode]:
        return {node.id: node for node in self.nodes()}

    @property
    def stats(self) -> dict:
        return plan_stats(self)

    @property
    def execution_order(self) -> list[str]:
        return [node.id for node in execution_order(self)]

    def to_dict(self) -> dict:
        def node_dict(node: PlanNode) -> dict:
            return {
                "id": node.id,
                "agent": node.agent,
                "goal": node.goal,
                "input": node.input,
                "depends_on": node.depends_on,
                "children": [node_dict(child) for child in node.children],
            }

        return {
            "root_goal": self.root_goal,
            "root": node_dict(self.root),
            "acceptance": self.acceptance,
            "risks": self.risks,
            "metadata": self.metadata,
            "stats": plan_stats(self),
        }


def _assign_ids(node: PlanNode, prefix: str = "n") -> None:
    node.id = f"{prefix}{abs(hash((node.agent, node.goal))) % 10**8:06x}"
    for index, child in enumerate(node.children, start=1):
        _assign_ids(child, f"{node.id}-{index}-")


def execution_order(plan: Plan) -> list[PlanNode]:
    """Return nodes in an order that respects tree edges and dependency edges.

    Tree edges mean a parent must run before its children. Dependency edges add
    extra constraints, including cross-branch dependencies. Kahn's algorithm with
    a deterministic ready-set based on plan order makes the result stable.
    """

    nodes = plan.by_id()
    parent: dict[str, str | None] = {}

    def index(node: PlanNode, parent_id: str | None) -> None:
        parent[node.id] = parent_id
        for child in node.children:
            index(child, node.id)

    index(plan.root, None)
    predecessors: dict[str, set[str]] = {}
    dependents: dict[str, list[str]] = {node_id: [] for node_id in nodes}
    for node in plan.nodes():
        preds = set(node.depends_on)
        if parent[node.id] is not None:
            preds.add(parent[node.id])
        predecessors[node.id] = preds
        for dep in preds:
            dependents[dep].append(node.id)

    indegree = {node_id: len(preds) for node_id, preds in predecessors.items()}
    ready = [node_id for node_id, degree in indegree.items() if degree == 0]
    order: list[PlanNode] = []
    while ready:
        current = next(node for node in plan.nodes() if node.id in ready)
        ready.remove(current.id)
        order.append(current)
        for dependent in dependents[current.id]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)

    if len(order) != len(nodes):
        remaining = [node.id for node in plan.nodes() if node.id not in {item.id for item in order}]
        raise PlanValidationError(f"dependency cycle involving: {', '.join(remaining)}")
    return order


def validate_plan(
    plan: Plan,
    budget: RunBudget,
    known_agents: Iterable[str],
) -> None:
    """Raise PlanValidationError if the tree violates any system limit."""

    known = set(known_agents)
    nodes = plan.nodes()
    if len(nodes) > budget.max_tasks:
        raise PlanValidationError(
            f"plan has {len(nodes)} nodes, exceeding max_tasks {budget.max_tasks}"
        )

    ids = {node.id for node in nodes}
    if len(ids) != len(nodes):
        raise PlanValidationError("plan contains duplicate node ids")

    seen_goals: set[tuple[str, str]] = set()

    def walk(node: PlanNode, depth: int, parent_agent: str | None) -> None:
        if depth > budget.max_depth:
            raise PlanValidationError(
                f"node {node.id} depth {depth} exceeds max_depth {budget.max_depth}"
            )
        if len(node.children) > budget.max_children:
            raise PlanValidationError(
                f"node {node.id} has {len(node.children)} children, "
                f"exceeding max_children {budget.max_children}"
            )
        if node.agent != "coordinator" and node.agent not in known:
            raise PlanValidationError(f"unknown agent in plan: {node.agent!r}")
        if node.agent != "coordinator" and parent_agent == node.agent:
            raise PlanValidationError(
                f"self-replication blocked: {node.agent} cannot spawn {node.agent} "
                f"(goal: {node.goal})"
            )
        key = (node.agent, node.goal)
        if key in seen_goals:
            raise PlanValidationError(
                f"duplicate agent/goal blocked (possible loop): {node.agent}/{node.goal}"
            )
        seen_goals.add(key)
        for dependency in node.depends_on:
            if dependency not in ids:
                raise PlanValidationError(
                    f"node {node.id} depends on missing node {dependency}"
                )
        for child in node.children:
            walk(child, depth + 1, node.agent)

    walk(plan.root, 0, None)
    # The tree plus dependencies must form a DAG; a cycle would make execution
    # order impossible and could otherwise hide a cross-branch deadlock.
    try:
        execution_order(plan)
    except PlanValidationError as exc:
        raise PlanValidationError(f"dependency graph invalid: {exc}") from exc


def plan_stats(plan: Plan) -> dict:
    nodes = plan.nodes()
    depths: dict[str, int] = {}

    def walk(node: PlanNode, depth: int) -> None:
        depths[node.id] = depth
        for child in node.children:
            walk(child, depth + 1)

    walk(plan.root, 0)
    by_agent: dict[str, int] = {}
    by_depth: dict[int, int] = {}
    for node in nodes:
        by_agent[node.agent] = by_agent.get(node.agent, 0) + 1
        depth = depths[node.id]
        by_depth[depth] = by_depth.get(depth, 0) + 1
    return {
        "nodes": len(nodes),
        "by_agent": by_agent,
        "by_depth": by_depth,
        "max_depth": max(depths.values(), default=0),
        "dependencies": sum(len(node.depends_on) for node in nodes),
        "execution_order": [node.id for node in execution_order(plan)],
    }