"""The read-only pre-merge check must fail closed on missing or stale GitHub evidence."""
import unittest
from unittest.mock import Mock

from research import ci


class CITests(unittest.TestCase):
    def setUp(self):
        self.base, self.head = "a"*40, "b"*40
        repo = {"full_name": ci.REPOSITORY}
        branch = "research/example"
        passed = dict(status="completed", conclusion="success")
        self.pr = dict(number=8, state="open", merged=False, draft=False, mergeable=True,
                       mergeable_state="clean", base=dict(ref="main", sha=self.base, repo=repo),
                       head=dict(ref=branch, sha=self.head, repo=repo))
        self.run = dict(id=32, run_attempt=2, event="pull_request", path=ci.WORKFLOW,
                        head_sha=self.head, head_branch=branch, repository=repo, head_repository=repo,
                        pull_requests=[dict(number=8, head=dict(sha=self.head), base=dict(sha=self.base))],
                        **passed)
        self.job = dict(run_id=32, run_attempt=2, name="verify", head_sha=self.head,
                        steps=[dict(name=name, **passed) for name in ci.REQUIRED_STEPS], **passed)
        self.main = {"commit": {"sha": self.base}}
        self.runs = dict(total_count=1, workflow_runs=[self.run])
        self.jobs = dict(total_count=1, jobs=[self.job])

    def check(self):
        get = Mock(side_effect=[self.runs, self.jobs, self.pr, self.main])
        return ci.verify(8, self.base, self.head, get)

    def test_receipt_points_to_the_successful_attempt(self):
        result = self.check()
        self.assertEqual((result["pr"], result["run_id"], result["attempt"]), (8, 32, 2))
        self.assertEqual(result["head_sha"], self.head)

    def test_failure_pending_skipped_or_wrong_ci_cannot_pass(self):
        cases = [
            (self.runs, "total_count", 2), (self.run, "event", "push"),
            (self.run, "path", ".github/workflows/unrelated.yml"),
            (self.run, "status", "in_progress"), (self.run, "conclusion", "failure"),
            (self.run, "head_sha", self.base), (self.run, "pull_requests", []),
            (self.run["pull_requests"][0], "number", 42),
            (self.job, "run_attempt", 1), (self.job, "conclusion", "cancelled"),
            (self.job, "steps", []), (self.job["steps"][0], "conclusion", "skipped"),
        ]
        self.reject(cases)

    def test_fork_draft_conflict_or_drift_cannot_pass(self):
        self.reject([
            (self.pr["head"], "repo", {"full_name": "fork/example"}),
            (self.pr["head"], "sha", "c"*40), (self.pr["base"], "ref", "gh-pages"),
            (self.pr, "draft", True), (self.pr, "state", "closed"),
            (self.pr, "mergeable", None), (self.pr, "mergeable_state", "blocked"),
            (self.main["commit"], "sha", "d"*40),
        ])

    def reject(self, cases):
        for obj, key, invalid in cases:
            with self.subTest(key=key, value=invalid):
                original, obj[key] = obj[key], invalid
                try:
                    with self.assertRaises(ValueError):
                        self.check()
                finally:
                    obj[key] = original
