"""Read the local evidence chain and acquire only the study's public endpoints."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path

from . import source

HERE = Path(__file__).resolve().parent
SNAPSHOTS = HERE / "snapshots"


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def download(url):
    """Leave TLS and certificate validation on. No credentials, redirects or user URLs."""
    if not source.allowed(url):
        raise ValueError(f"Unexpected endpoint {url}")
    limit = 4_000_000
    return subprocess.check_output([
        "curl", "-q", "--fail", "--silent", "--show-error", "--proto", "=https",
        "--max-filesize", str(limit), "--retry", "2", "--max-time", "150", url,
    ])


def read_history(folder=SNAPSHOTS):
    history = []
    for path in sorted(folder.glob("*.json")):
        history.append(checked_entry(history, path.name, path.read_bytes()))
    return history


def checked_entry(history, name, raw):
    """Validate one archived file or proposed Git blob against its predecessors."""
    sha = digest(raw)
    snapshot = json.loads(raw)
    stamp = date.fromisoformat(snapshot["retrieved_utc"])
    if snapshot["retrieved_utc"] != stamp.isoformat() or name != filename(len(history) + 1, stamp, sha):
        raise ValueError(f"Unexpected sequence or changed snapshot {name}")
    if (set(snapshot) != {"schema", "retrieved_utc", "sources", "observations", "parent_sha256"}
            or encode(snapshot).encode() != raw or type(snapshot["schema"]) is not int):
        raise ValueError("Expected a canonical snapshot")
    if snapshot["parent_sha256"] != (history[-1]["sha256"] if history else None):
        raise ValueError(f"Broken history before {name}")
    if stamp > datetime.now(timezone.utc).date() or (history and stamp < history[-1]["date"]):
        raise ValueError("Invalid UTC retrieval date")
    if snapshot["schema"] != 1 or not snapshot["sources"]:
        raise ValueError("Missing source metadata or unknown schema")
    for item in snapshot["sources"]:
        if (set(item) != {"url", "bytes", "sha256"} or type(item["bytes"]) is not int
                or not source.allowed(item["url"]) or item["bytes"] <= 0
                or not re.fullmatch("[0-9a-f]{64}", item["sha256"])):
            raise ValueError("Invalid source manifest")
    rows = snapshot["observations"]
    source.validate(rows, stamp, [s["url"] for s in snapshot["sources"]])
    if history:
        source.check_progress(history[-1]["rows"], rows)
        if rows == history[-1]["rows"]:
            raise ValueError("Do not append duplicate observations")
    return dict(date=stamp, sha256=sha, name=name, rows=rows)


def filename(seq, stamp, sha):
    return f"{seq:05d}-{stamp.isoformat()}-{sha[:12]}.json"


def acquire(history, fetch=None, *, manifest=None):
    if fetch is None:
        fetch = download
    sources = []

    def get(url):
        if not source.allowed(url):
            raise ValueError("Unknown public source")
        raw = fetch(url)
        if not raw:
            raise ValueError("Empty response from public source")
        sources.append(dict(url=url, bytes=len(raw), sha256=digest(raw)))
        return raw

    rows = source.collect(get)
    today = datetime.now(timezone.utc).date()
    source.validate(rows, today, [s["url"] for s in sources])
    if manifest is not None:
        manifest.extend(sources)
    if history:
        previous = history[-1]
        source.check_progress(previous["rows"], rows)
        if rows == previous["rows"]:
            return None
    payload = dict(schema=1, retrieved_utc=today.isoformat(), sources=sources, observations=rows,
                   parent_sha256=history[-1]["sha256"] if history else None)
    raw = encode(payload).encode()
    sha = digest(raw)
    entry = dict(date=today, name=filename(len(history) + 1, today, sha), rows=rows, sha256=sha)
    return entry, raw


def changes(history):
    """Compare adjacent vintages by stable key. Overlapping rows never add to sample size."""
    current = history[-1]
    new = {row["key"]: row for row in current["rows"]}
    old = {row["key"]: row for row in history[-2]["rows"]} if len(history) > 1 else {}
    return {
        "snapshot": current["name"], "sha256": current["sha256"],
        "retrieved_utc": current["date"].isoformat(), "vintages": len(history),
        "added": len(new.keys() - old.keys()), "left_window": len(old.keys() - new.keys()),
        "revised": sum(old[k] != new[k] for k in old.keys() & new.keys()),
        "overlap": len(old.keys() & new.keys()),
    }
