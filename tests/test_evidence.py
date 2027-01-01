"""Regression tests for evidence integrity. No live network access."""
from copy import deepcopy
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research import archive, source


class EvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.history = archive.read_history()
        cls.entry = cls.history[-1]
        cls.rows = cls.entry["rows"]
        cls.latest = archive.SNAPSHOTS / cls.entry["name"]
        cls.urls = [s["url"] for s in json.loads(cls.latest.read_bytes())["sources"]]

    def validate(self, rows):
        source.validate(rows, self.entry["date"], self.urls)

    def test_incomplete_windows_and_duplicate_keys_fail(self):
        self.validate(self.rows)
        with self.assertRaises(ValueError):
            self.validate(self.rows[:-1])
        with self.assertRaises(ValueError):
            self.validate([self.rows[0], *self.rows[:-1]])

    def test_raw_content_cannot_be_silently_rewritten(self):
        with TemporaryDirectory() as tmp:
            first = archive.SNAPSHOTS / self.history[0]["name"]
            (Path(tmp) / first.name).write_bytes(first.read_bytes() + b" ")
            with self.assertRaisesRegex(ValueError, "changed snapshot"):
                archive.read_history(Path(tmp))

    def test_duplicate_refresh_makes_no_new_snapshot(self):
        def collect(get):
            for url in self.urls:
                get(url)
            return self.rows
        with patch.object(source, "collect", collect):
            self.assertIsNone(archive.acquire(self.history, lambda url: b"fixture"))

    def test_revisions_and_retirements_count_once(self):
        common = dict(self.entry, rows=[{"key": "a"}, {"key": "b"}])
        next_entry = dict(common, rows=[{"key": "a", "value": 3}, {"key": "c"}])
        c = archive.changes([common, next_entry])
        self.assertEqual((c["added"], c["left_window"], c["revised"], c["overlap"]), (1, 1, 1, 1))

    def test_future_data_and_unapproved_sources_fail_closed(self):
        with self.assertRaises(ValueError):
            source.validate(self.rows, date(2000, 1, 1), self.urls)
        with self.assertRaises(ValueError):
            archive.download("https://example.org/other-data")

    def test_postmortem_keeps_the_observed_resolution_and_creates_no_new_gap(self):
        from research import study

        def event(state, at):
            return dict(status=state, display_at=at, created_at=at, body="not retained")

        start = event("investigating", "2026-05-01T10:00:00Z")
        end = event("resolved", "2026-05-01T10:46:00Z")
        review = event("postmortem", "2026-05-08T11:00:00Z")
        items = [dict(id=f"{i:012d}", impact="major", created_at=start["created_at"],
                      status="resolved", incident_updates=[end, start]) for i in range(50)]
        feed = dict(page=dict(id="kctbh9vrtdwd"), incidents=items)

        def collect():
            return source.collect(lambda url: json.dumps(feed))

        before = collect()
        items[0].update(status="postmortem", incident_updates=[review, end, start])
        after = collect()
        self.validate(after)
        self.assertEqual(after, before)
        self.assertEqual(study.gaps(after[0]), [46 * 60_000])
        self.assertNotIn("not retained", str(after))
        items[0]["incident_updates"] = [review, start]
        with self.assertRaisesRegex(ValueError, "final resolution"):
            self.validate(collect())

    def test_snapshot_rejects_fields_outside_the_timing_contract(self):
        for at_incident in (True, False):
            rows = deepcopy(self.rows)
            row = next(r for r in rows if r["updates"])
            record = row if at_incident else row["updates"][0]
            record["body"] = "unexpected"
            with self.assertRaises(ValueError):
                self.validate(rows)

    def test_minimization_timezone_and_resolution(self):
        t = "2026-06-02T01:15:00+02:00"
        event = dict(status="resolved", display_at=t, created_at=t, body="omit text")
        post = dict(event, status="postmortem")
        item = dict(id="aaaaaaaaaaaa", impact="minor", status="resolved",
                    created_at=t, incident_updates=[post, event])
        fixture = dict(page=dict(id="kctbh9vrtdwd"), incidents=[item])
        [row] = source.collect(lambda url: json.dumps(fixture))
        self.assertEqual(row["updates"], [dict(state="resolved", at="2026-06-01T23:15:00.000Z")])
        self.assertNotIn("omit text", str(row))
        with self.assertRaises(ValueError):
            source.utc(t[:19])
        rows = deepcopy(self.rows)
        rows[0].update(state="resolved", updates=[])
        with self.assertRaises(ValueError):
            self.validate(rows)
