import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.agents import AGENT_NAMES, ArchitectAgent
from agents.agents.base import Agent
from agents.budget import RunBudget
from agents.evidence import EvidenceLog
from agents.models import Task
from agents.orchestrator import Orchestrator
from agents.plan import Plan, PlanNode, PlanValidationError, execution_order, validate_plan
from agents.repo import Repository

from agents_support import FakeAgent, init_repo


def make_spec(apply_commit=False, paths=None):
    return {
        "id": "dependency-test",
        "goal": "dependency test",
        "input": {
            "options": {
                "apply_commit": apply_commit,
                "paths": list(paths or []),
                "boot": False,
                "rebuild_iso": False,
                "boot_attempts": 2,
                "publish_evidence": False,
            },
            "repo_snapshot": {"dirty": False},
        },
    }


class RecordingAgent(FakeAgent):
    def __init__(self, name, repo, log, run_dir, behavior="ok", order=None):
        super().__init__(name, repo, log, run_dir, behavior)
        self.order = order if order is not None else []

    def run(self, task, context):
        self.order.append(task.id)
        return super().run(task, context)


class CommitThenFailThenOk(FakeAgent):
    def __init__(self, name, repo, log, run_dir, commit="a" * 40):
        super().__init__(name, repo, log, run_dir, "custom")
        self.commit = commit
        self.seen_commit_info = []

    def run(self, task, context):
        self.attempts += 1
        if self.attempts == 1:
            task.input["_commit_info"] = {"commit": self.commit, "branch": "feat/test"}
            return self.result(task, "fail", "simulated commit then failure")
        self.seen_commit_info.append(task.input.get("_commit_info"))
        return self.result(
            task,
            "ok",
            "recovered with commit",
            data={"commit": self.commit, "changed_files": ["f.txt"]},
        )


class DependencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        init_repo(self.root)
        self.repo = Repository(self.root)
        self.run_dir = Path(self.tmp.name) / "state" / "runs" / "test"
        self.log = EvidenceLog(self.run_dir)

    def _agents(self, order=None):
        return {
            "a": RecordingAgent("a", self.repo, self.log, self.run_dir, "ok", order),
            "b": RecordingAgent("b", self.repo, self.log, self.run_dir, "ok", order),
            "c": RecordingAgent("c", self.repo, self.log, self.run_dir, "ok", order),
            "d": RecordingAgent("d", self.repo, self.log, self.run_dir, "ok", order),
            "ok": RecordingAgent("ok", self.repo, self.log, self.run_dir, "ok", order),
            "blocked": RecordingAgent("blocked", self.repo, self.log, self.run_dir, "ok", order),
            "independent": RecordingAgent("independent", self.repo, self.log, self.run_dir, "ok", order),
            "bad": FakeAgent("bad", self.repo, self.log, self.run_dir, "always_fail"),
            "committer": CommitThenFailThenOk("committer", self.repo, self.log, self.run_dir),
            "qa": FakeAgent("qa", self.repo, self.log, self.run_dir, "qa_pass"),
            "integrator": FakeAgent("integrator", self.repo, self.log, self.run_dir, "integrator_pass"),
        }

    def test_dependency_order_and_history(self):
        order = []
        a = PlanNode("a", "A")
        b = PlanNode("b", "B")
        c = PlanNode("c", "C")
        d = PlanNode("d", "D")
        qa = PlanNode(
            "qa",
            "QA",
            children=[PlanNode("integrator", "integrator")],
        )
        plan = Plan(
            "test",
            PlanNode("coordinator", "root", children=[a, b, c, d, qa]),
        )
        # IDs are assigned by Plan.__post_init__; set dependency edges after.
        b.depends_on = [a.id]
        c.depends_on = [b.id]
        qa.depends_on = [a.id, b.id, c.id, d.id]
        integrator = qa.children[0]
        integrator.depends_on = [qa.id]
        orch = Orchestrator(self.repo, self.run_dir / "order", agents=self._agents(order))
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        self.assertEqual(report.status, "completed")
        by_agent = {t["agent"]: t for t in report.tasks}
        self.assertTrue(all(t["status"] == "succeeded" for t in report.tasks if t["agent"] != "coordinator"))
        ids = [t["id"] for t in report.tasks]
        self.assertLess(ids.index(by_agent["a"]["id"]), ids.index(by_agent["b"]["id"]))
        self.assertLess(ids.index(by_agent["b"]["id"]), ids.index(by_agent["c"]["id"]))
        self.assertLess(ids.index(by_agent["d"]["id"]), ids.index(by_agent["qa"]["id"]))
        self.assertLess(ids.index(by_agent["qa"]["id"]), ids.index(by_agent["integrator"]["id"]))
        self.assertEqual(order, [by_agent[name]["id"] for name in ("a", "b", "c", "d")])

    def test_cycle_is_rejected_before_execution(self):
        a = PlanNode("ok", "A")
        b = PlanNode("ok", "B")
        plan = Plan("cycle", PlanNode("coordinator", "root", children=[a, b]))
        # IDs are assigned by Plan.__post_init__; create the cycle after.
        b.depends_on = [a.id]
        a.depends_on = [b.id]
        with self.assertRaises(PlanValidationError):
            validate_plan(plan, RunBudget(), AGENT_NAMES)
        orch = Orchestrator(self.repo, self.run_dir / "cycle", agents=self._agents())
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        self.assertEqual(report.status, "failed")
        self.assertEqual(len(report.tasks), 1)  # root only; children never created
        self.assertIn("cycle", report.tasks[0]["error"] or "")

    def test_failed_dependency_blocks_descendant(self):
        order = []
        bad = PlanNode("bad", "bad")
        blocked = PlanNode("blocked", "blocked")
        independent = PlanNode("independent", "independent")
        plan = Plan("test", PlanNode("coordinator", "root", children=[bad, blocked, independent]))
        blocked.depends_on = [bad.id]
        orch = Orchestrator(self.repo, self.run_dir / "blocked", agents=self._agents(order))
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        tasks = {t["agent"]: t for t in report.tasks}
        self.assertEqual(tasks["bad"]["status"], "failed")
        self.assertEqual(tasks["bad"]["attempts"], 3)
        self.assertEqual(tasks["blocked"]["status"], "blocked")
        self.assertEqual(tasks["blocked"]["attempts"], 0)
        self.assertEqual(tasks["independent"]["status"], "succeeded")
        self.assertEqual(report.status, "failed")
        self.assertTrue(any("Unmet dependencies" in f["detail"] for t in report.tasks for f in t["findings"]))

    def test_attempt_history_and_commit_preservation(self):
        committer = PlanNode("committer", "commit then fail")
        dependent = PlanNode("ok", "dependent")
        qa = PlanNode("qa", "QA")
        integrator = PlanNode("integrator", "integrator")
        plan = Plan(
            "test",
            PlanNode("coordinator", "root", children=[committer, dependent, qa, integrator]),
        )
        dependent.depends_on = [committer.id]
        qa.depends_on = [dependent.id]
        integrator.depends_on = [qa.id]
        orch = Orchestrator(self.repo, self.run_dir / "history", agents=self._agents())
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        self.assertEqual(report.status, "completed")
        committer_task = next(t for t in report.tasks if t["agent"] == "committer")
        self.assertEqual(committer_task["attempts"], 2)
        self.assertEqual(len(committer_task["attempt_history"]), 2)
        self.assertEqual(committer_task["attempt_history"][0]["status"], "fail")
        self.assertEqual(committer_task["attempt_history"][1]["status"], "ok")
        self.assertEqual(committer_task["attempt_history"][0]["commit_input"]["commit"], "a" * 40)
        self.assertEqual(committer_task["attempt_history"][1]["commit_input"]["commit"], "a" * 40)
        self.assertEqual(committer_task["attempt_history"][1]["commit"], "a" * 40)
        dependent_task = next(t for t in report.tasks if t["agent"] == "ok")
        self.assertEqual(dependent_task["status"], "succeeded")

    def test_verification_plan_has_explicit_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo_root = Path(tmp) / "repo"
            init_repo(repo_root)
            repo = Repository(repo_root)
            run_dir = Path(tmp) / "run"
            log = EvidenceLog(run_dir)
            architect = ArchitectAgent(repo, log, run_dir)
            root_task = Task(
                id="root",
                goal="Verify SAMCROS tests and CROW boot",
                agent="coordinator",
                depth=0,
                parent_id=None,
                input={
                    "options": {
                        "apply_commit": False,
                        "paths": [],
                        "boot": True,
                        "boot_attempts": 2,
                        "rebuild_iso": False,
                        "publish_evidence": False,
                    },
                    "repo_snapshot": {"dirty": False},
                },
                max_attempts=3,
            )
            budget = RunBudget()
            plan = architect.plan(root_task, budget, repo)
            validate_plan(plan, budget, AGENT_NAMES)
            nodes = plan.by_id()
            qa = next(node for node in nodes.values() if node.agent == "qa")
            integrator = next(node for node in nodes.values() if node.agent == "integrator")
            verifiers = [node for node in nodes.values() if node.agent in {"kernel", "monc", "crow", "builder"}]
            self.assertEqual(len(verifiers), 4)
            self.assertTrue({node.id for node in verifiers}.issubset(set(qa.depends_on)))
            self.assertIn(qa.id, integrator.depends_on)
            order = [node.id for node in execution_order(plan)]
            self.assertLess(order.index(qa.id), order.index(integrator.id))
            for verifier in verifiers:
                self.assertLess(order.index(verifier.id), order.index(qa.id))


if __name__ == "__main__":
    unittest.main()