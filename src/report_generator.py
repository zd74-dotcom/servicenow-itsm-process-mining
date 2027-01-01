"""Generate the published narrative and tables from the release summary."""
import json
from pathlib import Path

from .config import PROJECT_ROOT, REPORTS_DIR


def _replace_readme(readme: Path, text: str) -> None:
    start, end = "<!-- results:start -->", "<!-- results:end -->"
    source = readme.read_text(encoding="utf-8")
    if source.count(start) != 1 or source.count(end) != 1 or source.index(start) >= source.index(end):
        raise ValueError("README must contain one ordered pair of result markers")
    result = source.split(start)[0] + start + "\n" + text.strip() + "\n" + end + source.split(end)[1]
    readme.write_text(result, encoding="utf-8")


def write_reports(summary: dict) -> None:
    dq, kpi = summary["data_quality"], summary["headline_kpis"]
    replay = summary["triage"]
    r, u = replay["routine"], replay["urgent"]
    states = summary["nva_summary"]["decomposition"]
    scenarios = summary["redesign_highlights"]["all_scenarios"]
    base = summary["redesign_highlights"]["base"]
    nudge = next(row for row in scenarios if row["key"] == "lever_user_nudge")
    strict = u["cases"][-1]
    timeline = " → ".join(f"**{e['label']}** +{e['hours']:.2f}h" for e in replay["timeline"])
    first = (
        f"I reconstructed **{dq['valid_resolved_tickets']:,} resolved incidents** from "
        f"{dq['raw_rows']:,} audit events. Waiting for users accounted for **{dq['user_wait_pct']:.2f}%** "
        f"of resolution hours across {replay['user_wait_tickets']:,} incidents with positive user wait. "
        f"Of {u['final']:,} incidents ultimately marked urgent, **{u['escalated']:,} began at a lower priority**. "
        "I recommend testing reminders and urgent paging separately."
    )
    _replace_readme(PROJECT_ROOT / "README.md", first)
    (REPORTS_DIR / "triage_replay.json").write_text(
        json.dumps(replay, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    cases = "\n".join(
        f"| {row['case']} | {row['at_intake']:,} | {row['escalated']:,} | {row['crossings']:,} |"
        for row in u["cases"]
    )
    state_rows = "\n".join(
        f"| {row['component']} | {row['tickets_affected']:,} | {row['mean_hrs_all_tickets']:.2f} | "
        f"{row['share_of_cycle_time_pct']:.2f}% |" for row in states
    )
    scenario_rows = "\n".join(
        f"| {row['scenario']} | {row['mean_cycle_hrs']:.2f} | {row['median_cycle_hrs']:.2f} | "
        f"{row['p90_cycle_hrs']:.2f} | {row['pct_mean_reduction']:.2f}% | "
        f"{row['pct_mean_ci_low']:.2f}–{row['pct_mean_ci_high']:.2f}% |"
        for row in scenarios
    )
    unknown = ", ".join(
        f"{hours:,.1f} hours in `{state}`" for state, hours in replay["terminal_hours"].items() if hours
    )
    report = f"""# Two decisions for the service desk

{first}

[Open the dashboard](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/) · [Run the pilots](pilot_plan.md) · [Inspect the replay](triage_replay.json)

![Current incident workflow](figures/01_swimlane_process_map.png)

Lane counts include every incident that visited a lane, including visits with zero measured time. The time analysis below counts only positive hours in valid resolution windows.

## Why the trigger matters

{timeline}

This anonymized example was selected near the median duration of later escalations with a handoff and positive user wait. Hours run from opening. The first priority signal arrived after the first handoff and user request in this case. Paging at intake would require knowledge of a later update.

## 1. Send one reminder only to tickets still waiting

Among {r['tickets']:,} incidents with no P1/P2 event, {r['eligible']:,} incidents had {r['eligible_episodes']:,} user waits extending past 24 hours. Only the remaining {r['eligible_hours']:,.1f} hours qualify. The clock starts at the first visible user-wait event or opening, whichever is later. A state change resets the clock. Repeated updates during the same wait do not.

A hypothetical {r['assumed_reduction_pct']:.0f}% reduction in that eligible tail equals {r['modeled_hours']:,.1f} fewer elapsed incident hours across this historical cohort. Long waits dominate the total. Even if applied to all priorities, the reminder-only scenario moves the mean by {nudge['pct_mean_reduction']:.2f}% and the median by {nudge['pct_median_reduction']:.2f}%. Measure reply times and unwanted closures in a trial before expanding.

## 2. Start the urgent clock when urgency becomes visible

{u['ever_urgent']:,} incidents were ever labeled P1/P2. Of the {u['final']:,} with a final urgent label, {u['at_intake']:,} were urgent at intake and {u['escalated']:,} escalated later. Live paging would respond to the first urgent event regardless of the final label.

The retrospective comparison uses final priority for every row. A crossing requires a recorded breach flag, observed elapsed time above the assumed deadline, and modeled time at or below it. {u['above_and_flagged']:,} tickets meet the first two conditions. The **{u['proxy_hours']['1 - Critical']:.0f}h P1 and {u['proxy_hours']['2 - High']:.0f}h P2 deadlines are proxies**. No SLA contract or intervention results are available.

| Successive sensitivity checks | Urgent at intake | Later escalation | Total crossings |
|---|---:|---:|---:|
{cases}

Every row preserves at least first-pass Active time and assumes {u['queue_pct']:.0f}% less New time and {u['routing_pct']:.0f}% less routing time.

1. The first row deliberately double counts New time before the final recorded group. It reproduces a flawed comparison for audit purposes.
2. The next row removes New and first-pass Active intervals from the routing pool.
3. The third row also excludes time before the first logged P1/P2 update.
4. The last row additionally limits routing to problem or evidence waits with a known group, evidence of transfer and a positive counter, before reaching the final group. It excludes user, vendor, administrative and rework time.

The narrowest case produces **{strict['crossings']:,} modeled crossings**. The use of the eventual group makes the routing calculation retrospective. Never use it as a live routing rule.

## What the timestamps support

Of {dq['unique_tickets']:,} incidents, {dq['excluded_missing_resolved_at']:,} lacked resolution timestamps. The elapsed-time analysis retains {dq['zero_cycle_time_tickets']:,} zero-duration incidents. The first audited state is carried back to opening. Later intervals are clipped to the resolution window, excluding the median {dq['auto_close_lag_median_hrs']:.2f} hours from resolution to closure.

| Recorded time | Incidents with positive hours | Mean hours per valid incident | Share of all hours |
|---|---:|---:|---:|
{state_rows}

First-pass time requires a recorded `Active` state before the first resolution. Subsequent operational states count as rework. Administrative or unknown time includes {unknown}. All seven categories reconcile within 0.0001 hours on {dq['dwell_invariant_pass_pct']:.2f}% of valid incidents. {dq['first_pass_no_active']:,} incidents have positive first-pass time without an Active event. Rounded displayed shares may differ slightly from 100%.

**Reassignment and transfer answer different questions.** {dq['reassigned_tickets_count']:,} incidents ({dq['reassigned_rate_pct']:.2f}%) have a positive reassignment counter. {dq['group_transfer_tickets']:,} ({dq['group_transfer_pct']:.2f}%) show at least two distinct known assignment groups. {dq['partial_group_records']:,} have at least one missing group identifier, including {dq['no_known_group']:,} with none recorded. Directed handoff pairs require different known groups on adjacent events. A positive counter alone cannot establish an unnecessary transfer.

![Seven recorded states](figures/02_nva_cycle_time_waterfall.png)

## Separate full-cohort sensitivity analysis

The following simulations apply to all {dq['valid_resolved_tickets']:,} resolved incidents. They exclude the urgent paging replay. The base scenario assumes 40% less eligible user wait after hour 24, 25% less vendor wait, 35% less rework and 80% capture of eligible routing time above one reassignment. For an incident with count `n` and cap `c`, the routing fraction is `max(n − c, 0) / max(n, 1)` times capture. The routing pool uses only qualifying New and problem or evidence intervals. Each hour can enter only one pool.

| Scenario | Mean h | Median h | P90 h | Mean reduction | 95% interval |
|---|---:|---:|---:|---:|---:|
{scenario_rows}

Under the base assumptions, the mean falls from {kpi['mean_cycle_hrs']:.2f}h to {base['mean_cycle_hrs']:.2f}h ({base['pct_mean_reduction']:.2f}%). The median changes by {base['pct_median_reduction']:.2f}%. The intervals use 1,000 paired incident resamples. They describe sampling variation with fixed assumptions and omit implementation uncertainty.

{replay['opened_before_june_pct']:.2f}% of valid incidents opened before June 2016. Extrapolating this intake to an annual staffing plan would be misleading. Recorded duration is elapsed calendar time. The weekly group ratio compares mean with P90 resolutions in weeks with activity and cannot establish capacity. The [regression results](../data/processed/regression_summary.json) describe associations after adjusting for priority, channel and category. Complexity and selection remain possible explanations.

[Reproduce in the notebook](../notebooks/itsm_process_mining_redesign.ipynb) · [Review model parameters](../src/config.py) · [Source and attribution](../README.md#source-and-limitations)
"""
    (REPORTS_DIR / "itsm_executive_report.md").write_text(report, encoding="utf-8")
