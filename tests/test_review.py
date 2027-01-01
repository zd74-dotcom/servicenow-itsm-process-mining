"""Run the refresh CLI against offline feeds and real Git objects in a temporary repo."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from research import archive


# Only the public transport and normalized rows are fixtures. Reuse the real
# validation, rendering, commit inspection and command-line exit codes.
FEED = """
import json
import sys
from research import archive, source
from research.__main__ import main

def collect(get):
    for item in snapshot["sources"]:
        get(item["url"])
    if mode == "failure":
        raise ValueError("upstream message must stay private")
    rows = snapshot["observations"]
    if mode == "revision":
        rows[0]["impact"] = "minor" if rows[0]["impact"] != "minor" else "major"
    elif mode == "extra":
        rows[0]["extra"] = "unexpected content"
    return rows

mode = sys.argv.pop(1)
snapshot = json.loads(sorted(archive.SNAPSHOTS.glob("*.json"))[-1].read_bytes())
source.collect = collect
def download(url):
    if mode == "unavailable":
        raise OSError("private transport details")
    return b"fixture input"

archive.download = download
main()
"""


class ReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "study"
        self.record = self.repo.parent / "receipt.json"
        shutil.copytree(archive.HERE, self.repo / "research", ignore=shutil.ignore_patterns("__pycache__"))
        (self.repo / "dashboard").mkdir()
        for path in ("README.md", "dashboard/research.html"):
            shutil.copyfile(archive.HERE.parent / path, self.repo / path)
        self.git("init", "-q", "-b", "main")
        self.base = self.commit()
        self.git("switch", "-qc", "research/example")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
            cwd=self.repo, text=True).strip()

    def commit(self, *options):
        self.git("add", "-A")
        self.git("commit", "-qm", "offline fixture", *options)
        return self.git("rev-parse", "HEAD")

    def invoke(self, *args, success=True):
        proc = subprocess.run([sys.executable, "-B", *args], cwd=self.repo, capture_output=True, text=True)
        if success:
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        else:
            self.assertNotEqual(proc.returncode, 0, "The invalid operation succeeded")
        return proc.stdout

    def refresh(self, mode, success=True):
        output = self.invoke("-c", FEED, mode, "refresh", "--json", success=success)
        self.record.write_text(output, encoding="utf-8")
        return json.loads(output)

    def verify(self, head, success=True):
        self.git("switch", "-q", "main")
        return self.invoke("-m", "research", "verify-update", head, str(self.record), success=success)

    def test_raw_bytes_can_change_without_a_new_observation(self):
        r = self.refresh("same")
        self.assertEqual(r["outcome"], "unchanged")
        self.assertEqual(r["before"], r["after"])
        self.assertFalse(r["decision_changed"])
        self.assertEqual(r["delta"], {"added": 0, "revised": 0, "left_window": 0,
                                      "overlap": r["after"]["observations"]})
        self.assertTrue(r["sources"])
        self.assertTrue(r["after"]["metrics"])
        self.assertEqual(r["sources"][0]["sha256"], archive.digest(b"fixture input"))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.verify(self.base, success=False)

    def test_failure_does_not_publish_upstream_text_or_a_partial_snapshot(self):
        for mode in ("failure", "extra", "unavailable"):
            r = self.refresh(mode, success=False)
            self.assertEqual(r["outcome"], "failed")
            self.assertNotIn("upstream message", self.record.read_text())
            self.assertNotIn("private transport details", self.record.read_text())
            self.assertEqual(self.git("status", "--porcelain"), "")

    def test_protected_and_dirty_checkouts_do_not_refresh(self):
        self.git("switch", "-q", "main")
        self.assertEqual(self.refresh("revision", success=False)["outcome"], "failed")
        self.git("switch", "-q", "research/example")
        (self.repo / "own-notes.txt").write_text("preserve me")
        self.assertEqual(self.refresh("revision", success=False)["outcome"], "failed")
        self.assertEqual(self.git("status", "--porcelain"), "?? own-notes.txt")

    def test_revision_can_be_verified_from_an_untouched_base(self):
        r = self.refresh("revision")
        self.assertEqual((r["outcome"], r["base_sha"]), ("changed", self.base))
        self.assertEqual((r["delta"]["revised"], r["delta"]["added"]), (1, 0))
        self.assertNotEqual(r["before"]["sha256"], r["after"]["sha256"])
        self.invoke("-m", "research", "check")
        head = self.commit()
        result = json.loads(self.verify(head))
        self.assertEqual(result["outcome"], "verified")
        self.assertEqual(result["head_sha"], head)
        self.assertEqual(result["snapshot_sha256"], r["after"]["sha256"])
        self.assertEqual(result["receipt_sha256"], archive.digest(self.record.read_bytes()))
        self.assertEqual(self.git("rev-parse", "HEAD"), self.base)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_stale_base_changed_receipt_or_mutable_branch_name_fails(self):
        r = self.refresh("revision")
        head = self.commit()
        self.verify("research/example", success=False)
        original = self.record.read_bytes()
        for key, value in [("base_sha", "0"*40), ("sources", []), ("outcome", "unchanged"),
                           ("checked_utc", "2000-01-01T00:00:00Z")]:
            self.record.write_text(archive.encode(dict(r, **{key: value})))
            self.verify(head, success=False)
        self.record.write_bytes(original)
        self.git("switch", "-q", "research/example")
        self.verify(self.commit("--allow-empty"), success=False)

    def test_edits_to_the_model_history_and_published_outputs_are_rejected(self):
        r = self.refresh("revision")
        head = self.commit()
        paths = ["research/study.py", "research/snapshots/" + r["before"]["snapshot"],
                 "README.md", "dashboard/research.html", "research/brief.md", "research/results.json"]
        for i, path in enumerate(paths):
            with self.subTest(path=path):
                self.git("switch", "-qc", f"change-{i}", head)
                with (self.repo / path).open("ab") as f:
                    f.write(b"\n")
                self.verify(self.commit("--amend"), success=False)

    def test_additions_deletions_and_file_mode_changes_are_rejected(self):
        self.refresh("revision")
        head = self.commit()
        for action in ("add", "delete", "executable"):
            with self.subTest(action=action):
                self.git("switch", "-qc", action, head)
                if action == "add":
                    (self.repo / "unexpected.txt").write_text("unrelated")
                elif action == "delete":
                    (self.repo / "research/brief.md").unlink()
                else:
                    (self.repo / "research/brief.md").chmod(0o755)
                self.verify(self.commit("--amend"), success=False)
