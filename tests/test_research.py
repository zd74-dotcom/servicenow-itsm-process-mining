"""Published research must replay exactly with no network access."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research import archive, source, study
from research.__main__ import guard_branch, run


class ResearchTests(unittest.TestCase):
    def test_published_artifacts_match_the_snapshot(self):
        with patch.object(archive, "download", side_effect=AssertionError("Offline only")):
            run("check")

    def test_refresh_requires_a_feature_branch(self):
        for name in ("main", "master", "gh-pages", ""):
            with patch("subprocess.check_output", return_value=name):
                with self.assertRaises(ValueError):
                    guard_branch()
        with patch("subprocess.check_output", side_effect=["research/test", " M README.md"]):
            with self.assertRaises(ValueError):
                guard_branch()

    def test_second_vintage_preserves_parent_and_detects_revision(self):
        first = archive.read_history()[0]
        r = json.loads((archive.SNAPSHOTS / first["name"]).read_bytes())
        rows = r["observations"]
        rows[0]["impact"] = "minor" if rows[0]["impact"] != "minor" else "major"

        def fake_collect(get):
            for item in r["sources"]:
                get(item["url"])
            return rows

        with patch.object(source, "collect", fake_collect):
            entry, raw = archive.acquire([first], fetch=lambda url: b"new feed")
        with TemporaryDirectory() as folder:
            tmp = Path(folder)
            (tmp / first["name"]).write_bytes((archive.SNAPSHOTS / first["name"]).read_bytes())
            (tmp / entry["name"]).write_bytes(raw)
            chain = archive.read_history(tmp)
            self.assertEqual(len(chain), 2)
            self.assertEqual(archive.changes(chain)["revised"], 1)
            self.assertEqual(json.loads(raw)["parent_sha256"], first["sha256"])
            self.assertEqual(archive.changes(chain)["added"], 0)
            self.assertTrue(study.change(first["rows"], chain[-1]["rows"]))

    def test_equality_suppresses_repeat_prompts_and_zeros(self):
        cut = 30 * 60_000
        cases = [(0, 0), (cut - 1, 0), (cut, 0), (cut + 1, 1), (2 * cut, 1), (2 * cut + 1, 2)]
        for gap, expected in cases:
            self.assertEqual(study.count_prompts(gap, 30), expected)
        with self.assertRaises(ValueError):
            study.count_prompts(-1, 30)
        with self.assertRaises(ValueError):
            study.count_prompts(1, 0)

    def test_incident_denominators_and_excess_minutes(self):
        data = [[90 * 60_000], [20 * 60_000, 20 * 60_000], [60_000]]
        r = study.replay(data, 30)
        self.assertEqual((r["flagged"], r["exposed"], r["gaps_over"], r["prompts"]), (1, 2, 1, 2))
        self.assertEqual(r["minutes_over"], 60)
        self.assertAlmostEqual(r["rate"], 200 * 60 / 131)
        self.assertIsNone(study.replay([[0]], 30)["rate"])

    def test_clock_sensitivity_and_open_incidents(self):
        t = "2026-01-01T"
        updates = [dict(at=t+"00:00:00Z"), dict(at=t+"00:31:00Z", created=t+"00:29:00Z")]
        row = dict(created=t+"00:00:00Z", updates=updates, state="resolved")
        r = study.analyze([dict(row,key="b"), dict(row,key="a"), dict(row,state="monitoring"),
                           dict(row,updates=updates[:1])])
        self.assertEqual((r["single"],r["open"],r["analyzed"]),(1,1,2))
        self.assertEqual(r["windows"]["display"]["all"][0]["prompts"], 2)
        self.assertEqual(r["windows"]["created"]["all"][0]["prompts"], 0)

    def test_workload_limit_must_hold_in_both_halves(self):
        def rates(*values):
            return [dict(rate=x) for x in values]
        windows = {"all": rates(50,16,5), "earlier": rates(40,9,2), "later": rates(60,23,8)}
        self.assertEqual(study.choose(windows, 20), 60)
        self.assertEqual(study.choose(windows, 23), 45)
        self.assertIsNone(study.choose(windows, 5))

    def test_leave_one_out_keeps_survivors_in_the_same_half(self):
        unit = 60_000
        windows = [[unit*n] for n in [35, 24, 57, 32, 50, 44]]
        actual = study.influence(windows,3)
        # Removing an early case cannot change the three late cases.
        rates = [study.replay(windows[3:],45)["rate"]]
        for j in range(3,6):
            rates.append(study.replay(windows[3:j]+windows[j+1:],45)["rate"])
        self.assertEqual(actual["trials"],6)
        self.assertEqual(actual["later_45_min"], min(rates))
        self.assertEqual(actual["later_45_max"], max(rates))
        self.assertEqual(study.influence([[unit],[unit]],1)["omissions_without_exposure"], 2)

    def test_baseline_prompt_decision_has_one_influential_case(self):
        report = study.analyze(archive.read_history()[0]["rows"])
        for clock in ("display", "created"):
            saved = report["influence"][clock]["20"]
            self.assertEqual((saved["trials"], saved["same_choice"]), (47,46))
            self.assertLess(saved["later_45_min"],20)
            self.assertGreater(saved["later_45_max"],20)
