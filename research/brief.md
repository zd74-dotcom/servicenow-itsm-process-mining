# When should an incident lead check in?

**Log 60-minute reminders without sending them.** 22 of 47 resolved incidents with multiple posts had a public update gap over 30 minutes. A 45-minute timer would have logged 10 prompts, versus 2 at 60 minutes. The question here is public communication cadence. The [internal triage study](../reports/itsm_executive_report.md) measures a different process.

## What a timer would have done

I replayed 282 gaps across 63.16 incident-hours. A timer starts on each posted update, repeats until the next post and stops at the resolution message. A post exactly at the threshold wins the tie. The longest gap was 80.0 minutes.

| Interval | Flagged / all | Flagged / exposed | Long gaps | Prompts | Per 100 hours | Minutes over |
|---|---:|---:|---:|---:|---:|---:|
| 30 min | 22 / 47 | 22 / 39 | 49 | 51 | 80.8 | 495.8 |
| 45 min | 7 / 47 | 7 / 28 | 10 | 10 | 15.8 | 103.0 |
| 60 min | 2 / 47 | 2 / 21 | 2 | 2 | 3.2 | 33.5 |

**Exposure matters.** An incident is exposed only if its first-to-last reporting span exceeds the interval. Long incidents have more chances to trigger. “Minutes over” sums only the excess part of each gap. It measures observed silence and provides no estimate of minutes saved.

## Does the decision survive a time split?

I split incidents by resolution time at 2026-11-19T16:37:00.866Z. The earlier group contains 23 incidents, the later group 24. Both rate columns count simulated prompts per 100 incident-hours. The last two columns compare the two timestamp fields over the full sample. 1 eligible posts have different displayed and creation times.

| Interval | Earlier rate | Later rate | Display-time prompts | Creation-time prompts |
|---|---:|---:|---:|---:|
| 30 min | 71.6 | 90.3 | 51 | 51 |
| 45 min | 9.3 | 22.6 | 10 | 10 |
| 60 min | 0.0 | 6.4 | 2 | 2 |

**Decision rule.** Pick the shortest interval with at most 20 prompts per 100 incident-hours overall and in both halves. This is a proposed workload budget. The higher half at 45 minutes reaches 22.6. Raising the cap to 25 would select 45 minutes. The split is a sensitivity check within a small convenience sample.

## Could one case change the choice?

I removed one incident at a time, holding the original split fixed. The interval stayed the same in **46 of 47** valid replays. The later 45-minute rate ranged from 14.9 to 26.3 per 100 hours. 0 omissions left a group with no exposure.

These replays share most incidents. They measure sensitivity to individual observations and cannot estimate a success probability. Confirm the workload on newly resolved incidents before tightening the timer.

## Prospective test

1. **Incident communications lead.** Record when the 60-minute reminder would have fired without sending a page. Record timestamps and ownership only. Keep urgent escalation and customer commitments unchanged.
2. **Operations analyst.** Over the next 30 eligible incidents, compare prompts per 100 observed hours and the fraction judged useful by owners. Pause if the workload cap is exceeded. Require at least 10 reviewed prompts and a majority rated useful before considering a live test. If too few prompts occur, extend observation.
3. **Before rollout.** Randomize eligible incidents to usual communication or an advisory reminder. Compare minutes beyond the agreed cadence per incident-hour and time to resolution. Stop on any reminder-related missed escalation. An interval is useful only if silence falls without slowing resolution.

## Scope and limitations

The [GitHub Status API](https://www.githubstatus.com/api) supplies a rolling [incident feed](https://www.githubstatus.com/api/v2/incidents.json). The sample covers 2026-11-02 through 2026-12-31 UTC. Of 50 records, 0 were unresolved and 3 resolved with one post. I excluded both groups. Public post times omit detection, private work and later postmortems. Incident-hours can overlap in clock time. These data cannot measure internal user wait, set a ServiceNow priority or establish that a reminder would improve resolution.

## Evidence and version history

This snapshot is the baseline for the next review.

[Source snapshot](snapshots/00001-2027-01-01-edab706c9961.json) · [Calculated results](results.json) · [Interactive analysis](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/dashboard/research.html) · [Refresh protocol](README.md)

Retrieved 2027-01-01 UTC. Snapshot 1 has 50 new keys, 0 revisions and 0 keys outside the current window. Each run analyzes the latest validated window once.
