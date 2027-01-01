"""Retrospective incident-level replay with explicit eligibility clocks.

The historical flag and eventual priority serve as evaluation filters only.
No contractual SLA, labor saving or intervention outcome is inferred.
"""
from typing import Any

import pandas as pd

PROXY_HOURS = {"1 - Critical": 4.0, "2 - High": 12.0}
QUEUE_FRACTION = 0.85
ROUTING_FRACTION = 0.80
REMINDER_FRACTION = 0.40


def post_trigger_hours(events: pd.DataFrame, first_trigger: pd.Series) -> pd.Series:
    """Intersect each resolution-clipped event interval with its visible trigger."""
    trigger = events.number.map(first_trigger)
    tail = (events.interval_end - trigger).dt.total_seconds() / 3600
    return tail.fillna(0.0).clip(lower=0.0, upper=events.dwell_hrs_res)


def _timeline(events: pd.DataFrame, urgent: pd.DataFrame, first_urgent: pd.Series) -> list[dict]:
    """Pick a later escalation with five distinct milestones near the median duration."""
    candidates = urgent.loc[
        ~urgent.initial_priority.isin(PROXY_HOURS) & urgent.has_group_transfer
        & urgent.hrs_awaiting_user.gt(0)
    ].copy()
    ordered = (candidates.cycle_time_hrs - candidates.cycle_time_hrs.median()).abs()
    for i in ordered.sort_values(kind="stable").index:
        row = candidates.loc[i]
        audit = events.loc[events.number.eq(row.number)]
        groups = audit.dropna(subset=["assignment_group"])
        handoff = groups.loc[groups.assignment_group.ne(groups.assignment_group.iloc[0])]
        wait = audit.loc[audit.dwell_bucket.eq("awaiting_user") & audit.dwell_hrs_res.gt(0)]
        if handoff.empty or wait.empty:
            continue
        moments = [
            (row.opened_at, "Intake", f"P{row.initial_priority[0]} recorded first"),
            (handoff.sys_updated_at.iloc[0], "First handoff", "Different known group"),
            (first_urgent.at[row.number], "First P1/P2", "Paging could start"),
            (wait.sys_updated_at.iloc[0], "User wait", "Information requested"),
            (row.resolved_at, "Resolution", "Resolution clock stops"),
        ]
        moments.sort()
        if (moments[0][0] != row.opened_at or moments[-1][0] != row.resolved_at
                or len({t for t, _, _ in moments}) < 5):
            continue
        return [{"hours": round((time - row.opened_at).total_seconds() / 3600, 2),
                 "label": label, "detail": detail} for time, label, detail in moments]
    return []


def build_triage(events: pd.DataFrame, tickets: pd.DataFrame) -> dict[str, Any]:
    valid = tickets.loc[tickets.is_valid_resolved].copy()
    audit = events.loc[events.number.isin(valid.number)]
    first = audit.loc[audit.priority.isin(PROXY_HOURS)].groupby("number").sys_updated_at.min()
    urgent = valid.loc[valid.priority.isin(PROXY_HOURS)].copy()
    at_intake = urgent.initial_priority.isin(PROXY_HOURS)
    threshold = urgent.priority.map(PROXY_HOURS)
    above = urgent.sla_breached & urgent.cycle_time_hrs.gt(threshold)
    window = audit.loc[audit.number.isin(urgent.number)]
    queued = window.dwell_bucket.eq("new")
    broad = window.is_pre_resolving_group & ~window.dwell_bucket.isin(["new", "active_first_pass"])
    strict = window.dwell_bucket.eq("awaiting_other") & window.routing_eligible_hrs.gt(0)
    eligible = post_trigger_hours(window, first)

    def pool(hours: pd.Series) -> pd.Series:
        return urgent.number.map(hours.groupby(window.number).sum()).fillna(0.0)

    def score(label: str, queued_hours: pd.Series, routing_hours: pd.Series) -> dict:
        remaining = (urgent.cycle_time_hrs - QUEUE_FRACTION * queued_hours
                     - ROUTING_FRACTION * routing_hours).clip(lower=urgent.hrs_active_first_pass)
        cross = above & remaining.le(threshold + 1e-10)
        return {"case": label, "crossings": int(cross.sum()),
                "at_intake": int((cross & at_intake).sum()),
                "escalated": int((cross & ~at_intake).sum())}

    # The first row deliberately reproduces the old overlap as a diagnostic.
    cases = [
        score("Overlapping pools", urgent.hrs_new, urgent.hrs_misrouting_wait),
        score("Remove double counting", urgent.hrs_new, pool(window.dwell_hrs_res * broad)),
        score("Wait for first P1/P2", pool(eligible * queued), pool(eligible * broad)),
        score("Restrict routing to observed waits", pool(eligible * queued), pool(eligible * strict)),
    ]
    if any(a["crossings"] < b["crossings"] for a, b in zip(cases, cases[1:])):
        raise ValueError("Narrower pools cannot increase threshold crossings")

    routine = valid.loc[~valid.number.isin(first.index)]
    ra = audit.loc[audit.number.isin(routine.number)]
    waiting = ra.dwell_bucket.eq("awaiting_user")
    episode_id = (ra.number.ne(ra.number.shift()) | waiting.ne(waiting.shift())).cumsum()
    episodes = ra.reminder_eligible_hrs.groupby(episode_id).sum().gt(0)
    tail = float(routine.reminder_eligible_hrs.sum())
    affected = int(routine.reminder_eligible_hrs.gt(0).sum())
    return {
        "terminal_hours": {
            str(state): round(float(hours), 2)
            for state, hours in audit.loc[audit.dwell_bucket.eq("administrative")].groupby(
                "incident_state").dwell_hrs_res.sum().items()
        },
        "user_wait_tickets": int(valid.hrs_awaiting_user.gt(0).sum()),
        "opened_before_june_pct": round(100 * float(valid.opened_at.lt("2016-06-01").mean()), 2),
        "routine": {
            "tickets": int(len(routine)), "eligible": affected,
            "eligible_episodes": int(episodes.sum()), "eligible_hours": round(tail, 2),
            "assumed_reduction_pct": REMINDER_FRACTION * 100,
            "modeled_hours": round(tail * REMINDER_FRACTION, 2),
            "modeled_mean_hours_per_eligible": round(tail * REMINDER_FRACTION / max(affected, 1), 2),
        },
        "urgent": {
            "final": len(urgent), "at_intake": int(at_intake.sum()),
            "escalated": int((~at_intake).sum()), "above_and_flagged": int(above.sum()),
            "ever_urgent": int(len(first)), "trigger_after_resolution": int(
                urgent.number.map(first).gt(urgent.resolved_at).sum()),
            "proxy_hours": PROXY_HOURS, "queue_pct": QUEUE_FRACTION * 100,
            "routing_pct": ROUTING_FRACTION * 100, "cases": cases,
        },
        "timeline": _timeline(audit, urgent, first),
    }
