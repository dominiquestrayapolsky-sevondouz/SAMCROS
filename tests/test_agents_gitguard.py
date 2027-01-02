import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agents.gitguard import GitGuard, assert_safe_branch, assert_safe_git
from agents.errors import SafetyViolation
from agents_support import init_repo, make_feature_branch, run_git

# Assembled from parts so this test source does not contain a literal
# secret-shaped string that the repository commit guard would flag.
SECRET_VALUE = "abcdef" + "123456"
SECRET_TEXT = "token" + "=" + SECRET_VALUE


class GitGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.repo = init_repo(self.root)
        self.guard = GitGuard(self.root)

    def test_refuses_commit_on_main(self):
        (self.root / "f.txt").write_text("hello\n", encoding="utf-8")
        with self.assertRaises(SafetyViolation):
            self.guard.commit_paths(["f.txt"], "test commit", allowed=["f.txt"])

    def test_commits_only_allowlisted_paths_on_feature_branch(self):
        make_feature_branch(self.root, "feat/test")
        (self.root / "f.txt").write_text("one\n", encoding="utf-8")
        (self.root / "g.txt").write_text("two\n", encoding="utf-8")
        # Unrelated changes block a commit that cannot name them.
        with self.assertRaises(SafetyViolation):
            self.guard.commit_paths(["f.txt"], "partial", allowed=["f.txt"])
        info = self.guard.commit_paths(["f.txt", "g.txt"], "add test files", allowed=["f.txt", "g.txt"])
        self.assertIsNotNone(info)
        self.assertEqual(info["branch"], "feat/test")
        shown = run_git(self.root, "show", "--name-only", "--pretty=format:", "HEAD")
        self.assertIn("f.txt", shown)
        self.assertIn("g.txt", shown)
        self.assertNotIn("README.md", shown)

    def test_refuses_secret_in_worktree(self):
        make_feature_branch(self.root, "feat/secret")
        (self.root / "secret.txt").write_text(SECRET_TEXT + "\n", encoding="utf-8")
        before = self.guard.head()
        with self.assertRaises(SafetyViolation):
            self.guard.commit_paths(["secret.txt"], "add secret", allowed=["secret.txt"])
        self.assertEqual(self.guard.head(), before)

    def test_refuses_secret_in_commit_message(self):
        make_feature_branch(self.root, "feat/message")
        (self.root / "f.txt").write_text("clean\n", encoding="utf-8")
        with self.assertRaises(SafetyViolation):
            self.guard.commit_paths(["f.txt"], SECRET_TEXT, allowed=["f.txt"])

    def test_refuses_nothing_to_commit_as_success(self):
        make_feature_branch(self.root, "feat/clean")
        info = self.guard.commit_paths(["README.md"], "no-op", allowed=["README.md"])
        self.assertIsNone(info)

    def test_commits_dotfile_allowlisted_path(self):
        make_feature_branch(self.root, "feat/dotfile")
        (self.root / ".gitignore").write_text("build/\n", encoding="utf-8")
        info = self.guard.commit_paths([".gitignore"], "add gitignore", allowed=[".gitignore"])
        self.assertIsNotNone(info)
        self.assertIn(".gitignore", run_git(self.root, "show", "--name-only", "--pretty=format:", "HEAD"))

    def test_allows_generated_boot_log_whitespace_but_refuses_source(self):
        make_feature_branch(self.root, "feat/logs")
        # Track the evidence directory so git status reports the log file, not `agents/`.
        (self.root / "agents" / "evidence").mkdir(parents=True)
        (self.root / "agents" / "evidence" / ".keep").write_text("", encoding="utf-8")
        self.guard.commit_paths(
            ["agents/evidence/.keep"],
            "add evidence directory",
            allowed=["agents"],
        )
        log = self.root / "agents" / "evidence" / "runs" / "demo-test" / "artifacts" / "boot" / "qemu-crow-serial.log"
        log.parent.mkdir(parents=True)
        log.write_text("line with trailing   \nclean\n", encoding="utf-8")
        info = self.guard.commit_paths(
            [str(log.relative_to(self.root))],
            "add generated boot log",
            allowed=["agents"],
        )
        self.assertIsNotNone(info)
        (self.root / "bad.txt").write_text("bad   \n", encoding="utf-8")
        before = self.guard.head()
        with self.assertRaises(SafetyViolation):
            self.guard.commit_paths(["bad.txt"], "add bad whitespace", allowed=["bad.txt"])
        self.assertEqual(self.guard.head(), before)

    def test_destructive_git_is_blocked(self):
        for args in (
            ["push", "--force", "origin", "main"],
            ["merge", "--no-ff", "main"],
            ["reset", "--hard", "HEAD"],
            ["clean", "-fdx"],
            ["checkout", "--", "f.txt"],
            ["commit", "-a", "-m", "x"],
            ["add", "-A"],
        ):
            with self.assertRaises(SafetyViolation):
                assert_safe_git(args)

    def test_branch_guard(self):
        with self.assertRaises(SafetyViolation):
            assert_safe_branch("main")
        with self.assertRaises(SafetyViolation):
            assert_safe_branch("master")
        assert_safe_branch("feat/agent-system")


if __name__ == "__main__":
    unittest.main()