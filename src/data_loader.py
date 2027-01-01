"""Data loading, cleaning, exact event-interval dwell engine, and ticket master table."""
import json
from pathlib import Path
from typing import Any, Dict, Tuple

import numpy as np
import pandas as pd

from .config import (
    BOOL_COLS,
    DATA_QUALITY_PATH,
    DATE_FORMAT,
    RAW_CSV_PATH,
    TICKET_SUMMARY_PATH,
    TIMESTAMP_COLS,
    bucket_reassignments,
    ensure_dirs,
    map_event_to_swimlane,
)


def _normalize_bool(series: pd.Series) -> pd.Series:
    """Convert bool or string true/false series into clean boolean."""
    if pd.api.types.is_bool_dtype(series):
        return series.fillna(False)
    return (
        series.astype(str)
        .str.strip()
        .str.lower()
        .map({"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False})
        .fillna(False)
        .astype(bool)
    )


def load_raw_events(path: Path = RAW_CSV_PATH) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Load, clean, sort, and annotate the raw ServiceNow event log."""
    df = pd.read_csv(path, na_values=["?"], low_memory=False)
    raw_row_count = int(len(df))
    raw_col_count = int(df.shape[1])

    # Parse timestamps with strict primary format; fallback with dayfirst=True only if needed
    ts_quality: Dict[str, Dict[str, int]] = {}
    for col in TIMESTAMP_COLS:
        non_null_mask = df[col].notna()
        parsed = pd.to_datetime(df[col], format=DATE_FORMAT, errors="coerce")
        bad_mask = non_null_mask & parsed.isna()
        fallback_fixed = 0
        if bad_mask.any():
            fallback = pd.to_datetime(df.loc[bad_mask, col], dayfirst=True, errors="coerce")
            fallback_fixed = int(fallback.notna().sum())
            parsed.loc[bad_mask] = fallback
        remaining_bad = int((non_null_mask & parsed.isna()).sum())
        df[col] = parsed
        ts_quality[col] = {
            "non_null": int(non_null_mask.sum()),
            "missing": int((~non_null_mask).sum()),
            "fallback_parsed": fallback_fixed,
            "failed_parse": remaining_bad,
        }

    # Normalize booleans
    for col in BOOL_COLS:
        if col in df.columns:
            df[col] = _normalize_bool(df[col])

    # Clean anomalous incident_state values (e.g. "-100")
    raw_state_str = df["incident_state"].astype(str).str.strip()
    anomalous_state_count = int((raw_state_str == "-100").sum())
    df["incident_state"] = raw_state_str.replace({"-100": "Unknown/System", "nan": "Unknown/System"})

    # Ensure numeric counters
    for col in ["reassignment_count", "reopen_count", "sys_mod_count"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)

    # Check duplicate (number, sys_mod_count) rows
    dup_num_mod = int(df.duplicated(subset=["number", "sys_mod_count"]).sum())

    # Sort deterministically by ticket, timestamp, then modification count
    df = df.sort_values(
        ["number", "sys_updated_at", "sys_mod_count"],
        ascending=[True, True, True],
        kind="mergesort",
    ).reset_index(drop=True)

    df["event_idx"] = df.groupby("number").cumcount()
    df["has_vendor"] = df["vendor"].notna()
    df["swimlane"] = [
        map_event_to_swimlane(st, rc, hv)
        for st, rc, hv in zip(
            df["incident_state"].values,
            df["reassignment_count"].values,
            df["has_vendor"].values,
        )
    ]

    # Top missing column summary
    missing_pct = (df.isna().mean() * 100.0).sort_values(ascending=False).round(2)
    top_missing = {k: float(v) for k, v in missing_pct.head(12).to_dict().items()}

    # Basic quality stats
    dq_events: Dict[str, Any] = {
        "raw_rows": raw_row_count,
        "raw_columns": raw_col_count,
        "unique_tickets": int(df["number"].nunique()),
        "anomalous_state_minus_100_rows": anomalous_state_count,
        "duplicate_number_sys_mod_count": dup_num_mod,
        "timestamp_parse_quality": ts_quality,
        "top_missing_pct": top_missing,
        "date_range_opened_min": str(df["opened_at"].min()),
        "date_range_opened_max": str(df["opened_at"].max()),
        "date_range_updated_max": str(df["sys_updated_at"].max()),
        "unique_assignment_groups": int(df["assignment_group"].nunique(dropna=True)),
        "unique_assigned_to": int(df["assigned_to"].nunique(dropna=True)),
        "unique_vendors": int(df["vendor"].nunique(dropna=True)),
    }
    return df, dq_events


def reminder_tail(events: pd.DataFrame, threshold: float = 24.0) -> pd.Series:
    """Only time left after the first reminder in each uninterrupted user-wait episode."""
    waiting = events.dwell_bucket.eq("awaiting_user")
    boundary = events.number.ne(events.number.shift()) | waiting.ne(waiting.shift())
    episode = boundary.cumsum()
    # The first audit entry can postdate intake. Credit starts only after a visible event.
    first = events.sys_updated_at.groupby(episode).transform("first")
    start = events.interval_start.groupby(episode).transform("first")
    trigger = first.where(first >= start, start) + pd.to_timedelta(threshold, unit="h")
    tail = (events.interval_end - trigger).dt.total_seconds() / 3600
    return tail.clip(lower=0.0, upper=events.dwell_hrs_res).fillna(0.0).where(waiting, 0.0)


def compute_event_intervals(events: pd.DataFrame) -> pd.DataFrame:
    """Attach exact resolution-window-clipped dwell times to every event row.

    For each ticket:
      - Interval i spans [start_i, end_i] where:
          start_0 = opened_at (first recorded state is carried back to intake)
          start_i = sys_updated_at_i  for i > 0
          end_i   = sys_updated_at_{i+1} (or resolved_at for the last event)
      - All intervals are clipped to [opened_at, resolved_at] so post-resolution
        auto-close lag (closed_at - resolved_at) is excluded from cycle time.
      - Intervals occurring strictly after the ticket's first Resolved event
        are flagged is_rework_interval=True.
      - Intervals occurring before the ticket first reaches its final resolving
        assignment_group (when reassignment_count > 0) are flagged
        is_pre_resolving_group=True.
    """
    ev = events.copy()
    g = ev.groupby("number", sort=False)

    # Start of each event's state interval
    next_updated = g["sys_updated_at"].shift(-1)
    is_first = ev["event_idx"] == 0

    start_raw = np.where(is_first, ev["opened_at"], ev["sys_updated_at"])
    end_raw = np.where(next_updated.notna(), next_updated, ev["resolved_at"])

    start_ts = pd.Series(pd.to_datetime(start_raw), index=ev.index)
    end_ts = pd.Series(pd.to_datetime(end_raw), index=ev.index)

    # Clip strictly to [opened_at, resolved_at] in int64 nanoseconds (safe & fast in pandas 1.4)
    opened_ts = ev["opened_at"]
    resolved_ts = ev["resolved_at"]
    has_res_window = resolved_ts.notna() & opened_ts.notna() & (resolved_ts >= opened_ts)

    s_ns = start_ts.astype("datetime64[ns]").astype("int64").values
    e_ns = end_ts.astype("datetime64[ns]").astype("int64").values
    o_ns = opened_ts.astype("datetime64[ns]").astype("int64").values
    r_ns = resolved_ts.astype("datetime64[ns]").astype("int64").values
    win_mask = has_res_window.values

    # Also ensure start_i <= end_i when any out-of-order edge timestamp occurs
    s_clipped = np.where(win_mask, np.clip(s_ns, o_ns, r_ns), s_ns)
    e_clipped = np.where(win_mask, np.clip(e_ns, o_ns, r_ns), e_ns)
    dwell_ns = np.where(win_mask & (e_clipped > s_clipped), e_clipped - s_clipped, 0)

    ev["interval_start"] = pd.to_datetime(s_clipped)
    ev["interval_end"] = pd.to_datetime(e_clipped)
    ev["dwell_hrs_res"] = dwell_ns / (3600.0 * 1e9)

    # Also compute unclipped dwell for process-mining edge durations (including Closed lag inspection)
    raw_end = next_updated.fillna(ev["closed_at"])
    raw_dwell = (raw_end - ev["sys_updated_at"]).dt.total_seconds() / 3600.0
    ev["dwell_hrs_raw"] = raw_dwell.where(raw_dwell > 0, 0.0)

    # Identify first Resolved event index per ticket to isolate rework loops
    res_mask = ev["incident_state"] == "Resolved"
    first_res_idx = (
        ev.loc[res_mask]
        .groupby("number")["event_idx"]
        .min()
        .rename("first_res_event_idx")
    )
    ev = ev.merge(first_res_idx, on="number", how="left")
    first_res_ts = (
        ev.loc[res_mask]
        .groupby("number")["sys_updated_at"]
        .min()
        .rename("first_resolved_at")
    )
    ev = ev.merge(first_res_ts, on="number", how="left")

    ev["is_rework_interval"] = (
        ev["first_res_event_idx"].notna()
        & (ev["event_idx"] > ev["first_res_event_idx"])
        & (ev["dwell_hrs_res"] > 0)
        & (ev["incident_state"] != "Closed")
    )

    # Identify misrouting wait: time strictly before first reaching final resolving group
    final_group_series = (
        ev.groupby("number")["assignment_group"]
        .agg(lambda s: s.dropna().iloc[-1] if s.dropna().shape[0] > 0 else np.nan)
        .rename("final_assignment_group_tmp")
    )
    ev = ev.merge(final_group_series, on="number", how="left")

    at_final_group = ev["assignment_group"].notna() & (
        ev["assignment_group"] == ev["final_assignment_group_tmp"]
    )
    first_final_idx = (
        ev.loc[at_final_group]
        .groupby("number")["event_idx"]
        .min()
        .rename("first_final_group_idx")
    )
    ev = ev.merge(first_final_idx, on="number", how="left")
    ticket_max_re = g["reassignment_count"].transform("max")
    ev["is_pre_resolving_group"] = (
        (ticket_max_re > 0)
        & ev["first_final_group_idx"].notna()
        & (ev["event_idx"] < ev["first_final_group_idx"])
    )

    # Terminal/unknown time is never Active or rework. Only explicit operational
    # states after an earlier Resolved event enter the rework bucket.
    state = ev["incident_state"]
    known = state.isin(["Active", "New", "Awaiting User Info", "Awaiting Vendor",
                        "Awaiting Problem", "Awaiting Evidence"])
    ev["is_rework_interval"] &= known
    ev["dwell_bucket"] = np.select(
        [ev.is_rework_interval, state.eq("Active"), state.eq("New"),
         state.eq("Awaiting User Info"), state.eq("Awaiting Vendor"),
         state.isin(["Awaiting Problem", "Awaiting Evidence"])],
        ["rework", "active_first_pass", "new", "awaiting_user",
         "awaiting_vendor", "awaiting_other"],
        default="administrative",
    )
    ev["reminder_eligible_hrs"] = reminder_tail(ev)
    # A positive counter alone is not a recorded cross-group transfer.
    multiple = ev.groupby("number").assignment_group.transform("nunique").gt(1)
    route = (ev.is_pre_resolving_group & multiple & ev.assignment_group.notna()
             & ev.dwell_bucket.isin(["new", "awaiting_other"]))
    ev["routing_eligible_hrs"] = ev.dwell_hrs_res.where(route, 0.0)
    ev = ev.drop(columns=["final_assignment_group_tmp"])
    return ev


def build_ticket_table(events_with_intervals: pd.DataFrame, dq_events: Dict[str, Any]) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Aggregate enriched events to one master row per unique incident ticket."""
    ev = events_with_intervals

    # Per-ticket additive dwell hours pivot
    dwell_pivot = (
        ev.pivot_table(
            index="number",
            columns="dwell_bucket",
            values="dwell_hrs_res",
            aggfunc="sum",
            fill_value=0.0,
        )
        .reindex(
            columns=[
                "new",
                "active_first_pass",
                "awaiting_user",
                "awaiting_vendor",
                "awaiting_other",
                "rework",
                "administrative",
            ],
            fill_value=0.0,
        )
        .rename(
            columns={
                "new": "hrs_new",
                "active_first_pass": "hrs_active_first_pass",
                "awaiting_user": "hrs_awaiting_user",
                "awaiting_vendor": "hrs_awaiting_vendor",
                "awaiting_other": "hrs_awaiting_other",
                "rework": "hrs_rework",
                "administrative": "hrs_administrative",
            }
        )
    )

    # Only two mutually exclusive savings pools derive from routing and reminders.
    eligible = ev.groupby("number")[["reminder_eligible_hrs", "routing_eligible_hrs"]].sum()
    eligible["hrs_active_total"] = (ev.dwell_hrs_res.where(ev.incident_state.eq("Active"), 0.0)
                                    .groupby(ev.number).sum())
    eligible["missing_group_events"] = ev.assignment_group.isna().groupby(ev.number).sum()
    # Broad exposure used only for the diagnostic sensitivity case.

    misroute_hrs = (
        ev.loc[ev["is_pre_resolving_group"]]
        .groupby("number")["dwell_hrs_res"]
        .sum()
        .rename("hrs_misrouting_wait")
    )

    # State-visit flags
    state_flags = pd.DataFrame(index=dwell_pivot.index)
    state_flags["visited_awaiting_user"] = (
        ev.assign(flag=(ev["incident_state"] == "Awaiting User Info").astype(int))
        .groupby("number")["flag"]
        .max()
        .astype(bool)
    )
    state_flags["visited_awaiting_vendor"] = (
        ev.assign(flag=(ev["incident_state"] == "Awaiting Vendor").astype(int))
        .groupby("number")["flag"]
        .max()
        .astype(bool)
    )
    state_flags["visited_awaiting_problem"] = (
        ev.assign(flag=(ev["incident_state"] == "Awaiting Problem").astype(int))
        .groupby("number")["flag"]
        .max()
        .astype(bool)
    )
    state_flags["visited_active"] = (
        ev.assign(flag=(ev["incident_state"] == "Active").astype(int))
        .groupby("number")["flag"]
        .max()
        .astype(bool)
    )

    # Initial & final assignment group / analyst
    first_nonnull_grp = (
        ev.loc[ev["assignment_group"].notna()]
        .groupby("number")["assignment_group"]
        .first()
        .rename("initial_assignment_group")
    )
    last_nonnull_grp = (
        ev.loc[ev["assignment_group"].notna()]
        .groupby("number")["assignment_group"]
        .last()
        .rename("final_assignment_group")
    )
    last_nonnull_analyst = (
        ev.loc[ev["assigned_to"].notna()]
        .groupby("number")["assigned_to"]
        .last()
        .rename("final_assigned_to")
    )

    grp = ev.groupby("number", sort=False)
    last_row = grp.last()
    first_row = grp.first()

    # Verify made_sla final vs all()
    sla_final = last_row["made_sla"].astype(bool)
    sla_all = grp["made_sla"].all().astype(bool)
    sla_match_rate = float((sla_final == sla_all).mean())

    tickets = pd.DataFrame(
        {
            "number": last_row.index,
            "opened_at": first_row["opened_at"].values,
            "first_resolved_at": last_row["first_resolved_at"].values,
            "resolved_at": last_row["resolved_at"].values,
            "closed_at": last_row["closed_at"].values,
            "final_state": last_row["incident_state"].values,
            "event_count": grp.size().values,
            "reassignment_count": grp["reassignment_count"].max().values,
            "reopen_count": grp["reopen_count"].max().values,
            "sys_mod_count": grp["sys_mod_count"].max().values,
            "made_sla": sla_final.values,
            "sla_breached": (~sla_final).values,
            "priority": last_row["priority"].values,
            "impact": last_row["impact"].values,
            "urgency": last_row["urgency"].values,
            "category": first_row["category"].fillna(last_row["category"]).values,
            "subcategory": first_row["subcategory"].fillna(last_row["subcategory"]).values,
            "contact_type": first_row["contact_type"].values,
            "location": last_row["location"].values,
            "closed_code": last_row["closed_code"].values,
            "knowledge": grp["knowledge"].max().astype(bool).values,
            "has_vendor_tag": grp["has_vendor"].max().astype(bool).values,
            "has_problem_id": grp["problem_id"].apply(lambda s: s.notna().any()).values,
            "distinct_groups_touched": grp["assignment_group"].nunique(dropna=True).values,
            "distinct_analysts_touched": grp["assigned_to"].nunique(dropna=True).values,
            "initial_priority": first_row["priority"].values,
        }
    ).set_index("number")

    tickets = (
        tickets.join(dwell_pivot, how="left")
        .join(misroute_hrs, how="left")
        .join(eligible, how="left")
        .join(state_flags, how="left")
        .join(first_nonnull_grp, how="left")
        .join(last_nonnull_grp, how="left")
        .join(last_nonnull_analyst, how="left")
    )

    tickets["hrs_misrouting_wait"] = tickets["hrs_misrouting_wait"].fillna(0.0)
    tickets["initial_assignment_group"] = tickets["initial_assignment_group"].fillna("Unassigned")
    tickets["final_assignment_group"] = tickets["final_assignment_group"].fillna("Unassigned")
    tickets["final_assigned_to"] = tickets["final_assigned_to"].fillna("Unassigned")
    tickets["category"] = tickets["category"].fillna("Unknown")
    tickets["subcategory"] = tickets["subcategory"].fillna("Unknown")
    tickets["closed_code"] = tickets["closed_code"].fillna("Unknown")
    tickets["priority"] = tickets["priority"].fillna("Unknown")
    tickets["contact_type"] = tickets["contact_type"].fillna("Unknown")

    # Cycle times
    tickets["cycle_time_hrs"] = (
        (tickets["resolved_at"] - tickets["opened_at"]).dt.total_seconds() / 3600.0
    )
    tickets["auto_close_lag_hrs"] = (
        (tickets["closed_at"] - tickets["resolved_at"]).dt.total_seconds() / 3600.0
    )
    tickets["is_valid_resolved"] = (
        tickets["resolved_at"].notna()
        & tickets["opened_at"].notna()
        & (tickets["cycle_time_hrs"] >= 0)
    )

    # Derived dwell aggregates
    tickets["hrs_waiting_total"] = (
        tickets["hrs_awaiting_user"]
        + tickets["hrs_awaiting_vendor"]
        + tickets["hrs_awaiting_other"]
    )
    tickets["hrs_sum_check"] = (
        tickets["hrs_new"]
        + tickets["hrs_active_first_pass"]
        + tickets["hrs_awaiting_user"]
        + tickets["hrs_awaiting_vendor"]
        + tickets["hrs_awaiting_other"]
        + tickets["hrs_rework"]
        + tickets["hrs_administrative"]
    )
    tickets["dwell_sum_abs_diff"] = (tickets["hrs_sum_check"] - tickets["cycle_time_hrs"]).abs()

    # Legacy pce field denotes the recorded first-pass share only.
    tickets["pce_first_pass"] = np.where(
        tickets["cycle_time_hrs"] > 0,
        tickets["hrs_active_first_pass"] / tickets["cycle_time_hrs"],
        np.nan,
    )
    tickets["reassignment_bucket"] = [bucket_reassignments(x) for x in tickets["reassignment_count"].values]
    tickets["is_reopened"] = tickets["reopen_count"] > 0
    tickets["has_group_transfer"] = tickets["distinct_groups_touched"].gt(1)
    tickets["is_reassigned"] = tickets["reassignment_count"] > 0
    tickets["is_fgr"] = (tickets["reassignment_count"] == 0) & (tickets["reopen_count"] == 0)
    tickets["opened_week"] = tickets["opened_at"].dt.normalize() - pd.to_timedelta(
        tickets["opened_at"].dt.weekday, unit="D"
    )
    tickets["resolved_week"] = tickets["resolved_at"].dt.normalize() - pd.to_timedelta(
        tickets["resolved_at"].dt.weekday, unit="D"
    )

    valid = tickets.loc[tickets["is_valid_resolved"]]
    max_diff = float(valid["dwell_sum_abs_diff"].max())
    inv_pass_pct = float((valid["dwell_sum_abs_diff"] < 1e-4).mean() * 100.0)

    # Check if any tickets have slight diff due to sys_updated_at > resolved_at
    gt_tol = int((valid["dwell_sum_abs_diff"] >= 1e-4).sum())

    dq = dict(dq_events)
    dq.update(
        {
            "valid_resolved_tickets": int(valid.shape[0]),
            "excluded_missing_resolved_at": int(tickets["resolved_at"].isna().sum()),
            "excluded_negative_cycle_time": int((tickets["cycle_time_hrs"] < 0).sum()),
            "zero_cycle_time_tickets": int((valid["cycle_time_hrs"] == 0).sum()),
            "made_sla_final_vs_all_match_rate": round(sla_match_rate, 6),
            "dwell_invariant_max_abs_diff_hrs": round(max_diff, 8),
            "dwell_invariant_pass_pct": round(inv_pass_pct, 4),
            "dwell_invariant_violations_gt_1e4": gt_tol,
            "auto_close_lag_median_hrs": round(float(valid["auto_close_lag_hrs"].median()), 2),
            "auto_close_lag_mean_hrs": round(float(valid["auto_close_lag_hrs"].mean()), 2),
            "reopened_tickets_count": int(valid["is_reopened"].sum()),
            "reopened_rate_pct": round(float(valid["is_reopened"].mean() * 100.0), 2),
            "group_transfer_tickets": int(valid.has_group_transfer.sum()),
            "group_transfer_pct": round(float(valid.has_group_transfer.mean() * 100), 2),
            "partial_group_records": int(valid.missing_group_events.gt(0).sum()),
            "no_known_group": int(valid.distinct_groups_touched.eq(0).sum()),
            "first_pass_no_active": int((valid.hrs_active_first_pass.gt(0) & ~valid.visited_active).sum()),
            "user_wait_pct": round(100 * valid.hrs_awaiting_user.sum() / valid.cycle_time_hrs.sum(), 2),
            "new_pct": round(100 * valid.hrs_new.sum() / valid.cycle_time_hrs.sum(), 2),
            "external_wait_pct": round(100 * (valid.hrs_awaiting_vendor + valid.hrs_awaiting_other).sum() / valid.cycle_time_hrs.sum(), 2),
            "phone_pct": round(100 * tickets.contact_type.str.lower().eq("phone").mean(), 2),
            "reassigned_tickets_count": int(valid["is_reassigned"].sum()),
            "reassigned_rate_pct": round(float(valid["is_reassigned"].mean() * 100.0), 2),
            "sla_breach_tickets_count": int(valid["sla_breached"].sum()),
            "sla_breach_rate_pct": round(float(valid["sla_breached"].mean() * 100.0), 2),
            "fgr_rate_pct": round(float(valid["is_fgr"].mean() * 100.0), 2),
        }
    )

    if gt_tol or dq["first_pass_no_active"]:
        raise ValueError("Dwell partition failed elapsed-time or state-label checks")
    tickets_out = tickets.reset_index()
    return tickets_out, dq


def run_data_prep(save: bool = True) -> Tuple[pd.DataFrame, pd.DataFrame, Dict[str, Any]]:
    """Execute end-to-end loading, event-interval calculation, and ticket aggregation."""
    ensure_dirs()
    raw_events, dq_events = load_raw_events(RAW_CSV_PATH)
    events = compute_event_intervals(raw_events)
    tickets, dq = build_ticket_table(events, dq_events)

    if save:
        tickets.to_csv(TICKET_SUMMARY_PATH, index=False)
        with open(DATA_QUALITY_PATH, "w", encoding="utf-8") as f:
            json.dump(dq, f, indent=2)

    return events, tickets, dq
