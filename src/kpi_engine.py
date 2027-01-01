"""Dashboard KPI engine: Throughput, Utilization (Load & PCE), and Defect Rates."""
from typing import Any, Dict

import numpy as np
import pandas as pd

from .config import DATA_PROCESSED_DIR, PRIORITY_ORDER, ensure_dirs


def compute_weekly_kpis(valid: pd.DataFrame, all_tickets: pd.DataFrame) -> pd.DataFrame:
    """Compute weekly throughput, backlog delta, and defect rate time series."""
    opened = all_tickets.groupby("opened_week").size().rename("tickets_opened")
    resolved = valid.groupby("resolved_week").agg(
        tickets_resolved=("number", "count"),
        median_cycle_hrs=("cycle_time_hrs", "median"),
        mean_cycle_hrs=("cycle_time_hrs", "mean"),
        sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
        reopen_rate_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
        reassigned_pct=("is_reassigned", lambda s: float(s.mean() * 100.0)),
        fgr_rate_pct=("is_fgr", lambda s: float(s.mean() * 100.0)),
        total_ct_hrs=("cycle_time_hrs", "sum"),
        total_va_hrs=("hrs_active_first_pass", "sum"),
    )

    idx = sorted(set(opened.index.dropna()).union(set(resolved.index.dropna())))
    weekly = pd.DataFrame(index=pd.DatetimeIndex(idx))
    weekly.index.name = "week_start"
    weekly = weekly.join(opened, how="left").join(resolved, how="left")
    weekly["tickets_opened"] = weekly["tickets_opened"].fillna(0).astype(int)
    weekly["tickets_resolved"] = weekly["tickets_resolved"].fillna(0).astype(int)
    weekly["net_backlog_delta"] = weekly["tickets_opened"] - weekly["tickets_resolved"]
    weekly["pce_pct"] = np.where(
        weekly["total_ct_hrs"].fillna(0) > 0,
        weekly["total_va_hrs"].fillna(0) / weekly["total_ct_hrs"].fillna(1) * 100.0,
        np.nan,
    )
    weekly["resolved_4wk_avg"] = weekly["tickets_resolved"].rolling(4, min_periods=1).mean().round(1)
    weekly["opened_4wk_avg"] = weekly["tickets_opened"].rolling(4, min_periods=1).mean().round(1)

    # Mark partial edge weeks so users/charts can filter cleanly
    if len(weekly) >= 4:
        med_vol = float(weekly["tickets_resolved"].iloc[1:-1].median())
        weekly["is_partial_week"] = (
            (weekly.index == weekly.index.min()) | (weekly.index == weekly.index.max())
        ) & (weekly["tickets_resolved"] < med_vol * 0.5)
    else:
        weekly["is_partial_week"] = False

    weekly = weekly.drop(columns=["total_ct_hrs", "total_va_hrs"]).reset_index()
    weekly["week_str"] = weekly["week_start"].dt.strftime("%Y-%m-%d")
    for c in ["median_cycle_hrs", "mean_cycle_hrs", "sla_breach_pct", "reopen_rate_pct", "reassigned_pct", "fgr_rate_pct", "pce_pct"]:
        weekly[c] = weekly[c].round(2)
    return weekly


def compute_group_kpis(
    valid: pd.DataFrame,
    events: pd.DataFrame,
    weekly_kpis: pd.DataFrame,
) -> pd.DataFrame:
    """Compute throughput, load-vs-P90-capacity utilization, PCE, and defect rates per assignment group."""
    full_weeks = set(
        pd.to_datetime(weekly_kpis.loc[~weekly_kpis["is_partial_week"], "week_start"]).tolist()
    )

    # Weekly resolved throughput per final resolving group
    grp_wk_res = (
        valid.loc[valid["resolved_week"].isin(full_weeks)]
        .groupby(["final_assignment_group", "resolved_week"])
        .size()
        .rename("wk_resolved")
        .reset_index()
        .rename(columns={"final_assignment_group": "assignment_group", "resolved_week": "week"})
    )

    # Weekly active ticket load (unique tickets touched in events during each full week)
    ev_wk = events.loc[events["assignment_group"].notna(), ["number", "assignment_group", "sys_updated_at"]].copy()
    ev_wk["week"] = ev_wk["sys_updated_at"].dt.normalize() - pd.to_timedelta(
        ev_wk["sys_updated_at"].dt.weekday, unit="D"
    )
    ev_wk = ev_wk.loc[ev_wk["week"].isin(full_weeks)]
    grp_wk_load = (
        ev_wk.groupby(["assignment_group", "week"])["number"]
        .nunique()
        .rename("wk_active_load")
        .reset_index()
    )

    # Historical P90 weekly capacity & average weekly active load
    cap_df = grp_wk_res.groupby("assignment_group", as_index=False).agg(
        active_weeks=("week", "nunique"),
        avg_weekly_throughput=("wk_resolved", "mean"),
        p90_weekly_capacity=("wk_resolved", lambda s: float(s.quantile(0.90))),
    )
    load_df = grp_wk_load.groupby("assignment_group", as_index=False).agg(
        avg_weekly_active_load=("wk_active_load", "mean"),
        p90_weekly_active_load=("wk_active_load", lambda s: float(s.quantile(0.90))),
    )

    # Overall ticket-level KPIs per final resolving group
    grp = valid.groupby("final_assignment_group", as_index=False).agg(
        tickets_resolved=("number", "count"),
        median_cycle_hrs=("cycle_time_hrs", "median"),
        mean_cycle_hrs=("cycle_time_hrs", "mean"),
        total_ct_hrs=("cycle_time_hrs", "sum"),
        total_va_hrs=("hrs_active_first_pass", "sum"),
        total_wait_hrs=("hrs_waiting_total", "sum"),
        sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
        reopen_rate_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
        fgr_rate_pct=("is_fgr", lambda s: float(s.mean() * 100.0)),
        avg_reassignments=("reassignment_count", "mean"),
        distinct_analysts=("final_assigned_to", "nunique"),
    ).rename(columns={"final_assignment_group": "assignment_group"})

    grp = grp.merge(cap_df, on="assignment_group", how="left").merge(load_df, on="assignment_group", how="left")
    grp["pce_pct"] = np.where(
        grp["total_ct_hrs"] > 0,
        grp["total_va_hrs"] / grp["total_ct_hrs"] * 100.0,
        np.nan,
    )
    # Matched resolution utilization = avg weekly resolved throughput / historical P90 weekly resolution capacity
    valid_cap = (grp["assignment_group"] != "Unassigned") & (grp["p90_weekly_capacity"].fillna(0) > 0)
    grp["capacity_utilization_pct"] = np.where(
        valid_cap,
        grp["avg_weekly_throughput"].fillna(0) / grp["p90_weekly_capacity"] * 100.0,
        np.nan,
    )
    # Separate touched-ticket load pressure ratio (includes pass-through triage/feeder handoffs)
    grp["touched_load_to_p90_resolved_pct"] = np.where(
        valid_cap,
        grp["avg_weekly_active_load"] / grp["p90_weekly_capacity"] * 100.0,
        np.nan,
    )
    grp["utilization_status"] = np.where(
        grp["capacity_utilization_pct"].isna(),
        "Low Volume",
        np.where(
            grp["capacity_utilization_pct"] >= 85.0,
            "Overloaded (>=85%)",
            np.where(
                grp["capacity_utilization_pct"] <= 40.0,
                "Spare Capacity (<=40%)",
                "Balanced (40-85%)",
            ),
        ),
    )
    grp["tickets_per_analyst"] = (grp["tickets_resolved"] / np.maximum(grp["distinct_analysts"], 1)).round(1)
    grp = grp.drop(columns=["total_ct_hrs", "total_va_hrs", "total_wait_hrs"])
    grp = grp.sort_values("tickets_resolved", ascending=False).reset_index(drop=True)

    num_cols = [
        "median_cycle_hrs", "mean_cycle_hrs", "sla_breach_pct", "reopen_rate_pct",
        "fgr_rate_pct", "avg_reassignments", "avg_weekly_throughput", "p90_weekly_capacity",
        "avg_weekly_active_load", "p90_weekly_active_load", "pce_pct", "capacity_utilization_pct",
        "touched_load_to_p90_resolved_pct",
    ]
    for c in num_cols:
        grp[c] = grp[c].round(2)
    return grp


def compute_priority_kpis(valid: pd.DataFrame) -> pd.DataFrame:
    """Compute operational KPIs broken down by ticket priority."""
    rows = []
    for p in PRIORITY_ORDER:
        sub = valid.loc[valid["priority"] == p]
        if sub.empty:
            continue
        tot_ct = float(sub["cycle_time_hrs"].sum())
        rows.append(
            {
                "priority": p,
                "tickets_resolved": int(len(sub)),
                "share_pct": round(len(sub) / len(valid) * 100.0, 2),
                "median_cycle_hrs": round(float(sub["cycle_time_hrs"].median()), 2),
                "mean_cycle_hrs": round(float(sub["cycle_time_hrs"].mean()), 2),
                "p90_cycle_hrs": round(float(sub["cycle_time_hrs"].quantile(0.90)), 2),
                "pce_pct": round(float(sub["hrs_active_first_pass"].sum() / tot_ct * 100.0), 2),
                "sla_breach_pct": round(float(sub["sla_breached"].mean() * 100.0), 2),
                "reopen_rate_pct": round(float(sub["is_reopened"].mean() * 100.0), 2),
                "reassigned_pct": round(float(sub["is_reassigned"].mean() * 100.0), 2),
                "fgr_rate_pct": round(float(sub["is_fgr"].mean() * 100.0), 2),
                "avg_reassignments": round(float(sub["reassignment_count"].mean()), 2),
            }
        )
    return pd.DataFrame(rows)


def compute_analyst_kpis(valid: pd.DataFrame, top_n: int = 20) -> pd.DataFrame:
    """Compute throughput & defect rate summary for top analysts (excluding Unassigned)."""
    sub = valid.loc[valid["final_assigned_to"] != "Unassigned"].copy()
    an = (
        sub.groupby("final_assigned_to", as_index=False)
        .agg(
            tickets_resolved=("number", "count"),
            primary_group=("final_assignment_group", lambda s: s.value_counts().index[0]),
            median_cycle_hrs=("cycle_time_hrs", "median"),
            sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
            reopen_rate_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
            pce_pct=("pce_first_pass", lambda s: float(s.mean() * 100.0)),
        )
        .sort_values("tickets_resolved", ascending=False)
        .head(top_n)
        .reset_index(drop=True)
    )
    return an.round(2)


def run_kpi_engine(
    events: pd.DataFrame,
    tickets: pd.DataFrame,
    save: bool = True,
) -> Dict[str, Any]:
    """Compute and export all dashboard KPI tables."""
    ensure_dirs()
    valid = tickets.loc[tickets["is_valid_resolved"]].copy()
    weekly = compute_weekly_kpis(valid, tickets)
    group_kpis = compute_group_kpis(valid, events, weekly)
    priority_kpis = compute_priority_kpis(valid)
    analyst_kpis = compute_analyst_kpis(valid, top_n=20)

    # Headline KPI dictionary (computed on full weeks for weekly throughput average)
    full_wk = weekly.loc[~weekly["is_partial_week"]]
    tot_ct = float(valid["cycle_time_hrs"].sum())
    headline = {
        "total_events": int(len(events)),
        "total_tickets": int(len(tickets)),
        "valid_resolved_tickets": int(len(valid)),
        "avg_weekly_throughput": round(float(full_wk["tickets_resolved"].mean()), 1) if len(full_wk) else 0.0,
        "median_weekly_throughput": round(float(full_wk["tickets_resolved"].median()), 1) if len(full_wk) else 0.0,
        "num_full_weeks": int(len(full_wk)),
        "median_cycle_hrs": round(float(valid["cycle_time_hrs"].median()), 2),
        "mean_cycle_hrs": round(float(valid["cycle_time_hrs"].mean()), 2),
        "p90_cycle_hrs": round(float(valid["cycle_time_hrs"].quantile(0.90)), 2),
        "pce_first_pass_pct": round(float(valid["hrs_active_first_pass"].sum() / tot_ct * 100.0), 2),
        "sla_breach_pct": round(float(valid["sla_breached"].mean() * 100.0), 2),
        "reopen_rate_pct": round(float(valid["is_reopened"].mean() * 100.0), 2),
        "reassigned_pct": round(float(valid["is_reassigned"].mean() * 100.0), 2),
        "reassigned_2plus_pct": round(float((valid["reassignment_count"] >= 2).mean() * 100.0), 2),
        "fgr_rate_pct": round(float(valid["is_fgr"].mean() * 100.0), 2),
        "overloaded_groups_count": int((group_kpis["utilization_status"] == "Overloaded (>=85%)").sum()),
    }

    if save:
        weekly.to_csv(DATA_PROCESSED_DIR / "weekly_kpis.csv", index=False)
        group_kpis.to_csv(DATA_PROCESSED_DIR / "group_kpis.csv", index=False)
        priority_kpis.to_csv(DATA_PROCESSED_DIR / "priority_kpis.csv", index=False)
        analyst_kpis.to_csv(DATA_PROCESSED_DIR / "analyst_kpis.csv", index=False)

    return {
        "headline": headline,
        "weekly": weekly,
        "groups": group_kpis,
        "priorities": priority_kpis,
        "analysts": analyst_kpis,
    }
