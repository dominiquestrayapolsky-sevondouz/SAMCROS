import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.cli import main
from agents_support import init_repo, run_git


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.repo = init_repo(self.root)

    def test_help(self):
        proc = subprocess.run(
            [sys.executable, "-m", "agents", "--help"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("intake", proc.stdout)
        self.assertIn("demo", proc.stdout)

    def test_intake_writes_a_read_only_spec(self):
        code = main([
            "intake",
            "--repo", str(self.root),
            "--text", "Verify the kernel build and run the test suite.",
            "--paths", "agents", "tests",
            "--apply-commit",
            "--json",
        ])
        self.assertEqual(code, 0)
        specs = list((self.root / "agents" / "state" / "tasks").glob("*.json"))
        self.assertEqual(len(specs), 1)
        spec = json.loads(specs[0].read_text())
        self.assertEqual(spec["input"]["options"]["apply_commit"], True)
        self.assertEqual(spec["input"]["options"]["paths"], ["agents", "tests"])
        self.assertIn("repo_snapshot", spec["input"])

    def test_run_requires_a_task(self):
        code = main(["run", "--repo", str(self.root)])
        self.assertEqual(code, 2)

    def test_status_and_report(self):
        run_dir = self.root / "agents" / "state" / "runs" / "run-1"
        run_dir.mkdir(parents=True)
        report = {
            "task_id": "run-1",
            "goal": "test",
            "status": "completed",
            "branch": "feat/test",
            "head": "a" * 40,
            "commit": {"commit": "b" * 40, "branch": "feat/test"},
        }
        (run_dir / "report.json").write_text(json.dumps(report), encoding="utf-8")
        (run_dir / "report.md").write_text("# report\n", encoding="utf-8")
        code = main(["status", "--repo", str(self.root), "--json"])
        self.assertEqual(code, 0)
        # Capture stdout is not returned by main; exercise the parsers through a subprocess instead.
        proc = subprocess.run(
            [sys.executable, "-m", "agents", "status", "--repo", str(self.root), "--json"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(json.loads(proc.stdout)[0]["task_id"], "run-1")
        proc = subprocess.run(
            [sys.executable, "-m", "agents", "report", "--repo", str(self.root), "--run-id", "run-1"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("# report", proc.stdout)


if __name__ == "__main__":
    unittest.main()