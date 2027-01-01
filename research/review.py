"""Produce one refresh receipt and inspect a proposed data commit from trusted HEAD."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import subprocess

from . import archive, study

ROOT = archive.HERE.parent
PERIOD = "created"
SNAPSHOT = re.compile(r"research/snapshots/\d{5}-\d{4}-\d{2}-\d{2}-[0-9a-f]{12}\.json")


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], cwd=ROOT)


def clean_base():
    if git("status", "--porcelain", "-z"):
        raise ValueError("Start with a clean checkout. Save the receipt outside this repository.")
    return git("rev-parse", "HEAD").decode().strip()


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def metrics(report):
    return {
        "eligible_incidents": report["analyzed"],
        "budget_per_100_hours": report["budget"],
        "interval_minutes": {clock: study.choose(groups, report["budget"])
                             for clock, groups in report["windows"].items()},
        "later_prompts_per_100_hours": {
            clock: {str(r["minutes"]): r["rate"] for r in groups["later"]}
            for clock, groups in report["windows"].items()
        },
    }


def describe(entry):
    rows = entry["rows"]
    analysis = study.analyze(rows)
    return {
        "snapshot": entry["name"], "sha256": entry["sha256"], "observations": len(rows),
        "first": min(r[PERIOD] for r in rows), "last": max(r[PERIOD] for r in rows),
        "metrics": metrics(analysis),
        "headline": analysis["headline"], "decision": analysis["decision"],
    }


def receipt(base, before, after, sources, checked_utc):
    """The delta is for this check, even when the published report had a prior delta."""
    unchanged = before["sha256"] == after["sha256"]
    delta = archive.changes([before, after])
    old = describe(before)
    latest = old if unchanged else describe(after)
    return {
        "schema": 1, "checked_utc": checked_utc, "base_sha": base,
        "outcome": "unchanged" if unchanged else "changed",
        "before": old, "after": latest, "sources": sources,
        "delta": {k: delta[k] for k in ("added", "revised", "left_window", "overlap")},
        "decision_changed": latest["decision"] != old["decision"],
        "change": ("No change in validated observations." if unchanged else
                   study.change(before["rows"], after["rows"])),
    }


def tree(commit):
    entries = {}
    for record in git("ls-tree", "-rz", commit).split(b"\0"):
        if record:
            meta, name = record.split(b"\t", 1)
            entries[name.decode()] = meta.decode().split()
    return entries


def read_blob(entries, path, limit):
    mode, kind, oid = entries[path]
    if mode != "100644" or kind != "blob" or int(git("cat-file", "-s", oid)) > limit:
        raise ValueError(f"Unexpected file type or size for {path}")
    return git("cat-file", "blob", oid)


def verify_update(candidate, record, render):
    """Read Git objects only. Never import, run or check out code from the proposal."""
    base = clean_base()
    if record.get("outcome") != "changed" or record.get("base_sha") != base:
        raise ValueError("Expected a changed receipt for the checked-out base")
    if not re.fullmatch("[0-9a-f]{40}", candidate):
        raise ValueError("Use a full GitHub commit SHA")
    if git("rev-list", "--parents", "-1", candidate).decode().split() != [candidate, base]:
        raise ValueError("Expected exactly one new commit on the checked-out base")

    old, new = tree(base), tree(candidate)
    added = new.keys() - old.keys()
    if len(added) != 1 or not SNAPSHOT.fullmatch(next(iter(added))):
        raise ValueError("Expected one new snapshot and no other additions")
    path, = added
    raw = read_blob(new, path, 4_000_000)
    history = archive.read_history()
    entry = archive.checked_entry(history, path.split("/")[-1], raw)
    stamp = datetime.strptime(record["checked_utc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    if stamp.date() < entry["date"] or stamp > datetime.now(timezone.utc):
        raise ValueError("Unexpected refresh time")
    expected = receipt(base, history[-1], entry, json.loads(raw)["sources"], record["checked_utc"])
    if archive.encode(record) != archive.encode(expected):
        raise ValueError("Proposal differs from the original refresh receipt")
    if not expected["delta"]["overlap"]:
        raise ValueError("No shared observations. Review the gap before publishing.")

    # The renderer uses the trusted README, so even edits outside the generated
    # section are detected. The candidate may leave an identical output untouched.
    outputs = {p.relative_to(ROOT).as_posix(): v.encode()
               for p, v in render([*history, entry]).items()}
    if old.keys() - new.keys() or any(old[p] != new[p] for p in old.keys() - outputs.keys()):
        raise ValueError("Unexpected edits outside the research outputs")
    for name, content in outputs.items():
        if read_blob(new, name, len(content)) != content:
            raise ValueError(f"Replay mismatch for {name}")
    return {"outcome": "verified", "base_sha": base, "head_sha": candidate,
            "snapshot_sha256": entry["sha256"],
            "receipt_sha256": archive.digest(archive.encode(record).encode())}
