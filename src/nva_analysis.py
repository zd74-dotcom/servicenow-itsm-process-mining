"""Recorded resolution states, reassignment patterns and rework."""
from typing import Any, Dict

import numpy as np
import pandas as pd

from .config import DATA_PROCESSED_DIR, PRIORITY_ORDER, REASSIGNMENT_BUCKET_ORDER, ensure_dirs


def analyze_reassignment_pingpong(valid: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Quantify cycle time, SLA breach, and rework escalation by reassignment count."""
    by_bucket = (
        valid.groupby("reassignment_bucket", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            median_cycle_hrs=("cycle_time_hrs", "median"),
            mean_cycle_hrs=("cycle_time_hrs", "mean"),
            p90_cycle_hrs=("cycle_time_hrs", lambda s: float(s.quantile(0.90))),
            mean_misrouting_hrs=("hrs_misrouting_wait", "mean"),
            total_misrouting_hrs=("hrs_misrouting_wait", "sum"),
            sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
            reopen_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
        )
    )
    by_bucket["order"] = by_bucket["reassignment_bucket"].map(
        {b: i for i, b in enumerate(REASSIGNMENT_BUCKET_ORDER)}
    )
    by_bucket = by_bucket.sort_values("order").drop(columns=["order"]).reset_index(drop=True)
    total = max(int(len(valid)), 1)
    by_bucket["ticket_share_pct"] = (by_bucket["ticket_count"] / total * 100.0).round(2)

    # Top categories driving reassignment >= 2
    cat_drivers = (
        valid.groupby("category", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            pct_reassigned_2plus=("reassignment_count", lambda s: float((s >= 2).mean() * 100.0)),
            mean_reassignments=("reassignment_count", "mean"),
            median_cycle_hrs=("cycle_time_hrs", "median"),
            sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
        )
    )
    cat_drivers = (
        cat_drivers[cat_drivers["ticket_count"] >= 100]
        .sort_values("pct_reassigned_2plus", ascending=False)
        .head(12)
        .reset_index(drop=True)
    )

    # Initial groups with highest outbound reassignment >= 2
    grp_drivers = (
        valid.groupby("initial_assignment_group", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            pct_reassigned_1plus=("reassignment_count", lambda s: float((s >= 1).mean() * 100.0)),
            pct_reassigned_2plus=("reassignment_count", lambda s: float((s >= 2).mean() * 100.0)),
            mean_reassignments=("reassignment_count", "mean"),
            mean_misrouting_hrs=("hrs_misrouting_wait", "mean"),
        )
    )
    grp_drivers = (
        grp_drivers[grp_drivers["ticket_count"] >= 100]
        .sort_values("pct_reassigned_2plus", ascending=False)
        .head(15)
        .reset_index(drop=True)
    )

    return {
        "by_bucket": by_bucket.round(2),
        "category_drivers": cat_drivers.round(2),
        "initial_group_drivers": grp_drivers.round(2),
    }


def analyze_rework_loops(valid: pd.DataFrame) -> Dict[str, Any]:
    """Quantify reopen rework loops and their cycle-time / SLA penalty."""
    reopen_comp = (
        valid.groupby("is_reopened", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            median_cycle_hrs=("cycle_time_hrs", "median"),
            mean_cycle_hrs=("cycle_time_hrs", "mean"),
            p90_cycle_hrs=("cycle_time_hrs", lambda s: float(s.quantile(0.90))),
            mean_rework_hrs=("hrs_rework", "mean"),
            total_rework_hrs=("hrs_rework", "sum"),
            sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
            mean_reassignments=("reassignment_count", "mean"),
        )
    )
    reopen_comp["label"] = np.where(reopen_comp["is_reopened"], "Reopened (reopen_count > 0)", "Not Reopened")

    by_group = (
        valid.groupby("final_assignment_group", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            reopened_count=("is_reopened", "sum"),
            reopen_rate_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
            total_rework_hrs=("hrs_rework", "sum"),
            mean_cycle_hrs=("cycle_time_hrs", "mean"),
        )
    )
    by_group = (
        by_group[by_group["ticket_count"] >= 100]
        .sort_values("reopen_rate_pct", ascending=False)
        .head(15)
        .reset_index(drop=True)
    )

    by_category = (
        valid.groupby("category", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            reopened_count=("is_reopened", "sum"),
            reopen_rate_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
            total_rework_hrs=("hrs_rework", "sum"),
        )
    )
    by_category = (
        by_category[by_category["ticket_count"] >= 100]
        .sort_values("reopen_rate_pct", ascending=False)
        .head(12)
        .reset_index(drop=True)
    )

    by_closed_code = (
        valid.groupby("closed_code", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            reopened_count=("is_reopened", "sum"),
            reopen_rate_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
            sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
        )
    )
    by_closed_code = (
        by_closed_code[by_closed_code["ticket_count"] >= 100]
        .sort_values("reopen_rate_pct", ascending=False)
        .head(10)
        .reset_index(drop=True)
    )

    total_rework_hrs = float(valid["hrs_rework"].sum())
    rework_ticket_count = int((valid["hrs_rework"] > 0).sum())
    return {
        "comparison": reopen_comp.round(2),
        "by_group": by_group.round(2),
        "by_category": by_category.round(2),
        "by_closed_code": by_closed_code.round(2),
        "total_rework_hrs": round(total_rework_hrs, 1),
        "tickets_with_rework_time": rework_ticket_count,
    }


def analyze_waiting_waste(valid: pd.DataFrame) -> Dict[str, Any]:
    """Allocate elapsed time to seven mutually exclusive recorded-state buckets."""
    bucket_map = [
        ("hrs_active_first_pass", "Active (First-Pass)", "Recorded Active"),
        ("hrs_new", "New (Intake Queue)", "Queue"),
        ("hrs_awaiting_user", "Awaiting User Info", "Recorded wait"),
        ("hrs_awaiting_vendor", "Awaiting Vendor", "Recorded wait"),
        ("hrs_awaiting_other", "Awaiting Problem/Evidence", "Recorded wait"),
        ("hrs_rework", "Rework", "Post-resolution operational states"),
        ("hrs_administrative", "Administrative / unknown", "Terminal or uncertain"),
    ]
    total_cycle_hrs = float(valid["cycle_time_hrs"].sum())
    n_tickets = max(int(len(valid)), 1)

    rows = []
    for col, label, category in bucket_map:
        tot = float(valid[col].sum())
        pos = valid.loc[valid[col] > 0, col]
        rows.append(
            {
                "column": col,
                "component": label,
                "value_type": category,
                "total_hours": round(tot, 1),
                "mean_hrs_all_tickets": round(tot / n_tickets, 2),
                "share_of_cycle_time_pct": round(tot / total_cycle_hrs * 100.0, 2) if total_cycle_hrs > 0 else 0.0,
                "tickets_affected": int(len(pos)),
                "incidence_pct": round(len(pos) / n_tickets * 100.0, 2),
                "median_hrs_when_triggered": round(float(pos.median()), 2) if len(pos) > 0 else 0.0,
                "mean_hrs_when_triggered": round(float(pos.mean()), 2) if len(pos) > 0 else 0.0,
            }
        )
    decomposition = pd.DataFrame(rows)

    # PCE overall & by priority
    pce_overall_first_pass = float(valid["hrs_active_first_pass"].sum() / total_cycle_hrs * 100.0)
    pce_overall_active_total = float(valid["hrs_active_total"].sum() / total_cycle_hrs * 100.0)

    prio_rows = []
    for p in PRIORITY_ORDER:
        sub = valid.loc[valid["priority"] == p]
        if sub.empty:
            continue
        p_tot = float(sub["cycle_time_hrs"].sum())
        prio_rows.append(
            {
                "priority": p,
                "ticket_count": int(len(sub)),
                "mean_cycle_hrs": round(float(sub["cycle_time_hrs"].mean()), 2),
                "median_cycle_hrs": round(float(sub["cycle_time_hrs"].median()), 2),
                "pce_first_pass_pct": round(float(sub["hrs_active_first_pass"].sum() / p_tot * 100.0), 2),
                "pct_awaiting_user": round(float(sub["hrs_awaiting_user"].sum() / p_tot * 100.0), 2),
                "pct_awaiting_vendor": round(float(sub["hrs_awaiting_vendor"].sum() / p_tot * 100.0), 2),
                "pct_awaiting_other": round(float(sub["hrs_awaiting_other"].sum() / p_tot * 100.0), 2),
                "pct_administrative": round(float(sub["hrs_administrative"].sum() / p_tot * 100.0), 2),
                "pct_new_queue": round(float(sub["hrs_new"].sum() / p_tot * 100.0), 2),
                "pct_rework": round(float(sub["hrs_rework"].sum() / p_tot * 100.0), 2),
                "sla_breach_pct": round(float(sub["sla_breached"].mean() * 100.0), 2),
            }
        )
    by_priority = pd.DataFrame(prio_rows)

    # Impact of visiting Awaiting User Info / Awaiting Vendor on SLA breach
    wait_impact_rows = []
    for col, label in [
        ("visited_awaiting_user", "Awaiting User Info"),
        ("visited_awaiting_vendor", "Awaiting Vendor"),
        ("visited_awaiting_problem", "Awaiting Problem"),
    ]:
        for flag in [False, True]:
            sub = valid.loc[valid[col] == flag]
            wait_impact_rows.append(
                {
                    "state": label,
                    "entered_state": flag,
                    "ticket_count": int(len(sub)),
                    "median_cycle_hrs": round(float(sub["cycle_time_hrs"].median()), 2),
                    "mean_cycle_hrs": round(float(sub["cycle_time_hrs"].mean()), 2),
                    "sla_breach_pct": round(float(sub["sla_breached"].mean() * 100.0), 2),
                }
            )
    wait_impact = pd.DataFrame(wait_impact_rows)

    return {
        "decomposition": decomposition,
        "by_priority": by_priority,
        "wait_state_impact": wait_impact,
        "pce_first_pass_pct": round(pce_overall_first_pass, 2),
        "pce_active_total_pct": round(pce_overall_active_total, 2),
        "nonfirst_pass_pct": round(100.0 - pce_overall_first_pass, 2),
        "queue_wait_rework_pct": round(float(
            (valid["hrs_new"] + valid["hrs_waiting_total"] + valid["hrs_rework"]).sum()
            / total_cycle_hrs * 100.0), 2),
        "total_cycle_hrs": round(total_cycle_hrs, 1),
    }


def run_nva_analysis(tickets: pd.DataFrame, save: bool = True) -> Dict[str, Any]:
    """Execute complete NVA waste analysis on valid resolved incidents."""
    ensure_dirs()
    valid = tickets.loc[tickets["is_valid_resolved"]].copy()
    pingpong = analyze_reassignment_pingpong(valid)
    rework = analyze_rework_loops(valid)
    waiting = analyze_waiting_waste(valid)

    if save:
        pingpong["by_bucket"].to_csv(DATA_PROCESSED_DIR / "nva_reassignment_buckets.csv", index=False)
        pingpong["category_drivers"].to_csv(DATA_PROCESSED_DIR / "nva_reassignment_categories.csv", index=False)
        waiting["decomposition"].to_csv(DATA_PROCESSED_DIR / "nva_dwell_decomposition.csv", index=False)
        waiting["by_priority"].to_csv(DATA_PROCESSED_DIR / "nva_pce_by_priority.csv", index=False)
        rework["by_group"].to_csv(DATA_PROCESSED_DIR / "nva_rework_by_group.csv", index=False)

    return {
        "pingpong": pingpong,
        "rework": rework,
        "waiting": waiting,
    }
