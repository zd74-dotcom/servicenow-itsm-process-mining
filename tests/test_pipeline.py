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
    TICKET_SUMMARY_PATH,
)
from src.redesign_model import apply_redesign_to_tickets


@pytest.fixture(scope="module")
def dq():
    with open(DATA_QUALITY_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def tickets():
    return pd.read_csv(TICKET_SUMMARY_PATH)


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
    non_null_util = groups["capacity_utilization_pct"].dropna()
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


def test_js_simulator_bins_parity(scenarios):
    html_text = (DASHBOARD_DIR / "index.html").read_text(encoding="utf-8")
    marker = "const D = "
    idx = html_text.index(marker) + len(marker)
    end_idx = html_text.index(";\n\nfunction fmtNum", idx)
    parsed = json.loads(html_text[idx:end_idx])
    bins = parsed["simulator_bins"]
    assert len(bins) >= 100, f"Expected fine micro-cohorts, got {len(bins)}"

    def eval_bins(cap, route_eff, user_red, vendor_red, rework_red):
        base_sum = 0.0
        total_save = 0.0
        for b in bins:
            base_sum += b["sum_ct"]
            direct = b["sum_user"] * user_red + b["sum_vendor"] * vendor_red + b["sum_rework"] * rework_red
            nva_pool = max(b["sum_ct"] - b["sum_va"], 0.0)
            rem = max(0.0, min(1.0, (nva_pool - direct) / nva_pool)) if nva_pool > 0 else 0.0
            ex = (b["avg_re"] - cap) / max(b["avg_re"], 1.0) if (cap is not None and b["avg_re"] > cap) else 0.0
            s_r = b["sum_misroute"] * ex * route_eff * rem if (cap is not None and route_eff > 0) else 0.0
            total_save += min(direct + s_r, nva_pool)
        return (total_save / base_sum) * 100.0

    by_key = scenarios.set_index("key")
    checks = [
        ("lever_routing", (1, 0.80, 0.0, 0.0, 0.0)),
        ("lever_user_nudge", (None, 0.0, 0.40, 0.0, 0.0)),
        ("combined_conservative", (1, 0.60, 0.25, 0.15, 0.20)),
        ("combined_base", (1, 0.80, 0.40, 0.25, 0.35)),
        ("combined_optimistic", (1, 0.95, 0.55, 0.35, 0.50)),
    ]
    for key, args in checks:
        js_pct = eval_bins(*args)
        py_pct = float(by_key.loc[key, "pct_mean_reduction"])
        assert abs(js_pct - py_pct) < 0.05, f"Parity drift on {key}: js={js_pct:.3f}% vs py={py_pct:.3f}%"
