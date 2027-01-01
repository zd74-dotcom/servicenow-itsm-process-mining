"""Refresh on a research branch, rebuild offline, or check committed artifacts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import NamedTemporaryFile

from . import archive, brief, review, study

HERE = archive.HERE
ROOT = HERE.parent
LIVE = "https://zd74-dotcom.github.io/servicenow-itsm-process-mining/dashboard/research.html"
START, END = "<!-- research:start -->", "<!-- research:end -->"


def guard_branch():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()
    branch = git("branch", "--show-current")
    if branch in ("", "main", "master", "gh-pages"):
        raise ValueError("Switch to a research branch from the latest main before refreshing")
    if git("status", "--porcelain", "--", "research", "README.md", "dashboard/research.html"):
        raise ValueError("Review or commit local research changes before refreshing")


def render(history):
    meta = archive.changes(history)
    report = study.analyze(history[-1]["rows"])
    report["evidence"] = meta
    report["change"] = (study.change(history[-2]["rows"], history[-1]["rows"]) if len(history) > 1
                        else "This snapshot is the baseline for the next review.")
    result = archive.encode(report)
    # Treat embedded values as JSON, including any future strings containing HTML.
    data = json.dumps(report, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).replace("<", "\\u003c")
    template = (HERE / "page.html").read_text(encoding="utf-8")
    if template.count("@@DATA@@") != 1:
        raise ValueError("Research view needs one data block")
    view = template.replace("@@DATA@@", data)
    note = brief.compose(report).strip() + f"""

## Evidence and version history

{report['change']}

[Source snapshot](snapshots/{meta['snapshot']}) · [Calculated results](results.json) · [Interactive analysis]({LIVE}) · [Refresh protocol](README.md)

Retrieved {meta['retrieved_utc']} UTC. Snapshot {meta['vintages']} has {meta['added']} new keys, {meta['revised']} revisions and {meta['left_window']} keys outside the current window. Each run analyzes the latest validated window once.
"""
    readme = ROOT / "README.md"
    text = readme.read_text(encoding="utf-8")
    if text.count(START) != 1 or text.count(END) != 1:
        raise ValueError("Missing README research section")
    summary = (f"\n## Which public update interval is worth testing?\n\n{report['headline']} **{report['decision']}**\n\n"
               f"[Explore the evidence]({LIVE}) · [Read the research note](research/brief.md) · "
               f"[Reproduce the analysis](research/README.md) · Retrieved {meta['retrieved_utc']}\n")
    updated = text.split(START)[0] + START + summary + END + text.split(END)[1]
    return {HERE / "results.json": result, HERE / "brief.md": note,
            ROOT / "dashboard" / "research.html": view, readme: updated}


def run(mode, *, as_json=False):
    if as_json and mode != "refresh":
        raise ValueError("Only refresh can issue an acquisition receipt")
    history = archive.read_history()
    candidate = None
    if mode == "refresh":
        guard_branch()
        manifest = []
        if as_json:
            base = review.clean_base()
            if not history:
                raise ValueError("A refresh receipt requires a published baseline")
            previous = history[-1]
            for path, content in render(history).items():
                if path.read_bytes() != content.encode():
                    raise ValueError(f"Stale base output {path.name}")
        candidate = archive.acquire(history, manifest=manifest)
        if as_json and review.clean_base() != base:
            raise ValueError("Branch changed while fetching data")
        if candidate:
            history.append(candidate[0])
        elif not as_json:
            print("No new observations. Keeping the last verified snapshot.")
    if not history:
        raise ValueError("No snapshots available. Start with a research branch and refresh.")
    artifacts = render(history)
    if as_json:
        record = review.receipt(base, previous, history[-1], manifest, review.utc_now())
    changed = {p: text for p, text in artifacts.items()
               if not p.is_file() or p.read_bytes() != text.encode()}
    if mode == "check" or (mode == "refresh" and not candidate):
        if changed:
            raise ValueError("Stale outputs. Review and rebuild " +
                             ", ".join(str(p.relative_to(ROOT)) for p in changed))
    else:
        if candidate:
            archive.SNAPSHOTS.mkdir(exist_ok=True)
            with (archive.SNAPSHOTS / candidate[0]["name"]).open("xb") as target:
                target.write(candidate[1])
        for path, content in changed.items():
            with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
                temp.write(content.encode())
            staged = Path(temp.name)
            staged.chmod(0o644)
            staged.replace(path)
    if as_json:
        print(archive.encode(record), end="")
        return
    print(f"{mode} OK · {history[-1]['name']} · {len(history[-1]['rows'])} observations")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="mode", required=True)
    commands.add_parser("check", help="Verify the published evidence offline")
    commands.add_parser("build", help="Render from the local evidence")
    refresh = commands.add_parser("refresh", help="Acquire the current public evidence")
    refresh.add_argument("--json", action="store_true", help="Print one audit receipt on stdout")
    verify = commands.add_parser("verify-update", help="Check one data commit from the trusted base")
    verify.add_argument("commit", help="Full SHA of the proposed commit")
    verify.add_argument("receipt", type=Path, help="Original JSON from the trusted refresh")
    args = cli.parse_args()
    if args.mode == "verify-update":
        raw = args.receipt.read_bytes()
        record = json.loads(raw)
        if raw != archive.encode(record).encode():
            raise ValueError("Expected the original, unedited JSON receipt")
        print(archive.encode(review.verify_update(args.commit, record, render)), end="")
    elif args.mode == "refresh" and args.json:
        try:
            run("refresh", as_json=True)
        except Exception as exc:
            # Do not include untrusted source bodies or raw error strings in a public receipt.
            print(archive.encode({"schema": 1, "outcome": "failed", "checked_utc": review.utc_now(),
                                  "error_type": type(exc).__name__}), end="")
            raise SystemExit(1) from None
    else:
        run(args.mode)


if __name__ == "__main__":
    main()
