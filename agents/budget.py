"""Hard recursion and fan-out limits for the agent orchestrator.

Limits are intentionally explicit and enforced before any child task is created:

* maximum task depth (root depth 0)
* maximum child tasks per parent task
* maximum total tasks in one run
* maximum retries per task (initial attempt plus retries)
"""

from __future__ import annotations

from collections import defaultdict
from typing import Iterable

from .errors import BudgetExceeded

MAX_DEPTH = 3
MAX_CHILDREN = 5
MAX_TASKS = 20
MAX_RETRIES = 2


class RunBudget:
    def __init__(
        self,
        max_depth: int = MAX_DEPTH,
        max_children: int = MAX_CHILDREN,
        max_tasks: int = MAX_TASKS,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self.max_depth = max_depth
        self.max_children = max_children
        self.max_tasks = max_tasks
        self.max_retries = max_retries
        self._children: dict[str, int] = defaultdict(int)
        self._retries: dict[str, int] = defaultdict(int)
        self._tasks: set[str] = set()
        self.max_depth_seen = 0

    def add_task(self, task_id: str, parent_id: str | None, depth: int) -> None:
        if not task_id:
            raise BudgetExceeded("task id must not be empty")
        if task_id in self._tasks:
            raise BudgetExceeded(f"duplicate task id: {task_id}")
        if depth > self.max_depth:
            raise BudgetExceeded(
                f"depth {depth} exceeds max_depth {self.max_depth} (task {task_id})"
            )
        if len(self._tasks) >= self.max_tasks:
            raise BudgetExceeded(
                f"total tasks {len(self._tasks) + 1} exceeds max_tasks {self.max_tasks}"
            )
        if parent_id is not None:
            if self._children[parent_id] >= self.max_children:
                raise BudgetExceeded(
                    f"task {parent_id} already has {self.max_children} children "
                    f"(max_children {self.max_children})"
                )
            self._children[parent_id] += 1
        self._tasks.add(task_id)
        self.max_depth_seen = max(self.max_depth_seen, depth)

    def can_retry(self, task_id: str) -> bool:
        return self._retries[task_id] < self.max_retries

    def register_retry(self, task_id: str) -> None:
        if not self.can_retry(task_id):
            raise BudgetExceeded(
                f"task {task_id} already used {self._retries[task_id]} retries "
                f"(max_retries {self.max_retries})"
            )
        self._retries[task_id] += 1

    def snapshot(self) -> dict:
        return {
            "max_depth": self.max_depth,
            "max_children": self.max_children,
            "max_tasks": self.max_tasks,
            "max_retries": self.max_retries,
            "tasks": len(self._tasks),
            "max_depth_seen": self.max_depth_seen,
            "children": dict(self._children),
            "retries": dict(self._retries),
        }

    def check_tree(self, tasks: Iterable["object"]) -> None:
        """Validate an already-built task tree against the same limits."""

        children: dict[str, int] = defaultdict(int)
        for task in tasks:
            if task.depth > self.max_depth:
                raise BudgetExceeded(f"task {task.id} depth {task.depth} exceeds {self.max_depth}")
            if task.id in self._tasks:
                raise BudgetExceeded(f"duplicate task id in tree: {task.id}")
            self._tasks.add(task.id)
            children[task.parent_id or ""] += 1
        for parent_id, count in children.items():
            if parent_id and count > self.max_children:
                raise BudgetExceeded(
                    f"parent {parent_id} has {count} children (max {self.max_children})"
                )