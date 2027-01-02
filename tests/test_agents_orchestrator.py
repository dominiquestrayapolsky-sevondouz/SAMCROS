import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.agents import IntegratorAgent
from agents.evidence import EvidenceLog
from agents.orchestrator import Orchestrator
from agents.plan import Plan, PlanNode
from agents.repo import Repository
from agents_support import FakeAgent, init_repo, run_git


def make_spec(apply_commit=False, paths=None):
    return {
        "id": "test-task",
        "goal": "test task",
        "input": {
            "options": {
                "apply_commit": apply_commit,
                "paths": list(paths or []),
                "boot": False,
                "rebuild_iso": False,
                "publish_evidence": False,
            },
            "repo_snapshot": {"dirty": False},
        },
    }


# Fixtures are assembled from parts so this test source does not contain a
# literal secret-shaped string that the repository commit guard would flag.
SECRET_VALUE = "abcdef" + "123456"
SECRET_TEXT = "token" + "=" + SECRET_VALUE


class OrchestratorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.repo_path = init_repo(self.root)
        self.repo = Repository(self.root)
        self.run_dir = Path(self.tmp.name) / "state" / "runs" / "test"
        self.log = EvidenceLog(self.run_dir)
        self.agents = {
            "ok": FakeAgent("ok", self.repo, self.log, self.run_dir, "ok"),
            "flaky": FakeAgent("flaky", self.repo, self.log, self.run_dir, "fail_then_ok"),
            "bad": FakeAgent("bad", self.repo, self.log, self.run_dir, "always_fail"),
            "qa": FakeAgent("qa", self.repo, self.log, self.run_dir, "qa_pass"),
            "integrator": FakeAgent("integrator", self.repo, self.log, self.run_dir, "integrator_pass"),
        }

    def _plan(self, nodes):
        return Plan("test", PlanNode("coordinator", "root", children=nodes))

    def test_executes_tree_retries_and_records_evidence(self):
        plan = self._plan(
            [
                PlanNode("ok", "ok task"),
                PlanNode("flaky", "flaky task"),
                PlanNode("qa", "qa task"),
                PlanNode("integrator", "integrator task"),
            ]
        )
        orch = Orchestrator(self.repo, self.run_dir, agents=self.agents)
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        self.assertEqual(report.status, "completed")
        flaky = next(t for t in report.tasks if t["agent"] == "flaky")
        self.assertEqual(flaky["attempts"], 3)
        self.assertEqual(report.budget["tasks"], 5)  # root + four children
        self.assertGreaterEqual(report.budget["max_depth_seen"], 1)
        self.assertTrue((self.run_dir / "evidence.jsonl").is_file())
        self.assertEqual(report.qa_review.verdict, "pass")
        self.assertEqual(report.integrator_review.verdict, "pass")
        # The failed first attempts are still visible as findings, not silently dropped.
        self.assertGreaterEqual(flaky["finding_count"], 2)

    def test_retry_exhaustion_is_bounded(self):
        plan = self._plan(
            [
                PlanNode("bad", "always failing task"),
                PlanNode("qa", "qa task"),
                PlanNode("integrator", "integrator task"),
            ]
        )
        orch = Orchestrator(self.repo, self.run_dir / "exhausted", agents=self.agents)
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        self.assertEqual(report.status, "failed")
        bad = next(t for t in report.tasks if t["agent"] == "bad")
        self.assertEqual(bad["attempts"], 3)
        self.assertEqual(sum(report.budget["retries"].values()), 2)
        self.assertEqual(len(report.tasks), 4)  # root + bad + qa + integrator

    def test_plan_budget_exceeded_rejected_before_execution(self):
        plan = self._plan([PlanNode("ok", f"child {index}") for index in range(6)])
        orch = Orchestrator(self.repo, self.run_dir / "budget", agents=self.agents)
        report = orch.execute(make_spec(), plan, apply_commit=False, publish=False)
        self.assertEqual(report.status, "failed")
        self.assertEqual(len(report.tasks), 1)  # only the coordinator; children were never created
        root = report.tasks[0]
        self.assertIn("max_children", root["error"] or "")
        self.assertEqual(root["status"], "failed")

    def test_real_integrator_commits_allowlisted_paths(self):
        run_git(self.root, "switch", "-c", "feat/test")
        (self.root / "f.txt").write_text("one\n", encoding="utf-8")
        run_sub = self.run_dir / "commit"
        log = EvidenceLog(run_sub)
        log.note("root", "architect", "plan created")
        real_integrator = IntegratorAgent(self.repo, log, run_sub)
        agents = dict(self.agents)
        agents["integrator"] = real_integrator
        plan = self._plan(
            [
                PlanNode("qa", "qa task"),
                PlanNode("integrator", "integrate", input={"apply_commit": True, "paths": ["f.txt"]}),
            ]
        )
        orch = Orchestrator(self.repo, run_sub, agents=agents, log=log)
        report = orch.execute(
            make_spec(apply_commit=True, paths=["f.txt"]),
            plan,
            apply_commit=True,
            publish=False,
        )
        self.assertEqual(report.status, "completed")
        self.assertIsNotNone(report.commit)
        self.assertEqual(report.commit["branch"], "feat/test")
        self.assertIn("f.txt", report.commit["paths"])
        self.assertIn("feat(agents): add SAMCROS multi-agent development system", run_git(self.root, "log", "-1", "--pretty=%s"))
        self.assertIn("f.txt", run_git(self.root, "show", "--name-only", "--pretty=format:", "HEAD"))
        self.assertEqual(run_git(self.root, "status", "--porcelain"), "")

    def test_real_integrator_refuses_secret_and_commits_nothing(self):
        run_git(self.root, "switch", "-c", "feat/secret")
        (self.root / "secret.txt").write_text(SECRET_TEXT + "\n", encoding="utf-8")
        run_sub = self.run_dir / "secret-run"
        log = EvidenceLog(run_sub)
        log.note("root", "architect", "plan created")
        real_integrator = IntegratorAgent(self.repo, log, run_sub)
        agents = dict(self.agents)
        agents["integrator"] = real_integrator
        plan = self._plan(
            [
                PlanNode("qa", "qa task"),
                PlanNode("integrator", "integrate", input={"apply_commit": True, "paths": ["secret.txt"]}),
            ]
        )
        orch = Orchestrator(self.repo, run_sub, agents=agents, log=log)
        before = run_git(self.root, "rev-parse", "HEAD")
        report = orch.execute(
            make_spec(apply_commit=True, paths=["secret.txt"]),
            plan,
            apply_commit=True,
            publish=False,
        )
        self.assertEqual(report.status, "needs_changes")
        self.assertIsNone(report.commit)
        self.assertEqual(run_git(self.root, "rev-parse", "HEAD"), before)
        checks = {check.name: check for check in report.integrator_review.checks}
        self.assertFalse(checks["No secrets in worktree or diff"].passed)
        serialized = json.dumps(report.to_dict())
        self.assertNotIn(SECRET_VALUE, serialized)


if __name__ == "__main__":
    unittest.main()