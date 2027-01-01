"""Automated verification suite for ServiceNow ITSM Process Mining & Redesign."""
import json
from pathlib import Path
import sys

import numpy as np
import pandas as pd
import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import (
    DASHBOARD_ASSETS_DIR,
    DASHBOARD_DIR,
    DATA_PROCESSED_DIR,
    DATA_QUALITY_PATH,
    EXECUTIVE_SUMMARY_PATH,
    FIGURES_DIR,
    REDESIGN_SCENARIOS,
    TICKET_SUMMARY_PATH,
)
from src.redesign_model import apply_redesign_to_tickets
from src.data_loader import compute_event_intervals, load_raw_events, reminder_tail
from src.triage import PROXY_HOURS, build_triage, post_trigger_hours


@pytest.fixture(scope="module")
def dq():
    with open(DATA_QUALITY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def tickets():
    return pd.read_csv(TICKET_SUMMARY_PATH, parse_dates=["opened_at", "resolved_at", "closed_at"])


@pytest.fixture(scope="module")
def scenarios():
    return pd.read_csv(DATA_PROCESSED_DIR / "redesign_scenarios.csv")


@pytest.fixture(scope="module")
def exec_summary():
    with open(EXECUTIVE_SUMMARY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def test_raw_dataset_scale(dq):
    assert dq["raw_rows"] > 140_000
    assert dq["unique_tickets"] > 24_000
    assert dq["valid_resolved_tickets"] > 23_000


def test_timestamp_parse_quality(dq):
    for col, stats in dq["timestamp_parse_quality"].items():
        assert stats["failed_parse"] == 0, f"Unexpected parse failures in {col}"


def test_dwell_time_nonnegative_and_exact_invariant(tickets):
    valid = tickets.loc[tickets["is_valid_resolved"]].copy()
    assert (valid["cycle_time_hrs"] >= 0).all()
    dwell_cols = [
        "hrs_new",
        "hrs_active_first_pass",
        "hrs_awaiting_user",
        "hrs_awaiting_vendor",
        "hrs_awaiting_other",
        "hrs_rework",
        "hrs_administrative",
    ]
    for c in dwell_cols:
        assert (valid[c] >= 0).all(), f"Negative dwell found in {c}"
    reconstructed = valid[dwell_cols].sum(axis=1)
    max_diff = float((reconstructed - valid["cycle_time_hrs"]).abs().max())
    assert max_diff < 1e-4, f"Additive dwell invariant violated: max diff={max_diff}"


def test_redesign_ticket_bounds(tickets):
    valid = tickets.loc[tickets["is_valid_resolved"]].copy()
    redesigned = apply_redesign_to_tickets(
        valid,
        max_reassignments=1,
        routing_capture_eff=0.80,
        user_wait_reduction=0.40,
        vendor_wait_reduction=0.25,
        rework_reduction=0.35,
    )
    baseline = valid["cycle_time_hrs"].values
    va_floor = valid["hrs_active_first_pass"].values
    assert np.all(redesigned <= baseline + 1e-9), "Redesigned cycle time exceeded baseline"
    assert np.all(redesigned >= va_floor - 1e-9), "Redesigned cycle time fell below VA active floor"


def test_redesign_scenario_ordering_and_ci(scenarios):
    by_key = scenarios.set_index("key")
    base_pct = float(by_key.loc["combined_base", "pct_mean_reduction"])
    cons_pct = float(by_key.loc["combined_conservative", "pct_mean_reduction"])
    opt_pct = float(by_key.loc["combined_optimistic", "pct_mean_reduction"])
    assert 0 < cons_pct < base_pct < opt_pct < 100

    for lever_key in ["lever_routing", "lever_user_nudge", "lever_vendor", "lever_rework"]:
        assert base_pct > float(by_key.loc[lever_key, "pct_mean_reduction"])

    for _, row in scenarios.iterrows():
        assert row["pct_mean_ci_low"] <= row["pct_mean_reduction"] <= row["pct_mean_ci_high"]
        assert row["pct_median_ci_low"] <= row["pct_median_reduction"] <= row["pct_median_ci_high"]


def test_kpi_bounds(exec_summary):
    hl = exec_summary["headline_kpis"]
    for pct_key in ["pce_first_pass_pct", "sla_breach_pct", "reopen_rate_pct", "fgr_rate_pct", "reassigned_pct"]:
        assert 0.0 <= hl[pct_key] <= 100.0, f"Out-of-bounds KPI {pct_key}={hl[pct_key]}"

    weekly = pd.read_csv(DATA_PROCESSED_DIR / "weekly_kpis.csv")
    assert (weekly["tickets_opened"] >= 0).all()
    assert (weekly["tickets_resolved"] >= 0).all()

    groups = pd.read_csv(DATA_PROCESSED_DIR / "group_kpis.csv")
    non_null_util = groups["throughput_ratio_pct"].dropna()
    assert (non_null_util >= 0).all()


def test_artifacts_exist_and_nonempty():
    expected_figs = [
        "01_swimlane_process_map.png",
        "02_nva_cycle_time_waterfall.png",
        "03_reassignment_pingpong_impact.png",
        "04_redesign_scenarios_ci.png",
        "05_kpi_throughput_defects_trend.png",
        "06_group_utilization_defect_matrix.png",
    ]
    for fn in expected_figs:
        p = FIGURES_DIR / fn
        assert p.exists() and p.stat().st_size > 15_000, f"Missing or tiny figure: {p}"

    dash = DASHBOARD_DIR / "index.html"
    assert dash.exists() and dash.stat().st_size > 3_000_000, f"Expected self-contained dashboard >3MB, got {dash.stat().st_size if dash.exists() else 0}"
    assert not (DASHBOARD_ASSETS_DIR / "plotly.min.js").exists(), "Duplicate unreferenced dashboard/assets/plotly.min.js should stay removed"
    assert EXECUTIVE_SUMMARY_PATH.exists() and EXECUTIVE_SUMMARY_PATH.stat().st_size > 1_000

    # Ensure no invalid NaN / Infinity JSON literals leaked into embedded dashboard data
    html_text = dash.read_text(encoding="utf-8")
    marker = "const D = "
    idx = html_text.index(marker) + len(marker)
    end_idx = html_text.index(";\n\nfunction fmtNum", idx)
    parsed = json.loads(html_text[idx:end_idx])
    assert "headline" in parsed and "simulator_bins" in parsed and len(parsed["simulator_bins"]) > 0


@pytest.fixture(scope="module")
def events():
    raw, _ = load_raw_events()
    return compute_event_intervals(raw)


@pytest.fixture(scope="module")
def payload():
    html = (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
    body = html.rsplit("const D = ", 1)[1].split(";\n\nfunction fmtNum", 1)[0]
    return json.loads(body)


def test_dashboard_and_model_agree(payload, scenarios, tickets):
    valid = tickets.loc[tickets.is_valid_resolved]
    bins = pd.DataFrame(payload["simulator_bins"])
    assert bins.n.sum() == len(valid)
    assert set(bins.reassignment_count) == set(valid.reassignment_count)
    assert len(bins) == valid.reassignment_count.nunique()
    assert payload["presets"] == REDESIGN_SCENARIOS
    by_key = scenarios.set_index("key")
    cases = [*REDESIGN_SCENARIOS,
             dict(key="custom", max_reassignments=3, routing_capture_eff=0.7,
                  user_wait_reduction=0.35, vendor_wait_reduction=0.2, rework_reduction=0.45)]
    for sc in cases:
        args = {k: v for k, v in sc.items() if k not in {"key", "description", "name"}}
        remaining = apply_redesign_to_tickets(valid, **args)
        cap = sc["max_reassignments"]
        excess = 0 if cap is None else (
            (bins.reassignment_count - cap).clip(lower=0) / bins.reassignment_count.clip(lower=1)
        )
        saved = (bins.sum_routing * excess * sc["routing_capture_eff"]
                 + bins.sum_user * sc["user_wait_reduction"]
                 + bins.sum_vendor * sc["vendor_wait_reduction"]
                 + bins.sum_rework * sc["rework_reduction"]).sum()
        assert saved == pytest.approx((valid.cycle_time_hrs.to_numpy() - remaining).sum(), abs=1e-6)
        if sc["key"] != "custom":
            row = by_key.loc[sc["key"]]
            assert saved == pytest.approx(row.total_hrs_saved, abs=0.0501)
            assert 100 * saved / bins.sum_ct.sum() == pytest.approx(row.pct_mean_reduction, abs=0.0051)


def test_only_recorded_active_counts(events, tickets, dq):
    valid = tickets.loc[tickets.is_valid_resolved]
    e = events.loc[events.number.isin(valid.number)]
    assert e.loc[e.dwell_bucket.eq("active_first_pass"), "incident_state"].eq("Active").all()
    assert e.loc[e.incident_state.isin(["Closed", "Resolved", "Unknown/System"]),
                 "dwell_bucket"].eq("administrative").all()
    assert e.loc[e.dwell_bucket.eq("rework"), "is_rework_interval"].all()
    assert not (valid.hrs_active_first_pass.gt(0) & ~valid.visited_active).any()
    assert dq["first_pass_no_active"] == 0
    assert valid.hrs_administrative.sum() > 50_000


def test_counter_is_not_group_transfer(events, tickets, dq):
    valid = tickets.loc[tickets.is_valid_resolved].set_index("number")
    known = events.groupby("number").assignment_group.nunique().reindex(valid.index)
    assert valid.is_reassigned.sum() == dq["reassigned_tickets_count"] == 11_359
    assert valid.has_group_transfer.sum() == dq["group_transfer_tickets"] == 9_571
    assert (valid.has_group_transfer == known.gt(1)).all()
    assert known.eq(0).sum() == dq["no_known_group"]
    assert valid.missing_group_events.gt(0).sum() == dq["partial_group_records"]


def test_reminder_clock_does_not_reset_on_updates():
    base = pd.Timestamp("2020-01-01")
    def stamps(offsets):
        return base + pd.to_timedelta(offsets, unit="h")
    e = pd.DataFrame({
        "number": ["A", "A", "A", "A", "B"],
        "dwell_bucket": ["awaiting_user", "awaiting_user", "active_first_pass",
                         "awaiting_user", "awaiting_user"],
        "sys_updated_at": stamps([2, 12, 33, 34, 0]),
        "interval_start": stamps([0, 12, 33, 34, 0]),
        "interval_end": stamps([12, 33, 34, 59, 24]),
        "dwell_hrs_res": [12, 21, 1, 25, 24],
    })
    assert reminder_tail(e).tolist() == [0, 7, 0, 1, 0]


def test_trigger_intersection_handles_missing_and_partial_interval():
    start = pd.Timestamp("2016-01-01")
    e = pd.DataFrame({"number": ["A", "A", "A", "B"],
                      "interval_end": start + pd.to_timedelta([3, 9, 14, 19], unit="h"),
                      "dwell_hrs_res": [3, 6, 5, 19]})
    trigger = pd.Series({"A": start + pd.Timedelta(hours=5)})
    assert post_trigger_hours(e, trigger).tolist() == [0, 4, 5, 0]


def test_savings_are_disjoint(events, tickets):
    route = events.routing_eligible_hrs.gt(0)
    assert events.loc[route, "dwell_bucket"].isin(["new", "awaiting_other"]).all()
    assert events.loc[route, "assignment_group"].notna().all()
    assert events.loc[route, "is_pre_resolving_group"].all()
    assert events.loc[events.reminder_eligible_hrs.gt(0), "dwell_bucket"].eq("awaiting_user").all()
    valid = tickets.loc[tickets.is_valid_resolved]
    remaining = apply_redesign_to_tickets(valid, 0, 1, 1, 1, 1)
    protected = (valid.hrs_active_first_pass + valid.hrs_administrative
                 + valid.hrs_awaiting_user - valid.reminder_eligible_hrs)
    assert (remaining >= protected - 1e-8).all()
    assert valid.loc[~valid.has_group_transfer, "routing_eligible_hrs"].eq(0).all()


@pytest.mark.parametrize("cap,rate", [(-1, 0.4), (0.2, 0.4), (1, -0.1), (1, 1.1), (None, np.nan)])
def test_reject_invalid_simulator_parameters(tickets, cap, rate):
    with pytest.raises(ValueError):
        apply_redesign_to_tickets(tickets.iloc[:1], cap, 0, rate, 0, 0)


def test_replay_from_raw_events(events, tickets, exec_summary, payload):
    valid = tickets.loc[tickets.is_valid_resolved]
    replay = build_triage(events, tickets)
    assert replay == exec_summary["triage"] == payload["triage"]
    assert replay == json.loads((PROJECT_ROOT / "reports" / "triage_replay.json").read_text())
    assert replay["user_wait_tickets"] == 5417
    u, r = replay["urgent"], replay["routine"]
    assert u["final"] == 678 and u["escalated"] == 250 and u["at_intake"] == 428
    assert u["ever_urgent"] + r["tickets"] == len(valid)
    assert r["eligible"] == 3785 and r["eligible_episodes"] == 3902
    assert [row["crossings"] for row in u["cases"]] == [101, 85, 77, 75]
    assert all(row["at_intake"] + row["escalated"] == row["crossings"] for row in u["cases"])
    times = [step["hours"] for step in replay["timeline"]]
    assert len(times) == len(set(times)) == 5 and times[0] == 0 and times == sorted(times)
    assert u["proxy_hours"] == PROXY_HOURS


def test_strict_replay_at_event_level(events, tickets, exec_summary):
    # Calculate directly from intervals, independent of the vectorized replay.
    urgent = tickets.loc[tickets.is_valid_resolved & tickets.priority.isin(PROXY_HOURS)].set_index("number")
    counts = {"at_intake": 0, "escalated": 0}
    for number, group in events[events.number.isin(urgent.index)].groupby("number"):
        row = urgent.loc[number]
        limit = PROXY_HOURS[row.priority]
        if not row.sla_breached or row.cycle_time_hrs <= limit:
            continue
        first = group.loc[group.priority.isin(PROXY_HOURS), "sys_updated_at"].min()
        saved = 0.0
        for event in group.itertuples():
            if event.interval_end <= first:
                continue
            hours = max(0.0, (event.interval_end - max(first, event.interval_start)).total_seconds() / 3600)
            if event.dwell_bucket == "new":
                saved += 0.85 * hours
            elif (event.dwell_bucket == "awaiting_other" and row.distinct_groups_touched > 1
                  and pd.notna(event.assignment_group) and event.is_pre_resolving_group):
                saved += 0.8 * hours
        if row.cycle_time_hrs - saved <= limit + 1e-10:
            counts["at_intake" if row.initial_priority in PROXY_HOURS else "escalated"] += 1
    last = exec_summary["triage"]["urgent"]["cases"][-1]
    assert counts == {key: last[key] for key in counts}


def test_calendar_weeks_and_group_ratios(tickets):
    weeks = pd.read_csv(DATA_PROCESSED_DIR / "weekly_kpis.csv", parse_dates=["week_start"])
    assert weeks.week_start.diff().dropna().eq(pd.Timedelta(days=7)).all()
    assert weeks.tickets_opened.sum() == len(tickets)
    assert weeks.tickets_resolved.sum() == tickets.is_valid_resolved.sum()
    assert weeks.is_partial_week.iloc[[0, -1]].all()
    valid = tickets[tickets.is_valid_resolved & tickets.resolved_week.isin(weeks.loc[~weeks.is_partial_week, "week_str"])]
    resolved = valid.groupby(["final_assignment_group", "resolved_week"]).size()
    ratio = 100 * resolved.groupby(level=0).mean() / resolved.groupby(level=0).quantile(.9)
    groups = pd.read_csv(DATA_PROCESSED_DIR / "group_kpis.csv").set_index("assignment_group")
    values = groups.throughput_ratio_pct.dropna()
    np.testing.assert_allclose(values, ratio.reindex(values.index), atol=0.0051, rtol=0)


def test_report_notebook_and_dashboard_share_release(payload, exec_summary):
    import nbformat
    assert payload["headline"] == exec_summary["headline_kpis"]
    assert payload["redesign_scenarios"] == exec_summary["redesign_highlights"]["all_scenarios"]
    for filename in ("README.md", "reports/itsm_executive_report.md"):
        text = (PROJECT_ROOT / filename).read_text(encoding="utf-8")
        assert f"{payload['dq']['user_wait_pct']:.2f}%" in text
        assert f"{payload['triage']['urgent']['escalated']:,}" in text
    doc = nbformat.read(PROJECT_ROOT / "notebooks" / "itsm_process_mining_redesign.ipynb", as_version=4)
    nbformat.validate(doc)
    code = [c for c in doc.cells if c.cell_type == "code"]
    assert len(code) >= 5 and all(c.execution_count for c in code)
    output = [item for cell in code for item in cell.outputs]
    assert not any(item.output_type == "error" for item in output)
    streams = " ".join(item.text for item in output if item.output_type == "stream")
    assert f"{exec_summary['redesign_highlights']['base']['pct_mean_reduction']:.2f}%" in streams
    assert f"{payload['headline']['valid_resolved_tickets']:,}" in streams


def test_workflow_diagram_is_shared_by_readme_and_dashboard():
    from xml.etree import ElementTree
    diagram = (FIGURES_DIR / "workflow_changes.svg").read_text(encoding="utf-8")
    root = ElementTree.fromstring(diagram)
    text = " ".join(root.itertext())
    for label in ["Still waiting at hour 24", "First P1 or P2 event", "Record owner acknowledgment"]:
        assert label in text
    assert diagram in (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
    assert "reports/figures/workflow_changes.svg" in (PROJECT_ROOT / "README.md").read_text()
