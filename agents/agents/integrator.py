"""Integrator agent: review evidence and commit only allow-listed paths.

The integrator never merges, pushes, deploys, amends, or touches protected
branches. It refuses unrelated changes so user work is preserved.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from ..gitguard import PROTECTED_BRANCHES, normalize_repo_path
from ..models import Check, Evidence, Review
from ..util import secret_findings
from .base import Agent


class IntegratorAgent(Agent):
    name = "integrator"
    role = "Reviews QA evidence, writes changed-file/patch records, and commits an explicit allow-listed set on a feature branch."
    allowed_commands = ("git", "python3", "sha256sum")

    def run(self, task: Any, context: Any) -> AgentResult:
        input_data = task.input or {}
        apply_commit = bool(input_data.get("apply_commit", False))
        paths = [str(p) for p in (input_data.get("paths") or [])]
        qa_review = context.reviews.get("qa")
        checks: list[Check] = []

        if qa_review is None:
            checks.append(Check("QA review available", False, "No QA review was recorded; refusing to integrate"))
            qa_verdict = "missing"
        else:
            qa_verdict = qa_review.verdict
            checks.append(
                Check(
                    "QA review passed",
                    qa_verdict == "pass",
                    f"QA verdict: {qa_verdict} - {qa_review.summary}",
                )
            )

        branch = self.repo.branch()
        checks.append(
            Check(
                "Feature branch, not protected",
                branch not in PROTECTED_BRANCHES,
                f"current branch: {branch}",
            )
        )

        changed = self.repo.changed_files()
        outside = self._outside(changed, paths)
        checks.append(
            Check(
                "Changed files within allow-list",
                not outside,
                "all changed files are allow-listed" if not outside else "outside allow-list: " + ", ".join(outside),
            )
        )

        secret_hit = self._scan_secrets(changed)
        checks.append(
            Check(
                "No secrets in worktree or diff",
                not secret_hit,
                "no secret-like content detected" if not secret_hit else "secret-like content: " + "; ".join(secret_hit),
            )
        )

        evidence_path = self.run_dir / "evidence.jsonl"
        checks.append(
            Check(
                "Evidence recorded",
                evidence_path.is_file() and evidence_path.stat().st_size > 0,
                f"{evidence_path} ({evidence_path.stat().st_size if evidence_path.exists() else 0} bytes)",
            )
        )

        commit_info = task.input.get("_commit_info")
        commit_note = ""
        if apply_commit:
            if qa_verdict != "pass" or outside or secret_hit:
                commit_note = "Commit withheld: QA, allow-list, or secret gate did not pass."
            elif commit_info is None and not changed:
                commit_note = "Nothing to commit; there are no changed allow-listed files."
            elif commit_info is None:
                try:
                    commit_info = self.repo.git.commit_paths(
                        paths,
                        "feat(agents): add SAMCROS multi-agent development system",
                        allowed=paths,
                    )
                    if commit_info is None:
                        commit_note = "Nothing to commit; the allow-listed paths were already committed."
                    else:
                        task.input["_commit_info"] = commit_info
                        commit_note = f"Committed {commit_info['commit'][:12]} on {branch}."
                except Exception as exc:  # SafetyViolation and git failures
                    commit_note = f"Commit withheld: {exc}"
                    checks.append(Check("Commit executed", False, str(exc)))
            else:
                commit_note = f"Already committed in a previous attempt: {commit_info['commit'][:12]}"
        else:
            # Patch/report mode: preserve a diff and changed-file list without writing.
            patch_path = self.run_dir / "artifacts" / "integrator.patch"
            patch_path.parent.mkdir(parents=True, exist_ok=True)
            patch_path.write_text(self.repo.diff(), encoding="utf-8")
            files_path = self.run_dir / "artifacts" / "changed-files.txt"
            files_path.write_text("\n".join(changed) + ("\n" if changed else ""), encoding="utf-8")
            commit_note = f"No commit requested; {len(changed)} changed file(s) recorded."

        checks.append(
            Check(
                "Commit or explicit no-commit mode",
                (not apply_commit) or commit_info is not None or "Nothing to commit" in commit_note,
                commit_note,
            )
        )
        checks.append(
            Check(
                "No merge/push/deploy/amend",
                True,
                "The integrator only stages explicit paths and commits; merge/push/deploy/amend are forbidden by the git guard",
            )
        )

        failed = [check for check in checks if not check.passed]
        if failed:
            verdict = "fail"
            summary = f"{len(failed)} integrator check(s) failed: " + "; ".join(c.name for c in failed)
        else:
            verdict = "pass"
            summary = f"Integration review passed; {commit_note}"

        review = Review(verdict=verdict, checks=checks, summary=summary)
        self.log.review(task.id, self.name, review)
        entry = self.log.note(
            task.id,
            self.name,
            summary,
            verdict=verdict,
            commit=commit_info,
            changed_files=changed,
            outside_allow_list=outside,
            apply_commit=apply_commit,
            paths=paths,
        )
        task.evidence.append(
            Evidence(
                id=entry["id"],
                ts=entry["ts"],
                task_id=task.id,
                agent=self.name,
                kind="integrator",
                summary=summary,
                data={
                    "verdict": verdict,
                    "commit": commit_info,
                    "changed_files": changed,
                    "outside_allow_list": outside,
                    "apply_commit": apply_commit,
                },
            )
        )

        return self.result(
            task,
            "ok",  # the review verdict is the gate; a failed review is not an execution failure
            summary,
            data={
                "review": review.to_dict(),
                "commit": commit_info,
                "changed_files": changed,
                "outside_allow_list": outside,
                "apply_commit": apply_commit,
            },
        )

    def _outside(self, changed: Iterable[str], allowed: Iterable[str]) -> list[str]:
        allowed_set = [normalize_repo_path(p).rstrip("/") for p in allowed if str(p).strip()]
        outside = []
        for path in changed:
            path = normalize_repo_path(path)
            if not any(path == root or path.startswith(root + "/") for root in allowed_set):
                outside.append(path)
        return outside

    def _scan_secrets(self, changed: Iterable[str]) -> list[str]:
        hits: list[str] = []
        for path in changed:
            candidate = self.repo.root / str(path)
            if not candidate.is_file():
                continue
            try:
                text = candidate.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            hits.extend(secret_findings(text))
        hits.extend(secret_findings(self.repo.diff()))
        # De-duplicate while preserving stable labels.
        return list(dict.fromkeys(hits))