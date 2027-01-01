"""Process mining engine: Directly-Follows Graph, Swimlane Map, Ping-Pong pairs, and Variants."""
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

from .config import DATA_PROCESSED_DIR, SWIMLANE_ORDER, ensure_dirs


def _classify_transition(src: str, dst: str) -> str:
    """Classify a state-to-state transition for process-mining interpretation."""
    waiting = {"Awaiting User Info", "Awaiting Vendor", "Awaiting Problem", "Awaiting Evidence"}
    if src == dst:
        return "Self-Update"
    if src == "Resolved" and dst != "Closed":
        return "Rework Loop"
    if dst in waiting:
        return "Waiting Handoff"
    if src in waiting and dst in {"Active", "New"}:
        return "Resume from Wait"
    if src == "Active" and dst == "New":
        return "Reassignment/Loop"
    if (src == "New" and dst in {"Active", "Resolved", "Closed"}) or (
        src == "Active" and dst in {"Resolved", "Closed"}
    ) or (src == "Resolved" and dst == "Closed"):
        return "Forward Progress"
    return "Other Transition"


def compute_state_transitions(events: pd.DataFrame) -> pd.DataFrame:
    """Compute Directly-Follows Graph (DFG) edges across consecutive incident_state changes."""
    ev = events[["number", "event_idx", "incident_state", "swimlane", "dwell_hrs_res"]].copy()
    ev["next_state"] = ev.groupby("number", sort=False)["incident_state"].shift(-1)
    ev["next_swimlane"] = ev.groupby("number", sort=False)["swimlane"].shift(-1)

    edges = ev.dropna(subset=["next_state"]).copy()
    edges["transition_type"] = [
        _classify_transition(s, d) for s, d in zip(edges["incident_state"].values, edges["next_state"].values)
    ]

    # Collapse self-updates for the DFG flow view (keep counts separately if needed)
    dfg = (
        edges.groupby(["incident_state", "next_state", "transition_type"], as_index=False)
        .agg(
            transition_count=("number", "size"),
            unique_tickets=("number", "nunique"),
            mean_dwell_hrs=("dwell_hrs_res", "mean"),
            median_dwell_hrs=("dwell_hrs_res", "median"),
            total_dwell_hrs=("dwell_hrs_res", "sum"),
        )
        .rename(columns={"incident_state": "source_state", "next_state": "target_state"})
    )

    total_tickets = max(int(events["number"].nunique()), 1)
    dfg["pct_of_tickets"] = (dfg["unique_tickets"] / total_tickets * 100.0).round(2)
    dfg["mean_dwell_hrs"] = dfg["mean_dwell_hrs"].round(2)
    dfg["median_dwell_hrs"] = dfg["median_dwell_hrs"].round(2)
    dfg["total_dwell_hrs"] = dfg["total_dwell_hrs"].round(1)
    dfg = dfg.sort_values("transition_count", ascending=False).reset_index(drop=True)
    return dfg


def compute_swimlane_summary(events: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Compute node stats per swimlane and cross-lane handoff edges."""
    total_tickets = max(int(events["number"].nunique()), 1)

    # Node metrics per (swimlane, incident_state) and aggregated per swimlane
    lane_nodes = (
        events.groupby("swimlane", as_index=False)
        .agg(
            event_count=("number", "size"),
            unique_tickets=("number", "nunique"),
            total_dwell_hrs=("dwell_hrs_res", "sum"),
        )
    )
    lane_ticket_dwell = (
        events.groupby(["swimlane", "number"], as_index=False)["dwell_hrs_res"].sum()
        .groupby("swimlane", as_index=False)
        .agg(
            median_ticket_hrs=("dwell_hrs_res", "median"),
            mean_ticket_hrs=("dwell_hrs_res", "mean"),
        )
    )
    lane_nodes = lane_nodes.merge(lane_ticket_dwell, on="swimlane", how="left")
    lane_nodes["pct_of_tickets"] = (lane_nodes["unique_tickets"] / total_tickets * 100.0).round(2)
    lane_nodes["order"] = lane_nodes["swimlane"].map({name: i for i, name in enumerate(SWIMLANE_ORDER)})
    lane_nodes = lane_nodes.sort_values("order").drop(columns=["order"]).reset_index(drop=True)

    # Cross-lane edges (plus within-Support-Groups reassignment handoffs)
    ev = events[["number", "swimlane", "incident_state", "assignment_group", "dwell_hrs_res"]].copy()
    g = ev.groupby("number", sort=False)
    ev["next_swimlane"] = g["swimlane"].shift(-1)
    ev["next_state"] = g["incident_state"].shift(-1)
    ev["next_group"] = g["assignment_group"].shift(-1)

    trans = ev.dropna(subset=["next_swimlane"]).copy()
    is_cross_lane = trans["swimlane"] != trans["next_swimlane"]
    is_group_handoff = (
        (trans["swimlane"] == trans["next_swimlane"])
        & trans["assignment_group"].notna()
        & trans["next_group"].notna()
        & (trans["assignment_group"] != trans["next_group"])
    )
    trans = trans.loc[is_cross_lane | is_group_handoff].copy()
    trans["handoff_label"] = np.where(
        is_cross_lane.loc[trans.index],
        trans["swimlane"] + " -> " + trans["next_swimlane"],
        trans["swimlane"] + " (Group Reassignment Loop)",
    )
    trans["is_rework"] = (trans["incident_state"] == "Resolved") & (trans["next_state"] != "Closed")

    lane_edges = (
        trans.groupby(["swimlane", "next_swimlane", "handoff_label"], as_index=False)
        .agg(
            handoff_count=("number", "size"),
            unique_tickets=("number", "nunique"),
            rework_count=("is_rework", "sum"),
            median_prior_dwell_hrs=("dwell_hrs_res", "median"),
            mean_prior_dwell_hrs=("dwell_hrs_res", "mean"),
        )
        .rename(columns={"swimlane": "source_lane", "next_swimlane": "target_lane"})
    )
    lane_edges["pct_of_tickets"] = (lane_edges["unique_tickets"] / total_tickets * 100.0).round(2)
    lane_edges = lane_edges.sort_values("handoff_count", ascending=False).reset_index(drop=True)
    return lane_nodes, lane_edges


def compute_pingpong_pairs(events: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Identify directed assignment-group handoffs and bidirectional ping-pong loops."""
    ev = events[["number", "assignment_group", "dwell_hrs_res", "sys_updated_at"]].copy()
    ev["prev_group"] = ev.groupby("number", sort=False)["assignment_group"].shift(1)
    changes = ev.loc[
        ev["assignment_group"].notna()
        & ev["prev_group"].notna()
        & (ev["assignment_group"] != ev["prev_group"])
    ].copy()
    changes.rename(columns={"prev_group": "from_group", "assignment_group": "to_group"}, inplace=True)

    directed = (
        changes.groupby(["from_group", "to_group"], as_index=False)
        .agg(
            handoff_count=("number", "size"),
            unique_tickets=("number", "nunique"),
        )
        .sort_values("handoff_count", ascending=False)
        .reset_index(drop=True)
    )

    # Bidirectional ping-pong pairs (A <-> B)
    g1 = np.minimum(changes["from_group"].values, changes["to_group"].values)
    g2 = np.maximum(changes["from_group"].values, changes["to_group"].values)
    changes["group_a"] = g1
    changes["group_b"] = g2
    changes["a_to_b"] = (changes["from_group"] == changes["group_a"]).astype(int)
    changes["b_to_a"] = (changes["from_group"] == changes["group_b"]).astype(int)

    bidir = (
        changes.groupby(["group_a", "group_b"], as_index=False)
        .agg(
            total_handoffs=("number", "size"),
            a_to_b_count=("a_to_b", "sum"),
            b_to_a_count=("b_to_a", "sum"),
            unique_tickets=("number", "nunique"),
        )
    )
    bidir["true_bidirectional_min"] = np.minimum(bidir["a_to_b_count"], bidir["b_to_a_count"])
    bidir = bidir.sort_values("total_handoffs", ascending=False).reset_index(drop=True)

    # Feeder groups (outbound reassignment count)
    outbound = (
        changes.groupby("from_group", as_index=False)
        .agg(outbound_handoffs=("number", "size"), tickets_handed_off=("number", "nunique"))
        .sort_values("outbound_handoffs", ascending=False)
        .reset_index(drop=True)
    )
    return {
        "directed_handoffs": directed,
        "bidirectional_pairs": bidir,
        "outbound_feeders": outbound,
    }


def compute_process_variants(events: pd.DataFrame, tickets: pd.DataFrame, top_n: int = 12) -> pd.DataFrame:
    """Extract collapsed state-path process variants and join with ticket KPIs."""
    # Keep only rows where incident_state changes from previous event in the same ticket
    ev = events[["number", "incident_state"]].copy()
    prev_state = ev.groupby("number", sort=False)["incident_state"].shift(1)
    compressed = ev.loc[ev["incident_state"] != prev_state]

    variant_series = (
        compressed.groupby("number", sort=False)["incident_state"]
        .agg(lambda s: " -> ".join(s.tolist()))
        .rename("variant")
    )

    valid = tickets.loc[tickets["is_valid_resolved"]].merge(
        variant_series, on="number", how="left"
    )
    valid["variant"] = valid["variant"].fillna("Unknown")

    summary = (
        valid.groupby("variant", as_index=False)
        .agg(
            ticket_count=("number", "count"),
            median_cycle_hrs=("cycle_time_hrs", "median"),
            mean_cycle_hrs=("cycle_time_hrs", "mean"),
            sla_breach_pct=("sla_breached", lambda s: float(s.mean() * 100.0)),
            reopen_pct=("is_reopened", lambda s: float(s.mean() * 100.0)),
            avg_reassignments=("reassignment_count", "mean"),
        )
        .sort_values("ticket_count", ascending=False)
        .reset_index(drop=True)
    )
    total = max(int(valid.shape[0]), 1)
    summary["ticket_share_pct"] = (summary["ticket_count"] / total * 100.0).round(2)
    summary["cumulative_share_pct"] = summary["ticket_share_pct"].cumsum().round(2)
    for c in ["median_cycle_hrs", "mean_cycle_hrs", "sla_breach_pct", "reopen_pct", "avg_reassignments"]:
        summary[c] = summary[c].round(2)
    return summary.head(top_n).copy()


def run_process_mining(
    events: pd.DataFrame,
    tickets: pd.DataFrame,
    save: bool = True,
) -> Dict[str, Any]:
    """Run all process mining analyses and persist CSV outputs."""
    ensure_dirs()
    dfg = compute_state_transitions(events)
    lane_nodes, lane_edges = compute_swimlane_summary(events)
    pingpong = compute_pingpong_pairs(events)
    variants = compute_process_variants(events, tickets, top_n=12)

    if save:
        dfg.to_csv(DATA_PROCESSED_DIR / "state_transitions.csv", index=False)
        lane_nodes.to_csv(DATA_PROCESSED_DIR / "swimlane_nodes.csv", index=False)
        lane_edges.to_csv(DATA_PROCESSED_DIR / "swimlane_edges.csv", index=False)
        pingpong["directed_handoffs"].head(100).to_csv(DATA_PROCESSED_DIR / "pingpong_pairs.csv", index=False)
        pingpong["bidirectional_pairs"].head(50).to_csv(DATA_PROCESSED_DIR / "pingpong_bidirectional.csv", index=False)
        variants.to_csv(DATA_PROCESSED_DIR / "process_variants.csv", index=False)

    return {
        "dfg": dfg,
        "swimlane_nodes": lane_nodes,
        "swimlane_edges": lane_edges,
        "pingpong_directed": pingpong["directed_handoffs"],
        "pingpong_bidirectional": pingpong["bidirectional_pairs"],
        "outbound_feeders": pingpong["outbound_feeders"],
        "variants": variants,
    }
