# Two decisions for the service desk

I reconstructed **23,362 resolved incidents** from 141,712 audit events. Waiting for users accounted for **29.18%** of resolution hours across 5,417 incidents with positive user wait. Of 678 incidents ultimately marked urgent, **250 began at a lower priority**. I recommend testing reminders and urgent paging separately.

[Open the dashboard](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/) · [Run the pilots](pilot_plan.md) · [Inspect the replay](triage_replay.json)

![Current incident workflow](figures/01_swimlane_process_map.png)

Lane counts include every incident that visited a lane, including visits with zero measured time. The time analysis below counts only positive hours in valid resolution windows.

## Why the trigger matters

**Intake** +0.00h → **First handoff** +1.18h → **User wait** +28.90h → **First P1/P2** +287.78h → **Resolution** +320.08h

This anonymized example was selected near the median duration of later escalations with a handoff and positive user wait. Hours run from opening. The first priority signal arrived after the first handoff and user request in this case. Paging at intake would require knowledge of a later update.

## 1. Send one reminder only to tickets still waiting

Among 22,594 incidents with no P1/P2 event, 3,785 incidents had 3,902 user waits extending past 24 hours. Only the remaining 1,053,914.9 hours qualify. The clock starts at the first visible user-wait event or opening, whichever is later. A state change resets the clock. Repeated updates during the same wait do not.

A hypothetical 40% reduction in that eligible tail equals 421,566.0 fewer elapsed incident hours across this historical cohort. Long waits dominate the total. Even if applied to all priorities, the reminder-only scenario moves the mean by 10.59% and the median by 0.00%. Measure reply times and unwanted closures in a trial before expanding.

## 2. Start the urgent clock when urgency becomes visible

768 incidents were ever labeled P1/P2. Of the 678 with a final urgent label, 428 were urgent at intake and 250 escalated later. Live paging would respond to the first urgent event regardless of the final label.

The retrospective comparison uses final priority for every row. A crossing requires a recorded breach flag, observed elapsed time above the assumed deadline, and modeled time at or below it. 503 tickets meet the first two conditions. The **4h P1 and 12h P2 deadlines are proxies**. No SLA contract or intervention results are available.

| Successive sensitivity checks | Urgent at intake | Later escalation | Total crossings |
|---|---:|---:|---:|
| Overlapping pools | 62 | 39 | 101 |
| Remove double counting | 54 | 31 | 85 |
| Wait for first P1/P2 | 53 | 24 | 77 |
| Restrict routing to observed waits | 51 | 24 | 75 |

Every row preserves at least first-pass Active time and assumes 85% less New time and 80% less routing time.

1. The first row deliberately double counts New time before the final recorded group. It reproduces a flawed comparison for audit purposes.
2. The next row removes New and first-pass Active intervals from the routing pool.
3. The third row also excludes time before the first logged P1/P2 update.
4. The last row additionally limits routing to problem or evidence waits with a known group, evidence of transfer and a positive counter, before reaching the final group. It excludes user, vendor, administrative and rework time.

The narrowest case produces **75 modeled crossings**. The use of the eventual group makes the routing calculation retrospective. Never use it as a live routing rule.

## What the timestamps support

Of 24,918 incidents, 1,556 lacked resolution timestamps. The elapsed-time analysis retains 39 zero-duration incidents. The first audited state is carried back to opening. Later intervals are clipped to the resolution window, excluding the median 120.55 hours from resolution to closure.

| Recorded time | Incidents with positive hours | Mean hours per valid incident | Share of all hours |
|---|---:|---:|---:|
| Active (First-Pass) | 14,680 | 59.20 | 33.23% |
| New (Intake Queue) | 16,367 | 46.49 | 26.09% |
| Awaiting User Info | 5,417 | 52.00 | 29.18% |
| Awaiting Vendor | 253 | 11.49 | 6.45% |
| Awaiting Problem/Evidence | 260 | 4.50 | 2.53% |
| Rework | 273 | 2.13 | 1.20% |
| Administrative / unknown | 829 | 2.36 | 1.33% |

First-pass time requires a recorded `Active` state before the first resolution. Subsequent operational states count as rework. Administrative or unknown time includes 3,548.0 hours in `Closed`, 51,503.0 hours in `Resolved`, 144.2 hours in `Unknown/System`. All seven categories reconcile within 0.0001 hours on 100.00% of valid incidents. 0 incidents have positive first-pass time without an Active event. Rounded displayed shares may differ slightly from 100%.

**Reassignment and transfer answer different questions.** 11,359 incidents (48.62%) have a positive reassignment counter. 9,571 (40.97%) show at least two distinct known assignment groups. 3,848 have at least one missing group identifier, including 372 with none recorded. Directed handoff pairs require different known groups on adjacent events. A positive counter alone cannot establish an unnecessary transfer.

![Seven recorded states](figures/02_nva_cycle_time_waterfall.png)

## Separate full-cohort sensitivity analysis

The following simulations apply to all 23,362 resolved incidents. They exclude the urgent paging replay. The base scenario assumes 40% less eligible user wait after hour 24, 25% less vendor wait, 35% less rework and 80% capture of eligible routing time above one reassignment. For an incident with count `n` and cap `c`, the routing fraction is `max(n − c, 0) / max(n, 1)` times capture. The routing pool uses only qualifying New and problem or evidence intervals. Each hour can enter only one pool.

| Scenario | Mean h | Median h | P90 h | Mean reduction | 95% interval |
|---|---:|---:|---:|---:|---:|
| Baseline (As-Is) | 178.17 | 22.10 | 381.55 | 0.00% | 0.00–0.00% |
| Routing review | 174.29 | 21.40 | 366.45 | 2.18% | 1.89–2.47% |
| User reminder after 24h | 159.30 | 22.10 | 343.53 | 10.59% | 9.98–11.20% |
| Vendor escalation | 175.30 | 22.08 | 381.07 | 1.61% | 1.34–1.89% |
| Rework review | 177.43 | 22.06 | 380.18 | 0.42% | 0.31–0.54% |
| Combined conservative | 161.32 | 21.55 | 353.40 | 9.46% | 9.04–9.88% |
| Combined base | 151.80 | 21.33 | 336.58 | 14.80% | 14.16–15.44% |
| Combined optimistic | 142.52 | 21.24 | 317.19 | 20.01% | 19.21–20.80% |

Under the base assumptions, the mean falls from 178.17h to 151.80h (14.80%). The median changes by 3.47%. The intervals use 1,000 paired incident resamples. They describe sampling variation with fixed assumptions and omit implementation uncertainty.

98.87% of valid incidents opened before June 2016. Extrapolating this intake to an annual staffing plan would be misleading. Recorded duration is elapsed calendar time. The weekly group ratio compares mean with P90 resolutions in weeks with activity and cannot establish capacity. The [regression results](../data/processed/regression_summary.json) describe associations after adjusting for priority, channel and category. Complexity and selection remain possible explanations.

[Reproduce in the notebook](../notebooks/itsm_process_mining_redesign.ipynb) · [Review model parameters](../src/config.py) · [Source and attribution](../README.md#source-and-limitations)
