# Incident update research

[Current decision](brief.md) · [Results](results.json) · [Study code](study.py) · [Open work](https://github.com/zd74-dotcom/servicenow-itsm-process-mining/issues) · [Merged changes](https://github.com/zd74-dotcom/servicenow-itsm-process-mining/pulls?q=is%3Apr+is%3Amerged)

## Review cadence and evidence

**Weekly** • Review the [GitHub Status rolling feed](https://www.githubstatus.com/api) while it still overlaps the prior capture. [First follow-up](https://github.com/zd74-dotcom/servicenow-itsm-process-mining/issues/3).

- Fetch the 50 most recent incidents. Keep incident ID, impact, state, and UTC times for creation and updates. Exclude postmortem text and all message content. Use displayed times, then compare creation times.
- If a postmortem replaces the incident’s status, keep the original resolution as the end of the timeline. A later review alone leaves the observations unchanged. Stop for review if the resolution post is missing.
- Treat only resolved incidents with multiple updates as measurable. During refresh, identify newly eligible cases including open cases that resolved. Overlapping windows share incidents. Never add their sample sizes.
- Review unresolved cases, single updates, revisions, missing overlap and differences in duration mix. A source discontinuity requires investigation before making a trend claim.
- Track prompts per 100 incident-hours and owner-rated usefulness. A service lead would need actual communication outcomes and escalation guardrails before sending reminders.
- Keep the resolution-time split fixed during single-incident omissions. Inspect changes in the selected interval and keep the weekly source comparison separate from this within-window check.

## Reproduce the published decision

From the repository root, use Python 3.12. The research check needs no API key, network or raw downloads. It checks the snapshot chain, revalidates observations and compares the result, note, dashboard and README with their stored versions.

```sh
python -m research check
```

Use `python -m research build` to render again after editing the model or the [page template](page.html). Rebuild the original project and run its full tests with the [project instructions](../README.md). Existing pull request CI runs the evidence tests after the rebuild and exercises the interactive view offline at four widths.

## Make the next update

Start with the issue for the next release. State the decision, evidence date, fixed assumptions, outcome measure and what would cause the recommendation to change. Source acquisition is manual. Only `refresh` fetches a new public research snapshot.

```sh
git switch main
git pull --ff-only origin main
git switch -c "research/incident-window-$(date -u +%Y%m%d)"
python -m research refresh
python -m research check
git status --short
git diff -- README.md research/brief.md
```

The refresh requires Git, curl and a clean research branch. The [collector](source.py) accepts specified public endpoints. A changed window creates a new numbered [snapshot](snapshots/) with the UTC retrieval date, response byte counts, response SHA-256 digests and parent snapshot digest. The filename includes the normalized snapshot digest. Live sources may revise their contents. The saved observations allow replay after a revision. A digest records integrity, while the URLs establish provenance.

**No change.** Record the UTC check and unchanged coverage in the issue. Leave the evidence and published date alone. If a source check fails, retain the last verified release and investigate upstream changes before editing validation rules.

**New evidence.** Review every new, revised and retired key. The note compares the last two snapshots with the current analysis method. For the exact historical decision, open the original merge commit. Never overwrite an earlier snapshot. Run the project tests, then stage only reviewed outputs.

```sh
git add research/snapshots research/results.json research/brief.md dashboard/research.html README.md
git diff --cached --check
git diff --cached --stat
git commit -m "Refresh incident evidence and review the decision"
git push -u origin HEAD
```

## Merge and publish

1. Open a pull request to `main` and link the issue. Record the source period, changes, before-and-after metrics, caveats and next test. Separate observed results, simulated scenarios and outcomes still awaiting a pilot.
2. Check the exact head commit, passing CI and current base. Resolve any drift on the branch, rerun the checks and merge with a merge commit. Preserve the evidence commit, review and CI run. Avoid direct changes to `main` and force pushes.
3. Publish the tested static files from the merged tree to the existing `gh-pages` branch using a regular commit. Preserve `.nojekyll`, `LICENSE`, the landing page, `dashboard/`. Confirm the [live study](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/dashboard/research.html) matches the merged file.
4. Record the decision and next review in Issues. If a release needs correction, publish a reviewed follow-up or revert through a new branch. Leave source evidence and revision history available.
