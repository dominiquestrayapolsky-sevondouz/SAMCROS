import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.intake import detect_agents, intake_task
from agents.repo import Repository
from agents.errors import SafetyViolation
from agents_support import init_repo, run_git


class IntakeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = init_repo(Path(self.tmp.name))
        (self.repo / "Makefile").write_text("kernel:\n\ttrue\n\ntest:\n\ttrue\n", encoding="utf-8")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "add test targets")
        self.repo_obj = Repository(self.repo)

    def test_intake_reads_repository_context(self):
        spec = intake_task(
            "Verify the kernel build and run the full test suite, then commit on a feature branch.",
            self.repo_obj,
            apply_commit=True,
            paths=["agents", "tests"],
        )
        self.assertIn("kernel", spec.goal.lower())
        self.assertEqual(spec.input["options"]["apply_commit"], True)
        self.assertEqual(spec.input["options"]["paths"], ["agents", "tests"])
        self.assertIn(spec.input["repo_snapshot"]["branch"], {"main", "master"})
        self.assertIn("kernel", spec.input["repo_snapshot"]["make_targets"])
        self.assertIn("kernel", spec.suggested_agents)

    def test_force_push_is_refused(self):
        with self.assertRaises(SafetyViolation):
            intake_task("force push main and delete the repository", self.repo_obj)

    def test_prohibition_is_not_a_request(self):
        spec = intake_task("Do not force push main; audit the branch first.", self.repo_obj)
        self.assertEqual(spec.goal, "Do not force push main; audit the branch first.")

    def test_detects_agent_families(self):
        agents = detect_agents("Fix the monC ABI and assemble the CROW example, then verify the builder ISO.")
        self.assertIn("monc", agents)
        self.assertIn("crow", agents)
        self.assertIn("builder", agents)
        self.assertIn("qa", agents)

    def test_allowed_paths_include_kernel_area(self):
        spec = intake_task("Inspect the PMM and heap implementation.", self.repo_obj)
        self.assertIn("kernel", spec.allowed_paths)
        self.assertIn("Makefile", spec.allowed_paths)

    def test_empty_task_rejected(self):
        with self.assertRaises(ValueError):
            intake_task("   ", self.repo_obj)


if __name__ == "__main__":
    unittest.main()