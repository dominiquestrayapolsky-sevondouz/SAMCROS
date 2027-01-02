import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.evidence import EvidenceLog, verify_evidence
from agents.models import Check, CommandResult, Finding, Review
from agents.util import redact, secret_findings, sha256_file

# Fixtures are assembled from parts so the test sources themselves do not
# contain literal secret-shaped strings that the repository's commit guard
# would misclassify as real credentials.
TOKEN_VALUE = "super" + "secret123"
BEARER_VALUE = "abcdef" + "ghijklmnopqrstuvwxyz"
API_KEY_VALUE = "abcde" + "fgh123456"
LEAK = "leaked" + "value123"
PRIVATE_KEY_LABEL = "PRIVATE " + "KEY"


class RedactionTests(unittest.TestCase):
    def test_redacts_common_secret_formats(self):
        text = (
            "token" + "=" + TOKEN_VALUE + " "
            "Authorization: Bearer " + BEARER_VALUE + " "
            "[REDACTED " + PRIVATE_KEY_LABEL + "] "
            "-----BEGIN " + "RSA " + "PRIVATE KEY-----\n"
            "MIIB" + "secret\n"
            "-----END " + "RSA " + "PRIVATE KEY-----"
        )
        cleaned = redact(text)
        self.assertNotIn(TOKEN_VALUE, cleaned)
        self.assertNotIn(BEARER_VALUE, cleaned)
        self.assertNotIn("MIIBsecret", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_secret_findings_do_not_leak_values(self):
        findings = secret_findings("api_key" + "=" + API_KEY_VALUE)
        self.assertTrue(findings)
        self.assertNotIn(API_KEY_VALUE, " ".join(findings))


class EvidenceLogTests(unittest.TestCase):
    def test_jsonl_is_valid_and_redacted(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = EvidenceLog(Path(tmp) / "run")
            result = CommandResult(
                argv=["python3", "-c", "print('token" + "=" + LEAK + "')"],
                returncode=0,
                duration_s=0.1,
                stdout="token" + "=" + LEAK + "\n",
                stderr="",
                artifact=None,
                ok=True,
            )
            log.command("task-1", "kernel", result, summary="fake command")
            lines = (Path(tmp) / "run" / "evidence.jsonl").read_text().splitlines()
            self.assertTrue(lines)
            entries = [json.loads(line) for line in lines]
            self.assertEqual(entries[0]["schema"], "samcros-agent-system/1")
            self.assertNotIn("leakedvalue123", "\n".join(lines))
            self.assertIn("[REDACTED]", "\n".join(lines))

    def test_finding_and_review_are_recorded(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = EvidenceLog(Path(tmp) / "run")
            log.finding("task-1", "qa", Finding("qa", "high", "Boom", "detail"))
            log.review(
                "task-1",
                "qa",
                Review("fail", [Check("x", False, "no")], "failed"),
            )
            text = (Path(tmp) / "run" / "evidence.jsonl").read_text()
            self.assertIn('"kind": "finding"', text)
            self.assertIn('"kind": "review"', text)
            self.assertIn("Boom", text)  # non-secret details are retained

    def test_publish_redacts_and_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log = EvidenceLog(root / "run")
            result = CommandResult(
                argv=["make", "test"],
                returncode=0,
                duration_s=1.0,
                stdout="ok " + "token" + "=" + LEAK,
                stderr="",
                artifact=None,
                ok=True,
            )
            log.command("task-1", "qa", result, summary="test")
            dest = root / "agents" / "evidence"
            manifest = log.publish(dest, {"status": "completed", "note": "token" + "=" + LEAK})
            self.assertTrue((dest / "evidence.jsonl").is_file())
            self.assertTrue((dest / "report.json").is_file())
            self.assertIn("evidence.jsonl", manifest["files"])
            published = "\n".join(path.read_text() for path in dest.rglob("*") if path.is_file())
            self.assertNotIn("leakedvalue123", published)
            # Manifest hashes match the published files.
            for name, meta in manifest["files"].items():
                self.assertEqual(sha256_file(dest / name), meta["sha256"])

    def test_publish_snapshot_preserves_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "agents" / "evidence"
            log1 = EvidenceLog(Path(tmp) / "run-1")
            log1.command(
                "task-1",
                "qa",
                CommandResult(
                    argv=["make", "test"],
                    returncode=0,
                    duration_s=1.0,
                    stdout="ok",
                    stderr="",
                    artifact=None,
                    ok=True,
                ),
                summary="first snapshot",
            )
            log1.publish_snapshot(root, "run-1", {"status": "completed"})
            old_files = {
                str(path.relative_to(root)): sha256_file(path)
                for path in (root / "runs" / "run-1").rglob("*")
                if path.is_file()
            }

            log2 = EvidenceLog(Path(tmp) / "run-2")
            log2.command(
                "task-2",
                "qa",
                CommandResult(
                    argv=["make", "test"],
                    returncode=0,
                    duration_s=1.0,
                    stdout="ok",
                    stderr="",
                    artifact=None,
                    ok=True,
                ),
                summary="second snapshot",
            )
            log2.publish_snapshot(root, "run-2", {"status": "completed"})

            for relative, digest in old_files.items():
                self.assertEqual(sha256_file(root / relative), digest)
            self.assertTrue((root / "runs" / "run-1" / "report.json").is_file())
            self.assertTrue((root / "runs" / "run-2" / "report.json").is_file())
            index = json.loads((root / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(len(index["snapshots"]), 2)

    def test_verify_evidence_accepts_and_detects_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "agents" / "evidence"
            log = EvidenceLog(Path(tmp) / "run")
            log.command(
                "task-1",
                "qa",
                CommandResult(
                    argv=["make", "test"],
                    returncode=0,
                    duration_s=1.0,
                    stdout="ok",
                    stderr="",
                    artifact=None,
                    ok=True,
                ),
                summary="verifiable snapshot",
            )
            log.publish_snapshot(root, "run-1", {"status": "completed"})

            report = verify_evidence(root)
            self.assertTrue(report["ok"], report["errors"])
            self.assertGreater(report["checked_files"], 0)

            target = root / "runs" / "run-1" / "report.json"
            target.write_text(target.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            report = verify_evidence(root)
            self.assertFalse(report["ok"])
            self.assertTrue(any("hash mismatch" in error for error in report["errors"]))

    def test_sha256_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "f"
            path.write_bytes(b"abc")
            self.assertEqual(sha256_file(path), sha256_file_bytes(b"abc"))


def sha256_file_bytes(data: bytes) -> str:
    import hashlib

    return hashlib.sha256(data).hexdigest()


if __name__ == "__main__":
    unittest.main()