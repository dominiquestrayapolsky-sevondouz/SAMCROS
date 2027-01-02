import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.budget import MAX_CHILDREN, MAX_DEPTH, MAX_RETRIES, MAX_TASKS, RunBudget
from agents.errors import BudgetExceeded, PlanValidationError
from agents.plan import Plan, PlanNode, validate_plan
from agents.agents import AGENT_NAMES


class BudgetTests(unittest.TestCase):
    def test_documented_limits(self):
        self.assertEqual((MAX_DEPTH, MAX_CHILDREN, MAX_TASKS, MAX_RETRIES), (3, 5, 20, 2))

    def test_depth_limit(self):
        budget = RunBudget(max_depth=2)
        budget.add_task("root", None, 0)
        budget.add_task("child", "root", 1)
        budget.add_task("grand", "child", 2)
        with self.assertRaises(BudgetExceeded):
            budget.add_task("deep", "grand", 3)

    def test_child_limit(self):
        budget = RunBudget(max_children=2)
        budget.add_task("root", None, 0)
        budget.add_task("a", "root", 1)
        budget.add_task("b", "root", 1)
        with self.assertRaises(BudgetExceeded):
            budget.add_task("c", "root", 1)

    def test_total_task_limit(self):
        budget = RunBudget(max_tasks=3)
        for index in range(3):
            budget.add_task(f"t{index}", None, 0)
        with self.assertRaises(BudgetExceeded):
            budget.add_task("t3", None, 0)

    def test_retry_limit(self):
        budget = RunBudget(max_retries=2)
        budget.add_task("t", None, 0)
        budget.register_retry("t")
        budget.register_retry("t")
        with self.assertRaises(BudgetExceeded):
            budget.register_retry("t")

    def test_duplicate_task_rejected(self):
        budget = RunBudget()
        budget.add_task("same", None, 0)
        with self.assertRaises(BudgetExceeded):
            budget.add_task("same", None, 0)


class PlanValidationTests(unittest.TestCase):
    def test_valid_verification_plan(self):
        plan = Plan(
            "verify",
            PlanNode(
                "coordinator",
                "root",
                children=[
                    PlanNode("kernel", "kernel"),
                    PlanNode("monc", "monc"),
                    PlanNode("crow", "crow"),
                    PlanNode("builder", "builder"),
                    PlanNode(
                        "qa",
                        "qa",
                        children=[PlanNode("integrator", "integrator")],
                    ),
                ],
            ),
        )
        validate_plan(plan, RunBudget(), AGENT_NAMES)

    def test_self_replication_blocked(self):
        plan = Plan(
            "t",
            PlanNode(
                "coordinator",
                "root",
                children=[PlanNode("kernel", "kernel", children=[PlanNode("kernel", "child kernel")])],
            ),
        )
        with self.assertRaises(PlanValidationError):
            validate_plan(plan, RunBudget(), AGENT_NAMES)

    def test_too_many_children_blocked(self):
        plan = Plan(
            "t",
            PlanNode(
                "coordinator",
                "root",
                children=[PlanNode("kernel", f"child {index}") for index in range(6)],
            ),
        )
        with self.assertRaises(PlanValidationError):
            validate_plan(plan, RunBudget(), AGENT_NAMES)

    def test_duplicate_goal_loop_blocked(self):
        plan = Plan(
            "t",
            PlanNode(
                "coordinator",
                "root",
                children=[
                    PlanNode(
                        "kernel",
                        "same goal",
                        children=[PlanNode("monc", "same goal")],
                    )
                ],
            ),
        )
        # Different agents are allowed; the loop guard is on (agent, goal), so this is valid.
        validate_plan(plan, RunBudget(), AGENT_NAMES)
        duplicate = Plan(
            "t",
            PlanNode(
                "coordinator",
                "root",
                children=[PlanNode("kernel", "same goal", children=[PlanNode("kernel", "same goal")])],
            ),
        )
        with self.assertRaises(PlanValidationError):
            validate_plan(duplicate, RunBudget(), AGENT_NAMES)

    def test_unknown_agent_blocked(self):
        plan = Plan("t", PlanNode("coordinator", "root", children=[PlanNode("robot", "robot")]))
        with self.assertRaises(PlanValidationError):
            validate_plan(plan, RunBudget(), AGENT_NAMES)


if __name__ == "__main__":
    unittest.main()