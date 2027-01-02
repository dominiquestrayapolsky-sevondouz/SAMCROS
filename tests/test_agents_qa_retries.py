import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.agents.qa import QAAgent
from agents.evidence import EvidenceLog
from agents.models import Check, Finding, Task
from agents.repo import Repository

from agents_support import init_repo


def boot_info(checks, findings=None, log="qemu-crow-serial-attempt.log"):
    return {
        "attempted": True,
        "checks": checks,
        "findings": findings or [],
        "markers": {},
        "log": log,
        "bytes": 1,
        "sha256": "0" * 64,
        "returncode": 0,
    }


class QABootAttemptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name) / "repo"
        init_repo(root)
        self.repo = Repository(root)
        self.run_dir = Path(self.tmp.name) / "run"
        self.log = EvidenceLog(self.run_dir)
        self.agent = QAAgent(self.repo, self.log, self.run_dir)

    def _task(self):
        return Task(
            id="qa-task",
            goal="boot CROW",
            agent="qa",
            depth=1,
            parent_id="root",
            input={"boot": True, "boot_attempts": 2},
        )

    def test_recovers_on_second_attempt_and_records_history(self):
        task = self._task()
        failed = boot_info(
            [Check("CROW boot", False, "transient boot failure")],
            [Finding("qa", "medium", "Transient boot failure", "first attempt")],
        )
        passed = boot_info([Check("CROW boot", True, "ok")])
        with patch.object(QAAgent, "_boot_qemu", side_effect=[failed, passed]) as boot:
            result = self.agent._boot_attempts(task, 2)
        self.assertEqual(boot.call_count, 2)
        self.assertEqual(result["passed_attempt"], 2)
        self.assertEqual(result["attempt_count"], 2)
        self.assertEqual(len(result["attempts"]), 2)
        self.assertEqual(result["attempts"][0]["attempt"], 1)
        self.assertEqual(result["attempts"][1]["attempt"], 2)
        self.assertEqual(len(result["all_findings"]), 1)
        self.assertTrue(any(f.title == "Boot recovered on retry" for f in task.findings))
        self.assertEqual(result["recovery_finding"]["title"], "Boot recovered on retry")

    def test_all_attempts_fail_and_are_recorded(self):
        task = self._task()
        failed = boot_info(
            [Check("CROW boot", False, "boot failure")],
            [Finding("qa", "high", "Boot failure", "attempt failed")],
        )
        with patch.object(QAAgent, "_boot_qemu", side_effect=[failed, failed]) as boot:
            result = self.agent._boot_attempts(task, 2)
        self.assertEqual(boot.call_count, 2)
        self.assertIsNone(result["passed_attempt"])
        self.assertEqual(result["attempt_count"], 2)
        self.assertEqual(len(result["attempts"]), 2)
        self.assertEqual(len(result["all_findings"]), 2)
        self.assertFalse(any(f.title == "Boot recovered on retry" for f in task.findings))

    def test_single_attempt_does_not_invent_recovery(self):
        task = self._task()
        passed = boot_info([Check("CROW boot", True, "ok")])
        with patch.object(QAAgent, "_boot_qemu", side_effect=[passed]) as boot:
            result = self.agent._boot_attempts(task, 1)
        self.assertEqual(boot.call_count, 1)
        self.assertEqual(result["passed_attempt"], 1)
        self.assertEqual(result["attempt_count"], 1)
        self.assertFalse(any(f.title == "Boot recovered on retry" for f in task.findings))


if __name__ == "__main__":
    unittest.main()