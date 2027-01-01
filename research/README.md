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

**Review target** · Every Friday at 14:17 UTC. The [review issue](https://github.com/zd74-dotcom/servicenow-itsm-process-mining/issues/3) tracks the next decision. Collection is manual. [GitHub Actions CI](../.github/workflows/ci.yml) runs on pull requests and pushes to main. The proposed schedule is not active.

Compare 45- and 60-minute reminder loads on both clocks and count newly eligible incidents separately. Stop for review if the windows have no common IDs.

Start from a clean, current main. Save the receipt outside the checkout so it stays independent of the proposed change. Git, curl and Python 3.12 are sufficient for the research commands.

```sh
git switch main
git pull --ff-only origin main
base=$(git rev-parse HEAD)
branch="research/incident-window-$(date -u +%Y%m%dT%H%M%SZ)"
git switch -c "$branch"
receipt=$(mktemp)
python -m research refresh --json > "$receipt"
cat "$receipt"
```

[The collector](source.py) accepts only the specified public endpoints. The receipt includes the UTC check time, Git base, response sizes and digests, coverage, before-and-after metrics, decisions and counts of new, revised and retired keys. It contains no raw response bodies. The [snapshot archive](snapshots/) preserves prior observations for replay.

| Outcome | Next step |
| --- | --- |
| `unchanged` | Log the check in the issue. Preserve the last evidence date and skip the commit and PR, even if response metadata changed. |
| `failed` or a nonzero exit | Stop. Record the failure and investigate the source or checkout. Keep the previous release and discard any partial output in the disposable checkout. |
| `changed` | Compare the decision, coverage and limitations with the prior review. Continue only after the checks below pass. |

Run the full project tests, inspect the diff and stage only the evidence and its four generated outputs. Some outputs can remain byte-identical. The [verifier](review.py) reads the proposed Git objects from the trusted base and recomputes the files. It checks one direct child commit, one new snapshot, the receipt, parent digest, previous history, file modes and the entire README. Do not take the receipt from the candidate branch.

```sh
python -m research check
git status --short
git diff -- README.md research/brief.md
git add -- research/snapshots research/results.json research/brief.md dashboard/research.html README.md
git diff --cached --check
git diff --cached --stat
git commit -m "Refresh incident communication evidence and review the decision"
head=$(git rev-parse HEAD)
git switch --detach "$base"
python -m research verify-update "$head" "$receipt"
```

If verification succeeds, return to the branch with `git switch "$branch"` and push with `git push -u origin HEAD`. A model change or correction to historical data needs a separate review.

## Merge and publish

1. Open a PR to `main`. Link the review issue and include the original receipt, what changed, limitations and next test. Distinguish observed evidence, modeled estimates and impact that still requires a pilot.
2. From trusted code, run `python -m research.ci PR_NUMBER "$base" "$head"` with the actual PR number. This read-only [GitHub check](ci.py) requires a clean PR from this repository, one tied CI run, the latest successful verify job and all expected tests. If GitHub is unavailable, ambiguous or still running, stop and check again. If either commit changes, repeat the review. Merge the checked head with a merge commit, then compare the merge parents and tree with the reviewed commits and link the CI run in the issue.
3. Publish the tested static files from the merged tree to the existing `gh-pages` branch using a regular commit. Preserve `.nojekyll`, `LICENSE`, the landing page, `dashboard/`. Confirm the [live study](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/dashboard/research.html) matches the merged file.
4. Record the decision and next review in Issues. If a release needs correction, publish a reviewed follow-up or revert through a new branch. Leave source evidence and revision history available.
