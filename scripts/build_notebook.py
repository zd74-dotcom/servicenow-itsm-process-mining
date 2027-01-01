"""Generate the portfolio-ready Jupyter notebook using nbformat."""
from pathlib import Path
import nbformat as nbf

PROJECT_ROOT = Path(__file__).resolve().parent.parent
NB_PATH = PROJECT_ROOT / "notebooks" / "itsm_process_mining_redesign.ipynb"

nb = nbf.v4.new_notebook()
nb.metadata["kernelspec"] = {
    "display_name": "Python 3",
    "language": "python",
    "name": "python3",
}
nb.metadata["language_info"] = {"name": "python", "version": "3.9"}

cells = [
    nbf.v4.new_markdown_cell(
        """# ServiceNow ITSM Process Mining, NVA Waste Quantification & Workflow Redesign

**Dataset:** [Incident Event Log Dataset (ServiceNow)](https://www.kaggle.com/datasets/mexwell/incident-event-log-dataset) (UCI ML Repository #498) — **141,712 event rows** across **24,918 unique IT incidents** (36 attributes).

### Executive Objective
This notebook translates raw ServiceNow audit logs into an **end-to-end operations analytics & workflow redesign case study**:
1. **Swimlane Process Map:** Trace tickets across `End User / Caller`, `Service Desk / Intake (L1)`, `Support Groups (L2/L3)`, and `External Vendor / Problem Mgmt` using directly-follows transitions and ping-pong handoffs.
2. **Non-Value-Added (NVA) Waste Quantification:** Measure reassignment ping-pong (`reassignment_count`), rework loops (`reopen_count`), and waiting/queue waste (`New`, `Awaiting User Info`, `Awaiting Vendor`) vs. first-pass active work (**Process Cycle Efficiency / PCE**).
3. **Cycle Time & Redesign Model:** Isolate extra hours per reassignment/wait/reopen using HC3-robust OLS & Log-Linear regressions, then simulate a redesigned workflow (auto-routing cap `≤ 1` + user nudges + vendor escalations + QA gate) with **1,000-iteration bootstrap 95% confidence intervals**.
4. **Operational Dashboard KPIs:** Report **Throughput**, **Utilization** (weekly active load ÷ historical P90 capacity AND time-based PCE), and **Defect Rates** (SLA breach rate & reopen rate).
"""
    ),
    nbf.v4.new_code_cell(
        """import sys
from pathlib import Path
import json
import numpy as np
import pandas as pd
from IPython.display import display, Image

# Resolve project root cleanly whether executed from notebooks/ or repo root
CWD = Path.cwd()
PROJECT_ROOT = CWD.parent if CWD.name == "notebooks" else CWD
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.data_loader import run_data_prep
from src.process_mining import run_process_mining
from src.nva_analysis import run_nva_analysis
from src.redesign_model import run_redesign_model
from src.kpi_engine import run_kpi_engine

print(f"Project root: {PROJECT_ROOT.name}")"""
    ),
    nbf.v4.new_markdown_cell(
        """## 1. Data Loading, ServiceNow Audit Quirks & Exact Dwell-Time Engine

Key real-world ServiceNow nuances handled in `src/data_loader.py`:
- Missing values encoded as `?` are parsed as `NaN` (notably `caused_by` 99.98%, `vendor` 99.83%, `cmdb_ci` 99.69%, `problem_id` 98.38%).
- All 5 timestamp columns (`opened_at`, `sys_created_at`, `sys_updated_at`, `resolved_at`, `closed_at`) follow `%d/%m/%Y %H:%M` (0 parse failures).
- **5 rows** carry anomalous `incident_state = -100` (mapped to `Unknown/System`).
- **Auto-close lag (`closed_at - resolved_at`)** has a median of **~5 days (120.6 hrs)**; clipping every dwell interval strictly to `[opened_at, resolved_at]` prevents auto-close administrative lag from inflating resolution cycle time.
- **Exact additive invariant:** Every ticket's mutually exclusive dwell buckets sum to `cycle_time_hrs` with **0.0 hrs** max error across all valid resolved tickets."""
    ),
    nbf.v4.new_code_cell(
        """events, tickets, dq = run_data_prep(save=False)
valid = tickets.loc[tickets["is_valid_resolved"]].copy()

print("=== Data Quality & Granularity Summary ===")
summary_keys = [
    "raw_rows", "raw_columns", "unique_tickets", "valid_resolved_tickets",
    "excluded_missing_resolved_at", "excluded_negative_cycle_time",
    "anomalous_state_minus_100_rows", "duplicate_number_sys_mod_count",
    "made_sla_final_vs_all_match_rate", "dwell_invariant_max_abs_diff_hrs",
    "dwell_invariant_pass_pct", "auto_close_lag_median_hrs",
]
for k in summary_keys:
    print(f"  {k}: {dq[k]}")

print("\\nTop missing columns (%):")
display(pd.Series(dq["top_missing_pct"], name="missing_pct").to_frame().head(10))"""
    ),
    nbf.v4.new_markdown_cell(
        """## 2. Swimlane Process Map, Ping-Pong Handoffs & Top Process Variants"""
    ),
    nbf.v4.new_code_cell(
        """pm = run_process_mining(events, tickets, save=False)

print("Swimlane Node Summary:")
display(pm["swimlane_nodes"])

print("\\nTop 10 Directed Assignment Group Handoffs (Ping-Pong Drivers):")
display(pm["pingpong_directed"].head(10))

print("\\nTop 10 End-to-End Process Variants (Collapsed State Paths):")
display(pm["variants"].head(10))

fig_sw = PROJECT_ROOT / "reports" / "figures" / "01_swimlane_process_map.png"
if fig_sw.exists():
    display(Image(filename=str(fig_sw), width=950))"""
    ),
    nbf.v4.new_markdown_cell(
        """## 3. Non-Value-Added (NVA) Waste Quantification

We quantify all three NVA waste pillars:
1. **Queue / Waiting Waste vs. Active Work (PCE):** Active First-Pass work vs. `New`, `Awaiting User Info`, `Awaiting Vendor`, `Awaiting Problem/Evidence`, and `Rework`.
2. **Reassignment Ping-Pong (`reassignment_count`):** Cycle time, misrouting wait, SLA breach, and reopen escalation as tickets bounce across teams.
3. **Rework Loops (`reopen_count > 0`):** Hours and SLA penalties incurred after a rejected resolution."""
    ),
    nbf.v4.new_code_cell(
        """nva = run_nva_analysis(tickets, save=False)

print(f"Process Cycle Efficiency (First-Pass Active / Total Cycle Time): {nva['waiting']['pce_first_pass_pct']:.2f}%")
print(f"Non-Value-Added (Queue + Wait + Rework) Share: {nva['waiting']['nva_share_pct']:.2f}%")

print("\\nCycle Time Decomposition (All Valid Resolved Tickets):")
display(nva["waiting"]["decomposition"])

print("\\nReassignment Ping-Pong Escalation:")
display(nva["pingpong"]["by_bucket"])

print("\\nReopened vs. Not Reopened Tickets:")
display(nva["rework"]["comparison"][["label", "ticket_count", "median_cycle_hrs", "mean_cycle_hrs", "mean_rework_hrs", "sla_breach_pct"]])

for fn in ["02_nva_cycle_time_waterfall.png", "03_reassignment_pingpong_impact.png"]:
    p = PROJECT_ROOT / "reports" / "figures" / fn
    if p.exists():
        display(Image(filename=str(p), width=920))"""
    ),
    nbf.v4.new_markdown_cell(
        """## 4. Cycle-Time Regression & Defensible Workflow Redesign Model

We triangulate two independent methods:
- **Method A (Econometric Controls):** HC3-robust Linear OLS (P99-winsorized & full sample) and Log-Linear OLS controlling for priority, contact channel, and top incident categories.
- **Method B (Ticket-Level Counterfactual Simulator):** Directly reduces NVA wait/rework and *non-overlapping* excess misrouting wait above `max_reassignments <= 1`, strictly floored at each ticket's observed `hrs_active_first_pass`. Uncertainty is quantified via **1,000-iteration bootstrap 95% confidence intervals**."""
    ),
    nbf.v4.new_code_cell(
        """redesign = run_redesign_model(tickets, n_boot=1000, save=False)

print("=== Controlled OLS Regression (P99 Winsorized, HC3 Robust SEs) ===")
win = redesign["regression_summary"]["ols_winsorized_p99"]
logm = redesign["regression_summary"]["ols_log_linear"]
print(f"n = {win['n_obs']:,} | P99 Cap = {redesign['regression_summary']['p99_winsor_cap_hrs']} hrs | R2 (P99 OLS) = {win['r_squared']} | R2 (Log-Linear) = {logm['r_squared']}")

reg_rows = []
for term in ["reassignment_count", "reopen_count", "has_awaiting_user", "has_awaiting_vendor", "has_awaiting_problem"]:
    w = win["terms"][term]
    l = logm["terms"][term]
    reg_rows.append({
        "driver": term,
        "ols_p99_extra_hrs": w["coef"],
        "ci_95_low": w["ci_low"],
        "ci_95_high": w["ci_high"],
        "log_linear_pct_effect": l["approx_pct_change"],
        "p_value": w["p_value"],
    })
display(pd.DataFrame(reg_rows))

print("\\n=== Counterfactual Redesign Scenarios (1,000-Iter Bootstrap CIs) ===")
display(redesign["scenarios"][[
    "scenario", "mean_cycle_hrs", "median_cycle_hrs",
    "pct_mean_reduction", "pct_mean_ci_low", "pct_mean_ci_high",
    "annualized_hrs_saved", "est_sla_breach_pct", "est_sla_pp_reduction",
]])

fig_rd = PROJECT_ROOT / "reports" / "figures" / "04_redesign_scenarios_ci.png"
if fig_rd.exists():
    display(Image(filename=str(fig_rd), width=950))"""
    ),
    nbf.v4.new_markdown_cell(
        """## 5. Operational Dashboard KPIs: Throughput, Utilization & Defect Rates"""
    ),
    nbf.v4.new_code_cell(
        """kpis = run_kpi_engine(events, tickets, save=False)

print("Headline KPIs:")
display(pd.Series(kpis["headline"], name="value").to_frame())

print("\\nKPIs by Priority:")
display(kpis["priorities"])

print("\\nTop 15 Support Groups Scorecard:")
display(kpis["groups"].loc[kpis["groups"]["assignment_group"] != "Unassigned"].head(15))

for fn in ["05_kpi_throughput_defects_trend.png", "06_group_utilization_defect_matrix.png"]:
    p = PROJECT_ROOT / "reports" / "figures" / fn
    if p.exists():
        display(Image(filename=str(p), width=950))"""
    ),
    nbf.v4.new_markdown_cell(
        """## 6. Executive Recommendations & Interview Talking Points

1. **Fix Intake Routing First (Highest Leverage on SLA & Cycle Time):** Nearly half of resolved incidents are reassigned at least once, and multi-hop tickets (`≥2`) incur steeply higher cycle times and SLA breaches. Deploying rule/ML intake classification on `category`, `subcategory`, and `u_symptom` to cap reassignments at `≤1` addresses the core ping-pong loop.
2. **Eliminate Passive Waiting in `Awaiting User Info` (Largest Single NVA Bucket):** Nearly 30% of all elapsed resolution hours sit idle waiting for caller input. Mandatory intake symptom checklists + automated 24h/48h follow-up nudges shrink idle wait without adding analyst headcount.
3. **Prioritize Critical/High SLA Governance:** Over **98% of P1 Critical and P2 High** tickets breached SLA (`made_sla = False`), signaling urgent need for priority-tiered triage alerts, swarm escalation, and SLA target calibration.
4. **Target Rework & Overloaded Groups:** Deploy pre-closure QA checklists & KB article prompts in the highest-reopen support groups and rebalance intake load away from groups operating above **85% of historical P90 weekly capacity**.
5. **Interactive Deliverable:** Open `dashboard/index.html` locally in any browser for the full offline interactive Swimlane Map, Sankey flow, NVA diagnostics, and live Redesign Simulator sliders."""
    ),
]

nb.cells = cells
NB_PATH.parent.mkdir(parents=True, exist_ok=True)
with open(NB_PATH, "w", encoding="utf-8") as f:
    nbf.write(nb, f)

print(f"Wrote notebook -> {NB_PATH} ({len(cells)} cells)")
