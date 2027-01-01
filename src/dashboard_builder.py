"""Self-contained interactive HTML5 executive dashboard (works completely offline)."""
import json
import math
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
import plotly

from .config import DASHBOARD_DIR, ensure_dirs


def _sanitize_for_json(obj: Any) -> Any:
    """Recursively replace NaN/Inf/numpy scalars so embedded JSON is strictly valid."""
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_sanitize_for_json(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        v = float(obj)
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, 4)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp,)):
        return obj.strftime("%Y-%m-%d")
    return obj


def _locate_plotly_js() -> Path:
    """Locate local plotly.min.js inside the installed plotly package for direct inlining."""
    ensure_dirs()
    pkg_dir = Path(plotly.__file__).resolve().parent
    candidates = [
        pkg_dir / "package_data" / "plotly.min.js",
        pkg_dir / "offline" / "plotly.min.js",
    ]
    for src in candidates:
        if src.exists():
            return src
    raise FileNotFoundError(f"Could not locate plotly.min.js under {pkg_dir}")


def build_dashboard_payload(
    pm: Dict[str, Any],
    nva: Dict[str, Any],
    redesign: Dict[str, Any],
    kpis: Dict[str, Any],
    dq: Dict[str, Any],
) -> Dict[str, Any]:
    """Assemble compact, strictly-sanitized JSON payload for the HTML dashboard."""
    dfg = pm["dfg"]
    sankey_df = dfg[(dfg["source_state"] != dfg["target_state"]) & (dfg["transition_count"] >= 40)].head(28)

    wk = kpis["weekly"]
    wk_full = wk.loc[~wk["is_partial_week"]]

    payload = {
        "meta": {
            "title": "ServiceNow ITSM Process Mining & Workflow Redesign",
            "date_range": f"{dq['date_range_opened_min'][:10]} to {dq['date_range_opened_max'][:10]}",
            "observation_days": redesign["observation_days"],
            "annualization_factor": redesign["annualization_factor"],
        },
        "headline": kpis["headline"],
        "dq": {
            "raw_rows": dq["raw_rows"],
            "unique_tickets": dq["unique_tickets"],
            "valid_resolved_tickets": dq["valid_resolved_tickets"],
            "excluded_missing_resolved_at": dq["excluded_missing_resolved_at"],
            "auto_close_lag_median_hrs": dq["auto_close_lag_median_hrs"],
            "reopened_tickets_count": dq["reopened_tickets_count"],
            "reopened_rate_pct": dq["reopened_rate_pct"],
            "reassigned_tickets_count": dq["reassigned_tickets_count"],
            "reassigned_rate_pct": dq["reassigned_rate_pct"],
            "sla_breach_rate_pct": dq["sla_breach_rate_pct"],
            "dwell_invariant_pass_pct": dq["dwell_invariant_pass_pct"],
        },
        "swimlane_nodes": pm["swimlane_nodes"].to_dict(orient="records"),
        "swimlane_edges": pm["swimlane_edges"].head(15).to_dict(orient="records"),
        "sankey_edges": sankey_df[["source_state", "target_state", "transition_count", "transition_type"]].to_dict(orient="records"),
        "pingpong_directed": pm["pingpong_directed"].head(12).to_dict(orient="records"),
        "pingpong_bidirectional": pm["pingpong_bidirectional"].head(10).to_dict(orient="records"),
        "variants": pm["variants"].head(10).to_dict(orient="records"),
        "nva_decomposition": nva["waiting"]["decomposition"].to_dict(orient="records"),
        "nva_pce_priority": nva["waiting"]["by_priority"].to_dict(orient="records"),
        "nva_wait_impact": nva["waiting"]["wait_state_impact"].to_dict(orient="records"),
        "nva_reassignment_buckets": nva["pingpong"]["by_bucket"].to_dict(orient="records"),
        "nva_reassignment_categories": nva["pingpong"]["category_drivers"].head(10).to_dict(orient="records"),
        "nva_rework_groups": nva["rework"]["by_group"].head(10).to_dict(orient="records"),
        "nva_rework_categories": nva["rework"]["by_category"].head(8).to_dict(orient="records"),
        "redesign_scenarios": redesign["scenarios"].to_dict(orient="records"),
        "regression_win": redesign["regression_summary"]["ols_winsorized_p99"],
        "regression_log": redesign["regression_summary"]["ols_log_linear"],
        "sla_thresholds": redesign["sla_thresholds_hrs"],
        "simulator_bins": redesign["simulator_bins"],
        "weekly": wk_full[[
            "week_str", "tickets_opened", "tickets_resolved", "resolved_4wk_avg",
            "opened_4wk_avg", "sla_breach_pct", "reopen_rate_pct", "median_cycle_hrs",
            "pce_pct", "reassigned_pct",
        ]].to_dict(orient="records"),
        "groups": kpis["groups"].loc[kpis["groups"]["assignment_group"] != "Unassigned"].head(20).to_dict(orient="records"),
        "priorities": kpis["priorities"].to_dict(orient="records"),
        "analysts": kpis["analysts"].head(15).to_dict(orient="records"),
    }
    return _sanitize_for_json(payload)


def build_dashboard(
    pm: Dict[str, Any],
    nva: Dict[str, Any],
    redesign: Dict[str, Any],
    kpis: Dict[str, Any],
    dq: Dict[str, Any],
) -> Path:
    """Inline plotly.min.js directly to write a truly single-file dashboard/index.html."""
    plotly_js_path = _locate_plotly_js()
    plotly_inline = plotly_js_path.read_text(encoding="utf-8").replace("</script", "<\\/script")

    payload = build_dashboard_payload(pm, nva, redesign, kpis, dq)
    data_json = json.dumps(payload, allow_nan=False).replace("</", "<\\/")

    header_sub = (
        f"{int(dq['raw_rows']):,} audit events across {int(dq['unique_tickets']):,} tickets "
        f"({int(dq['valid_resolved_tickets']):,} resolved w/ timestamp) &bull; "
        f"{payload['meta']['date_range']} &bull; "
        f"Dwell-time invariant: {dq['dwell_invariant_pass_pct']}% exact"
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>ServiceNow ITSM Process Mining &amp; Workflow Redesign</title>
<style>
  :root {{
    --navy: #1B2A4A;
    --slate: #475569;
    --muted: #64748B;
    --bg: #F1F5F9;
    --card: #FFFFFF;
    --border: #E2E8F0;
    --blue: #2563EB;
    --teal: #0D9488;
    --emerald: #047857;
    --amber: #B45309;
    --coral: #DC2626;
    --purple: #7C3AED;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    background: var(--bg);
    color: #0F172A;
    line-height: 1.45;
  }}
  header {{
    background: linear-gradient(125deg, #0F172A 0%, #1B2A4A 65%, #0D9488 140%);
    color: #FFFFFF;
    padding: 22px 28px 18px;
    box-shadow: 0 2px 10px rgba(15, 23, 42, 0.18);
  }}
  header h1 {{ margin: 0 0 4px; font-size: 22px; font-weight: 700; letter-spacing: -0.02em; }}
  header p {{ margin: 0; font-size: 13px; color: #CBD5E1; }}
  .container {{ max-width: 1380px; margin: 0 auto; padding: 18px 22px 42px; }}
  .js-banner {{
    background: #FEF3C7;
    border: 1px solid #F59E0B;
    color: #92400E;
    padding: 12px 16px;
    border-radius: 8px;
    font-size: 13px;
    font-weight: 600;
    margin-bottom: 16px;
  }}
  .error-note {{
    background: #FEF2F2;
    border: 1px solid #FCA5A5;
    color: #991B1B;
    padding: 10px 12px;
    border-radius: 6px;
    font-size: 12px;
  }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }}
  .kpi-card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 13px 15px;
    box-shadow: 0 1px 3px rgba(15,23,42,0.04);
    border-top: 3px solid var(--blue);
  }}
  .kpi-card.coral {{ border-top-color: var(--coral); }}
  .kpi-card.emerald {{ border-top-color: var(--emerald); }}
  .kpi-card.amber {{ border-top-color: var(--amber); }}
  .kpi-card.teal {{ border-top-color: var(--teal); }}
  .kpi-label {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--slate); font-weight: 600; }}
  .kpi-value {{ font-size: 23px; font-weight: 700; color: var(--navy); margin: 3px 0 2px; }}
  .kpi-sub {{ font-size: 11.5px; color: var(--muted); }}
  .tabs {{
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 16px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 10px;
  }}
  .tab-btn {{
    padding: 9px 16px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--card);
    color: var(--slate);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    transition: all 0.15s ease;
  }}
  .tab-btn:hover {{ background: #F8FAFC; color: var(--navy); }}
  .tab-btn.active {{ background: var(--navy); color: #FFFFFF; border-color: var(--navy); }}
  .tab-panel {{ display: none; }}
  .tab-panel.active {{ display: block; }}
  .grid-2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }}
  .grid-sim {{ display: grid; grid-template-columns: 350px 1fr; gap: 16px; margin-bottom: 16px; }}
  @media (max-width: 980px) {{
    .grid-2, .grid-sim {{ grid-template-columns: 1fr; }}
  }}
  .card {{
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px 18px;
    margin-bottom: 16px;
    box-shadow: 0 1px 3px rgba(15,23,42,0.04);
    min-width: 0;
  }}
  .card h3 {{ margin: 0 0 4px; font-size: 15px; color: var(--navy); }}
  .card .desc {{ margin: 0 0 12px; font-size: 12.2px; color: var(--slate); }}
  .plot-box {{ width: 100%; min-height: 320px; }}
  .table-wrap {{ overflow-x: auto; max-height: 360px; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 12.2px; }}
  th, td {{ text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--border); }}
  th {{ background: #F8FAFC; color: var(--navy); font-weight: 600; position: sticky; top: 0; }}
  td.num, th.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .badge {{
    display: inline-block; padding: 2px 7px; border-radius: 999px; font-size: 10.5px; font-weight: 600; white-space: nowrap;
  }}
  .badge.red {{ background: #FEE2E2; color: #B91C1C; }}
  .badge.green {{ background: #DCFCE7; color: #166534; }}
  .badge.blue {{ background: #DBEAFE; color: #1D4ED8; }}
  .slider-group {{ margin-bottom: 14px; }}
  .slider-group label {{ display: flex; justify-content: space-between; font-size: 12.5px; font-weight: 600; color: var(--navy); margin-bottom: 4px; }}
  .slider-group input[type=range] {{ width: 100%; accent-color: var(--teal); }}
  .slider-group .hint {{ font-size: 11px; color: var(--muted); }}
  .preset-btns {{ display: flex; gap: 6px; margin-bottom: 14px; flex-wrap: wrap; }}
  .preset-btn {{
    padding: 5px 10px; font-size: 11.5px; font-weight: 600; border-radius: 6px;
    border: 1px solid var(--border); background: #F8FAFC; color: var(--navy); cursor: pointer;
  }}
  .preset-btn:hover {{ background: #E2E8F0; }}
  .sim-kpi-row {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 14px; }}
  @media (max-width: 700px) {{ .sim-kpi-row {{ grid-template-columns: repeat(2, 1fr); }} }}
  .sim-kpi {{ background: #F8FAFC; border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; }}
  .sim-kpi .lbl {{ font-size: 11px; color: var(--slate); font-weight: 600; }}
  .sim-kpi .val {{ font-size: 19px; font-weight: 700; color: var(--navy); }}
  .sim-kpi.highlight {{ background: #ECFDF5; border-color: #6EE7B7; }}
  .sim-kpi.highlight .val {{ color: #065F46; }}
  .svg-tooltip {{
    position: fixed; pointer-events: none; background: rgba(15, 23, 42, 0.94); color: white;
    padding: 7px 10px; border-radius: 6px; font-size: 11.5px; display: none; z-index: 9999; max-width: 280px;
    box-shadow: 0 4px 12px rgba(15, 23, 42, 0.25);
  }}
  .filter-bar {{ display: flex; align-items: center; gap: 10px; margin-bottom: 12px; font-size: 13px; flex-wrap: wrap; }}
  .filter-bar select {{
    padding: 6px 10px; border-radius: 6px; border: 1px solid var(--border); background: white; font-size: 12.5px;
  }}
  .footer {{ text-align: center; font-size: 11.5px; color: var(--muted); margin-top: 24px; }}
  button:focus-visible, select:focus-visible, input:focus-visible, .sw-node:focus-visible {{ outline: 2px solid var(--blue); outline-offset: 2px; }}
  @media (max-width: 600px) {{ .kpi-grid, .grid-2 {{ grid-template-columns: 1fr !important; }} .tabs {{ overflow-x: auto; flex-wrap: nowrap; }} .container {{ padding: 12px 10px 24px; }} }}
</style>
</head>
<body>
<div id="tooltip" class="svg-tooltip"></div>
<header>
  <h1>ServiceNow ITSM Process Mining &amp; Workflow Redesign</h1>
  <p id="header-sub">{header_sub}</p>
</header>

<div class="container">
  <div id="js-warning" class="js-banner">
    Interactive charts require JavaScript. Open <code>dashboard/index.html</code> directly in Chrome, Safari, or Edge if your viewer blocks scripts.
  </div>

  <div class="kpi-grid" id="headline-kpis"></div>

  <div class="tabs" role="tablist" aria-label="ServiceNow Dashboard Views">
    <button id="tab-btn-swimlane" class="tab-btn active" role="tab" aria-selected="true" aria-controls="tab-swimlane" tabindex="0" data-tab="swimlane" onclick="switchTab('swimlane', this)">1. Swimlane Process Map</button>
    <button id="tab-btn-nva" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-nva" tabindex="-1" data-tab="nva" onclick="switchTab('nva', this)">2. NVA Waste Diagnostics</button>
    <button id="tab-btn-sim" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-sim" tabindex="-1" data-tab="sim" onclick="switchTab('sim', this)">3. Redesign Simulator</button>
    <button id="tab-btn-kpis" class="tab-btn" role="tab" aria-selected="false" aria-controls="tab-kpis" tabindex="-1" data-tab="kpis" onclick="switchTab('kpis', this)">4. Operational KPIs</button>
  </div>

  <!-- TAB 1: SWIMLANE PROCESS MAP -->
  <div id="tab-swimlane" class="tab-panel active">
    <div class="card">
      <h3>Interactive 4-Lane Swimlane Process Map (As-Is)</h3>
      <p class="desc">Hover any process node for real ticket counts, share of volume, and median dwell hours. Dashed red arcs highlight Non-Value-Added loops (reassignment ping-pong and reopen rework).</p>
      <div id="swimlane-svg-wrap" style="overflow-x:auto;"></div>
    </div>
    <div class="card">
      <h3>State-Transition Flow (Directly-Follows Sankey)</h3>
      <p class="desc">Transitions with &ge; 40 occurrences across 141,712 ServiceNow audit events (excluding self-updates).</p>
      <div id="chart-sankey" class="plot-box" style="height:400px;"></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Top Assignment Group Ping-Pong Pairs (Directed Handoffs)</h3>
        <p class="desc">Highest-volume group-to-group reassignment transitions.</p>
        <div class="table-wrap" id="tbl-pingpong"></div>
      </div>
      <div class="card">
        <h3>Top Process Variants (Collapsed State Paths)</h3>
        <p class="desc">Most frequent end-to-end ticket journeys with median cycle time &amp; SLA breach rate.</p>
        <div class="table-wrap" id="tbl-variants"></div>
      </div>
    </div>
  </div>

  <!-- TAB 2: NVA WASTE DIAGNOSTICS -->
  <div id="tab-nva" class="tab-panel">
    <div class="grid-2">
      <div class="card">
        <h3>Cycle Time Decomposition (Value-Added vs. NVA)</h3>
        <p class="desc">Mean hours per resolved ticket across mutually exclusive resolution-window buckets (sums exactly to baseline mean cycle time).</p>
        <div id="chart-nva-bar" class="plot-box" style="height:350px;"></div>
      </div>
      <div class="card">
        <h3>Process Cycle Efficiency (PCE %) by Priority</h3>
        <p class="desc">Share of elapsed resolution time spent in Active (First-Pass) vs. Waiting/Queue/Rework.</p>
        <div id="chart-pce-prio" class="plot-box" style="height:350px;"></div>
      </div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Reassignment Ping-Pong Escalation</h3>
        <p class="desc">How cycle time and SLA breach rate compound with each additional reassignment.</p>
        <div id="chart-pingpong-esc" class="plot-box" style="height:350px;"></div>
      </div>
      <div class="card">
        <h3>Top Reassignment &amp; Rework Drivers</h3>
        <p class="desc">Categories with highest share of tickets bouncing &ge; 2 times across groups.</p>
        <div id="chart-re-cats" class="plot-box" style="height:350px;"></div>
      </div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Highest Reopen Rate Support Groups (&ge; 100 tickets)</h3>
        <div class="table-wrap" id="tbl-rework-groups"></div>
      </div>
      <div class="card">
        <h3>Waiting State SLA Impact</h3>
        <div class="table-wrap" id="tbl-wait-impact"></div>
      </div>
    </div>
  </div>

  <!-- TAB 3: WORKFLOW REDESIGN SIMULATOR -->
  <div id="tab-sim" class="tab-panel">
    <div class="grid-sim">
      <div class="card">
        <h3>Redesign Lever Controls</h3>
        <p class="desc">Adjust operational levers to model redesigned cycle time in real time (bounded above each ticket's observed Active First-Pass work floor).</p>
        <div class="preset-btns">
          <button class="preset-btn" onclick="applyPreset(null,0,0,0,0)">As-Is</button>
          <button class="preset-btn" onclick="applyPreset(1,60,25,15,20)">Conservative</button>
          <button class="preset-btn" onclick="applyPreset(1,80,40,25,35)">Base (Target)</button>
          <button class="preset-btn" onclick="applyPreset(1,95,55,35,50)">Optimistic</button>
        </div>
        <div class="slider-group">
          <label><span>Max Reassignment Cap</span><span id="lbl-cap">1</span></label>
          <input id="sl-cap" type="range" min="0" max="4" step="1" value="1" oninput="updateSim()" />
          <div class="hint">0 = First-group ideal | 1 = Recommended cap | 4 = Minimal cap</div>
        </div>
        <div class="slider-group">
          <label><span>Auto-Routing Capture %</span><span id="lbl-route">80%</span></label>
          <input id="sl-route" type="range" min="0" max="100" step="5" value="80" oninput="updateSim()" />
          <div class="hint">% of excess misrouting wait eliminated above the cap</div>
        </div>
        <div class="slider-group">
          <label><span>User Follow-Up Nudge %</span><span id="lbl-user">40%</span></label>
          <input id="sl-user" type="range" min="0" max="75" step="5" value="40" oninput="updateSim()" />
          <div class="hint">Reduction in Awaiting User Info idle wait</div>
        </div>
        <div class="slider-group">
          <label><span>Vendor SLA Escalation %</span><span id="lbl-vendor">25%</span></label>
          <input id="sl-vendor" type="range" min="0" max="60" step="5" value="25" oninput="updateSim()" />
          <div class="hint">Reduction in Awaiting Vendor wait</div>
        </div>
        <div class="slider-group">
          <label><span>QA Checklist / Rework Cut %</span><span id="lbl-rework">35%</span></label>
          <input id="sl-rework" type="range" min="0" max="70" step="5" value="35" oninput="updateSim()" />
          <div class="hint">Reduction in post-resolution rework loop time</div>
        </div>
      </div>

      <div>
        <div class="card">
          <h3>Live Counterfactual Simulation Output</h3>
          <div class="sim-kpi-row">
            <div class="sim-kpi"><div class="lbl">Baseline Mean</div><div class="val" id="sim-base-mean">-</div></div>
            <div class="sim-kpi highlight"><div class="lbl">Redesigned Mean</div><div class="val" id="sim-red-mean">-</div></div>
            <div class="sim-kpi highlight"><div class="lbl">% Cycle Reduction</div><div class="val" id="sim-pct-red">-</div></div>
            <div class="sim-kpi"><div class="lbl">Annualized Hrs Saved</div><div class="val" id="sim-hrs-saved">-</div></div>
          </div>
          <div id="chart-sim-compare" class="plot-box" style="height:320px;"></div>
        </div>
      </div>
    </div>

    <div class="grid-2">
      <div class="card">
        <h3>Pre-Validated Scenarios (1,000-Iter Bootstrap 95% CIs)</h3>
        <p class="desc">Exact ticket-level counterfactual outputs from Python engine (<code>src/redesign_model.py</code>).</p>
        <div id="chart-scenarios-ci" class="plot-box" style="height:340px;"></div>
      </div>
      <div class="card">
        <h3>Controlled Regression Marginal Effects (HC3 Robust)</h3>
        <p class="desc">Winsorized P99 Linear OLS &amp; Log-Linear OLS isolating extra hours per NVA driver controlling for priority, contact channel &amp; category.</p>
        <div class="table-wrap" id="tbl-regression"></div>
      </div>
    </div>
  </div>

  <!-- TAB 4: OPERATIONAL KPIS -->
  <div id="tab-kpis" class="tab-panel">
    <div class="card">
      <h3>Weekly Throughput &amp; Defect Rate Trend (Core Window n &ge; 50/wk for SLA %)</h3>
      <p class="desc">Opened vs. resolved volume with 4-week rolling averages. SLA breach % suppresses low-volume cohort-tail weeks (n &lt; 50 resolved/wk) to avoid small-sample noise.</p>
      <div id="chart-weekly" class="plot-box" style="height:370px;"></div>
    </div>
    <div class="grid-2">
      <div class="card">
        <h3>Assignment Group Capacity Utilization (Top 20)</h3>
        <p class="desc">Average weekly active ticket load &divide; historical P90 weekly resolution capacity. Red &ge; 85% bottleneck.</p>
        <div id="chart-grp-util" class="plot-box" style="height:410px;"></div>
      </div>
      <div class="card">
        <h3>Support Group Defect Matrix (SLA Breach vs. Reopen Rate)</h3>
        <p class="desc">Bubble size = resolved volume; color = time-based PCE %.</p>
        <div id="chart-grp-scatter" class="plot-box" style="height:410px;"></div>
      </div>
    </div>
    <div class="card">
      <div class="filter-bar">
        <strong>Priority Breakdown &amp; Group Scorecard</strong>
        <span style="margin-left:auto;">Filter Priority Summary:</span>
        <select id="prio-filter" onchange="renderPriorityTable()">
          <option value="ALL">All Priorities</option>
        </select>
      </div>
      <div class="table-wrap" id="tbl-priority" style="margin-bottom:14px;"></div>
      <h3 style="margin-top:10px;">Top 20 Support Groups KPI Scorecard</h3>
      <div class="table-wrap" id="tbl-groups"></div>
    </div>
  </div>

  <div class="footer">
    Data Source: ServiceNow Incident Management Enriched Event Log (UCI #498 / Kaggle <code>mexwell/incident-event-log-dataset</code>) &bull; Single-file offline dashboard with inlined Plotly.js
  </div>
</div>

<!-- Bundled Plotly.js (inlined for zero external asset dependency) -->
<script>{plotly_inline}</script>

<script>
const jsBanner = document.getElementById("js-warning");
if (jsBanner) jsBanner.style.display = "none";

const D = {data_json};

function fmtNum(v, dec=0) {{
  if (v === null || v === undefined || Number.isNaN(Number(v))) return "-";
  return Number(v).toLocaleString("en-US", {{ minimumFractionDigits: dec, maximumFractionDigits: dec }});
}}

function escHtml(s) {{
  return String(s ?? "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;");
}}

function ragClass(val, good, warn, higherBetter=true) {{
  if (higherBetter) return val >= good ? "emerald" : (val >= warn ? "amber" : "coral");
  return val <= good ? "emerald" : (val <= warn ? "amber" : "coral");
}}

function safeRun(label, targetId, fn) {{
  try {{
    fn();
  }} catch (err) {{
    console.error("[Dashboard Error] " + label + ":", err);
    const el = targetId ? document.getElementById(targetId) : null;
    if (el) {{
      el.innerHTML = `<div class="error-note">Unable to render ${{label}}: ${{err.message || err}}</div>`;
    }}
  }}
}}

const renderedTabs = {{
  swimlane: false,
  nva: false,
  sim: false,
  kpis: false,
}};

function resizeActivePlots(panelEl) {{
  if (!panelEl || typeof Plotly === "undefined") return;
  panelEl.querySelectorAll(".js-plotly-plot").forEach(p => {{
    try {{ Plotly.Plots.resize(p); }} catch (e) {{ console.warn("resize failed:", e); }}
  }});
}}

function renderTabIfNeeded(id) {{
  if (id === "swimlane" && !renderedTabs.swimlane) {{
    safeRun("Swimlane SVG", "swimlane-svg-wrap", renderSwimlaneSVG);
    safeRun("Swimlane Tables", "tbl-pingpong", renderSwimlaneTables);
    safeRun("Sankey Flow", "chart-sankey", renderSankey);
    renderedTabs.swimlane = true;
  }} else if (id === "nva" && !renderedTabs.nva) {{
    safeRun("NVA Charts", "chart-nva-bar", renderNVACharts);
    renderedTabs.nva = true;
  }} else if (id === "sim" && !renderedTabs.sim) {{
    safeRun("Redesign Simulator", "chart-sim-compare", updateSim);
    safeRun("Redesign Scenarios", "chart-scenarios-ci", renderRedesignStatic);
    renderedTabs.sim = true;
  }} else if (id === "kpis" && !renderedTabs.kpis) {{
    safeRun("Operational KPIs", "chart-weekly", renderKPIs);
    renderedTabs.kpis = true;
  }}
}}

function switchTab(id, btn) {{
  document.querySelectorAll(".tab-panel").forEach(el => {{ el.classList.remove("active"); el.setAttribute("aria-hidden", "true"); }});
  document.querySelectorAll(".tab-btn").forEach(el => {{ el.classList.remove("active"); el.setAttribute("aria-selected", "false"); el.setAttribute("tabindex", "-1"); }});
  const panel = document.getElementById("tab-" + id);
  if (panel) {{ panel.classList.add("active"); panel.setAttribute("aria-hidden", "false"); }}
  if (btn) {{ btn.classList.add("active"); btn.setAttribute("aria-selected", "true"); btn.setAttribute("tabindex", "0"); }}

  requestAnimationFrame(() => {{
    renderTabIfNeeded(id);
    requestAnimationFrame(() => resizeActivePlots(panel));
  }});
}}

let resizeTimer = null;
window.addEventListener("resize", () => {{
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {{
    resizeActivePlots(document.querySelector(".tab-panel.active"));
  }}, 120);
}});

function initHeaderAndKPIs() {{
  const baseSc = D.redesign_scenarios.find(s => s.key === "combined_base") || {{ pct_mean_reduction: 0, pct_mean_ci_low: 0, pct_mean_ci_high: 0 }};
  const cards = [
    {{ lbl: "Resolved Tickets", val: fmtNum(D.headline.valid_resolved_tickets), sub: `${{fmtNum(D.headline.avg_weekly_throughput, 1)}} avg / week`, cls: "" }},
    {{ lbl: "Median Cycle Time", val: `${{fmtNum(D.headline.median_cycle_hrs, 1)}} hrs`, sub: `Mean: ${{fmtNum(D.headline.mean_cycle_hrs, 1)}} hrs | P90: ${{fmtNum(D.headline.p90_cycle_hrs, 0)}}h`, cls: ragClass(D.headline.median_cycle_hrs, 19, 24, false) }},
    {{ lbl: "Process Cycle Eff.", val: `${{fmtNum(D.headline.pce_first_pass_pct, 1)}}%`, sub: `${{fmtNum(100 - D.headline.pce_first_pass_pct, 1)}}% NVA wait/queue`, cls: ragClass(D.headline.pce_first_pass_pct, 50, 30, true) }},
    {{ lbl: "SLA Breach Rate", val: `${{fmtNum(D.headline.sla_breach_pct, 1)}}%`, sub: `P1/P2 breach &gt;98%`, cls: ragClass(D.headline.sla_breach_pct, 10, 20, false) }},
    {{ lbl: "Reassignment Rate", val: `${{fmtNum(D.headline.reassigned_pct, 1)}}%`, sub: `&ge;2 hops: ${{fmtNum(D.headline.reassigned_2plus_pct, 1)}}% | FGR: ${{fmtNum(D.headline.fgr_rate_pct, 1)}}%`, cls: ragClass(D.headline.reassigned_pct, 25, 45, false) }},
    {{ lbl: "Reopen Rate", val: `${{fmtNum(D.headline.reopen_rate_pct, 2)}}%`, sub: `${{fmtNum(D.dq.reopened_tickets_count)}} rework tickets`, cls: ragClass(D.headline.reopen_rate_pct, 1.0, 1.5, false) }},
    {{ lbl: "Base Redesign Gain", val: `-${{fmtNum(baseSc.pct_mean_reduction, 1)}}%`, sub: `CI: ${{fmtNum(baseSc.pct_mean_ci_low, 1)}}–${{fmtNum(baseSc.pct_mean_ci_high, 1)}}%`, cls: ragClass(baseSc.pct_mean_reduction, 15, 8, true) }},
  ];
  document.getElementById("headline-kpis").innerHTML = cards.map(c =>
    `<div class="kpi-card ${{c.cls}}"><div class="kpi-label">${{c.lbl}}</div><div class="kpi-value">${{c.val}}</div><div class="kpi-sub">${{c.sub}}</div></div>`
  ).join("");
}}

function renderSwimlaneSVG() {{
  const nodeMap = {{}};
  D.swimlane_nodes.forEach(n => nodeMap[n.swimlane] = n);
  const uN = nodeMap["End User / Caller"] || {{ unique_tickets: 0, median_ticket_hrs: 0, pct_of_tickets: 0 }};
  const l1N = nodeMap["Service Desk / Intake (L1)"] || {{ unique_tickets: 0, median_ticket_hrs: 0, pct_of_tickets: 0 }};
  const l2N = nodeMap["Support Groups (L2/L3)"] || {{ unique_tickets: 0, median_ticket_hrs: 0, pct_of_tickets: 0 }};
  const vN = nodeMap["External Vendor / Problem Mgmt"] || {{ unique_tickets: 0, median_ticket_hrs: 0, pct_of_tickets: 0 }};

  const svg = `
  <svg viewBox="0 0 1120 482" style="width:100%;height:auto;min-width:740px;display:block;" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <marker id="arr-slate" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#475569"/></marker>
      <marker id="arr-coral" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#DC2626"/></marker>
      <marker id="arr-teal" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#0D9488"/></marker>
      <marker id="arr-amber" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#D97706"/></marker>
      <marker id="arr-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 z" fill="#2563EB"/></marker>
    </defs>

    <!-- Lane backgrounds -->
    <rect x="10" y="10" width="1100" height="102" rx="8" fill="#EFF6FF" stroke="#CBD5E1"/>
    <rect x="10" y="10" width="165" height="102" rx="8" fill="#2563EB"/>
    <text x="92" y="65" fill="white" font-size="13" font-weight="700" text-anchor="middle">End User / Caller</text>

    <rect x="10" y="122" width="1100" height="100" rx="8" fill="#F0FDFA" stroke="#CBD5E1"/>
    <rect x="10" y="122" width="165" height="100" rx="8" fill="#0D9488"/>
    <text x="92" y="168" fill="white" font-size="12.5" font-weight="700" text-anchor="middle">Service Desk /</text>
    <text x="92" y="185" fill="white" font-size="12.5" font-weight="700" text-anchor="middle">Intake (L1)</text>

    <rect x="10" y="232" width="1100" height="126" rx="8" fill="#F8FAFC" stroke="#CBD5E1"/>
    <rect x="10" y="232" width="165" height="126" rx="8" fill="#1B2A4A"/>
    <text x="92" y="290" fill="white" font-size="12.5" font-weight="700" text-anchor="middle">Support Groups</text>
    <text x="92" y="307" fill="white" font-size="12.5" font-weight="700" text-anchor="middle">(L2 / L3)</text>

    <rect x="10" y="368" width="1100" height="102" rx="8" fill="#FFF7ED" stroke="#CBD5E1"/>
    <rect x="10" y="368" width="165" height="102" rx="8" fill="#EA580C"/>
    <text x="92" y="414" fill="white" font-size="12" font-weight="700" text-anchor="middle">External Vendor /</text>
    <text x="92" y="431" fill="white" font-size="12" font-weight="700" text-anchor="middle">Problem Mgmt</text>

    <!-- Non-overlapping arrows with clean anchors -->
    <line x1="282" y1="88" x2="282" y2="142" stroke="#2563EB" stroke-width="2" marker-end="url(#arr-blue)"/>
    <path d="M 390 172 L 420 172 L 420 256" fill="none" stroke="#0D9488" stroke-width="2" marker-end="url(#arr-teal)"/>
    <line x1="565" y1="288" x2="620" y2="288" stroke="#475569" stroke-width="2" marker-end="url(#arr-slate)"/>
    <line x1="815" y1="288" x2="865" y2="288" stroke="#059669" stroke-width="2" marker-end="url(#arr-teal)"/>

    <!-- Ping-pong loop -->
    <path d="M 718 320 Q 592 365 466 320" fill="none" stroke="#DC2626" stroke-width="2.2" stroke-dasharray="6,4" marker-end="url(#arr-coral)"/>

    <!-- User wait loop (parallel separated lines) -->
    <line x1="518" y1="256" x2="518" y2="90" stroke="#DC2626" stroke-width="2" marker-end="url(#arr-coral)"/>
    <line x1="650" y1="88" x2="558" y2="256" stroke="#0D9488" stroke-width="2" marker-end="url(#arr-teal)"/>

    <!-- Confirm & rework -->
    <line x1="930" y1="256" x2="930" y2="90" stroke="#0D9488" stroke-width="1.9" marker-end="url(#arr-teal)"/>
    <line x1="1005" y1="88" x2="1005" y2="256" stroke="#DC2626" stroke-width="2" stroke-dasharray="5,4" marker-end="url(#arr-coral)"/>

    <!-- Vendor -->
    <line x1="490" y1="320" x2="515" y2="390" stroke="#D97706" stroke-width="2" marker-end="url(#arr-amber)"/>
    <line x1="665" y1="390" x2="682" y2="320" stroke="#0D9488" stroke-width="2" marker-end="url(#arr-teal)"/>

    <!-- Arrow Pill Labels -->
    <rect x="261" y="106" width="42" height="16" rx="4" fill="white" stroke="#DBEAFE"/>
    <text x="282" y="117.5" fill="#1D4ED8" font-size="10" font-weight="700" text-anchor="middle">Log</text>

    <rect x="394" y="200" width="52" height="16" rx="4" fill="white" stroke="#CCFBF1"/>
    <text x="420" y="211.5" fill="#0F766E" font-size="10" font-weight="700" text-anchor="middle">Assign</text>

    <rect x="478" y="162" width="80" height="16" rx="4" fill="white" stroke="#FEE2E2"/>
    <text x="518" y="173.5" fill="#B91C1C" font-size="10" font-weight="700" text-anchor="middle">Request info</text>

    <rect x="572" y="162" width="66" height="16" rx="4" fill="white" stroke="#CCFBF1"/>
    <text x="605" y="173.5" fill="#0F766E" font-size="10" font-weight="700" text-anchor="middle">User reply</text>

    <rect x="520" y="331" width="144" height="18" rx="4" fill="white" stroke="#FECACA"/>
    <text x="592" y="343.5" fill="#DC2626" font-size="10.2" font-weight="700" text-anchor="middle">NVA Ping-Pong Loop</text>

    <rect x="466" y="348" width="58" height="16" rx="4" fill="white" stroke="#FFEDD5"/>
    <text x="495" y="359.5" fill="#C2410C" font-size="10" font-weight="700" text-anchor="middle">Escalate</text>

    <rect x="650" y="348" width="52" height="16" rx="4" fill="white" stroke="#CCFBF1"/>
    <text x="676" y="359.5" fill="#0F766E" font-size="10" font-weight="700" text-anchor="middle">Update</text>

    <rect x="896" y="162" width="68" height="16" rx="4" fill="white" stroke="#CCFBF1"/>
    <text x="930" y="173.5" fill="#0F766E" font-size="10" font-weight="700" text-anchor="middle">Notify fix</text>

    <rect x="976" y="162" width="58" height="16" rx="4" fill="white" stroke="#FEE2E2"/>
    <text x="1005" y="173.5" fill="#B91C1C" font-size="10" font-weight="700" text-anchor="middle">Reopen</text>

    <!-- Interactive Nodes -->
    <g class="sw-node" data-tip="<b>Report Incident</b><br>Tickets: ${{fmtNum(D.dq.unique_tickets)}}<br>Primary channel: Phone (99.1%)">
      <rect x="200" y="34" width="165" height="54" rx="8" fill="white" stroke="#2563EB" stroke-width="2"/>
      <text x="282" y="57" font-size="12" font-weight="700" fill="#1B2A4A" text-anchor="middle">Report Incident</text>
      <text x="282" y="75" font-size="10.5" fill="#475569" text-anchor="middle">${{fmtNum(D.dq.unique_tickets)}} tickets</text>
    </g>

    <g class="sw-node" data-tip="<b>Awaiting User Info (NVA Wait)</b><br>Tickets: ${{fmtNum(uN.unique_tickets)}} (${{fmtNum(uN.pct_of_tickets, 1)}}%)<br>Median dwell: ${{fmtNum(uN.median_ticket_hrs, 1)}} hrs<br>29.2% of total elapsed cycle time">
      <rect x="495" y="34" width="195" height="54" rx="8" fill="#FEF2F2" stroke="#DC2626" stroke-width="2"/>
      <text x="592" y="57" font-size="12" font-weight="700" fill="#B91C1C" text-anchor="middle">Awaiting User Info</text>
      <text x="592" y="75" font-size="10.5" fill="#7F1D1D" text-anchor="middle">${{fmtNum(uN.unique_tickets)}} tix | med ${{fmtNum(uN.median_ticket_hrs, 1)}}h</text>
    </g>

    <g class="sw-node" data-tip="<b>Confirm or Reject Resolution</b><br>Reopened: ${{fmtNum(D.dq.reopened_tickets_count)}} (${{fmtNum(D.dq.reopened_rate_pct, 2)}}%)<br>Rejections trigger rework loops back to L2/L3">
      <rect x="865" y="34" width="205" height="54" rx="8" fill="white" stroke="#2563EB" stroke-width="2"/>
      <text x="967" y="57" font-size="12" font-weight="700" fill="#1B2A4A" text-anchor="middle">Confirm / Reject Fix</text>
      <text x="967" y="75" font-size="10.5" fill="#475569" text-anchor="middle">${{fmtNum(D.dq.reopened_rate_pct, 2)}}% reopened (rework)</text>
    </g>

    <g class="sw-node" data-tip="<b>New / Intake Triage</b><br>Tickets: ${{fmtNum(l1N.unique_tickets)}}<br>Median lane time: ${{fmtNum(l1N.median_ticket_hrs, 1)}} hrs<br>26.1% of total resolution hours">
      <rect x="200" y="144" width="190" height="54" rx="8" fill="#FEF3C7" stroke="#D97706" stroke-width="2"/>
      <text x="295" y="167" font-size="12" font-weight="700" fill="#92400E" text-anchor="middle">New / Intake Queue</text>
      <text x="295" y="185" font-size="10.5" fill="#78350F" text-anchor="middle">Med ${{fmtNum(l1N.median_ticket_hrs, 1)}}h | 26.1% hrs</text>
    </g>

    <g class="sw-node" data-tip="<b>Active Investigation</b><br>Lane tickets: ${{fmtNum(l2N.unique_tickets)}}<br>Median lane time: ${{fmtNum(l2N.median_ticket_hrs, 1)}} hrs<br>First-Pass Active = ${{fmtNum(D.headline.pce_first_pass_pct, 1)}}% PCE">
      <rect x="375" y="256" width="190" height="62" rx="8" fill="white" stroke="#1B2A4A" stroke-width="2"/>
      <text x="470" y="282" font-size="12" font-weight="700" fill="#1B2A4A" text-anchor="middle">Active Investigation</text>
      <text x="470" y="301" font-size="10.5" fill="#475569" text-anchor="middle">PCE: ${{fmtNum(D.headline.pce_first_pass_pct, 1)}}% value-added</text>
    </g>

    <g class="sw-node" data-tip="<b>Reassignment Hub (Ping-Pong)</b><br>Reassigned: ${{fmtNum(D.dq.reassigned_tickets_count)}} (${{fmtNum(D.dq.reassigned_rate_pct, 1)}}%)<br>&ge;2 hops: ${{fmtNum(D.headline.reassigned_2plus_pct, 1)}}% of resolved tickets">
      <rect x="620" y="256" width="195" height="62" rx="8" fill="#FEF2F2" stroke="#DC2626" stroke-width="2"/>
      <text x="717" y="282" font-size="12" font-weight="700" fill="#B91C1C" text-anchor="middle">Reassignment Hub</text>
      <text x="717" y="301" font-size="10.5" fill="#7F1D1D" text-anchor="middle">${{fmtNum(D.dq.reassigned_rate_pct, 1)}}% bounced &ge;1&times;</text>
    </g>

    <g class="sw-node" data-tip="<b>Resolved &rarr; Closed</b><br>Valid resolved: ${{fmtNum(D.dq.valid_resolved_tickets)}}<br>Auto-close lag (excluded from cycle time): median ${{fmtNum(D.dq.auto_close_lag_median_hrs, 1)}} hrs">
      <rect x="865" y="256" width="205" height="62" rx="8" fill="#ECFDF5" stroke="#059669" stroke-width="2"/>
      <text x="967" y="282" font-size="12" font-weight="700" fill="#065F46" text-anchor="middle">Resolved &rarr; Closed</text>
      <text x="967" y="301" font-size="10.5" fill="#065F46" text-anchor="middle">Auto-close lag: ${{fmtNum(D.dq.auto_close_lag_median_hrs, 1)}}h</text>
    </g>

    <g class="sw-node" data-tip="<b>Awaiting Vendor / Problem / Evidence</b><br>Tickets: ${{fmtNum(vN.unique_tickets)}} (${{fmtNum(vN.pct_of_tickets, 1)}}%)<br>Median dwell: ${{fmtNum(vN.median_ticket_hrs, 1)}} hrs<br>9.0% of total resolution hours">
      <rect x="445" y="392" width="295" height="54" rx="8" fill="#FFFBEB" stroke="#EA580C" stroke-width="2"/>
      <text x="592" y="415" font-size="12" font-weight="700" fill="#9A3412" text-anchor="middle">Awaiting Vendor / Problem / Evidence</text>
      <text x="592" y="433" font-size="10.5" fill="#9A3412" text-anchor="middle">${{fmtNum(vN.unique_tickets)}} tix | med ${{fmtNum(vN.median_ticket_hrs, 1)}}h</text>
    </g>
  </svg>`;

  document.getElementById("swimlane-svg-wrap").innerHTML = svg;
  const tip = document.getElementById("tooltip");
  document.querySelectorAll(".sw-node").forEach(el => {{
    el.style.cursor = "pointer";
    el.setAttribute("tabindex", "0");
    el.setAttribute("role", "button");
    const showAt = (x, y) => {{ tip.style.display = "block"; tip.innerHTML = el.getAttribute("data-tip"); tip.style.left = Math.min(window.innerWidth - 290, Math.max(12, x)) + "px"; tip.style.top = Math.min(window.innerHeight - 120, Math.max(12, y)) + "px"; }};
    el.addEventListener("mousemove", e => showAt(e.clientX + 14, e.clientY + 14));
    el.addEventListener("click", () => {{ const r = el.getBoundingClientRect(); showAt(r.left + 12, r.bottom + 8); }});
    el.addEventListener("focus", () => {{ const r = el.getBoundingClientRect(); showAt(r.left + 12, r.bottom + 8); }});
    el.addEventListener("keydown", e => {{ if (e.key === "Enter" || e.key === " ") {{ e.preventDefault(); const r = el.getBoundingClientRect(); showAt(r.left + 12, r.bottom + 8); }} else if (e.key === "Escape") {{ tip.style.display = "none"; }} }});
    el.addEventListener("blur", () => {{ tip.style.display = "none"; }});
    el.addEventListener("mouseleave", () => {{ tip.style.display = "none"; }});
  }});
}}

function renderSankey() {{
  const edges = D.sankey_edges;
  const labelsSet = new Set();
  edges.forEach(e => {{ labelsSet.add("From: " + e.source_state); labelsSet.add("To: " + e.target_state); }});
  const nodes = Array.from(labelsSet);
  const idx = {{}};
  nodes.forEach((n, i) => idx[n] = i);

  const stateColors = {{
    "New": "#D97706",
    "Active": "#2563EB",
    "Awaiting User Info": "#DC2626",
    "Awaiting Vendor": "#EA580C",
    "Awaiting Problem": "#7C3AED",
    "Resolved": "#0D9488",
    "Closed": "#059669",
  }};
  const nodeColors = nodes.map(n => {{
    const clean = n.replace(/^From: |^To: /, "");
    return stateColors[clean] || "#1B2A4A";
  }});

  const linkColors = {{
    "Forward Progress": "rgba(13,148,136,0.45)",
    "Waiting Handoff": "rgba(220,38,38,0.42)",
    "Resume from Wait": "rgba(37,99,235,0.42)",
    "Rework Loop": "rgba(190,18,60,0.68)",
    "Reassignment/Loop": "rgba(217,119,6,0.50)",
    "Other Transition": "rgba(100,116,139,0.35)",
  }};
  Plotly.newPlot("chart-sankey", [{{
    type: "sankey",
    arrangement: "snap",
    node: {{
      pad: 16, thickness: 18,
      line: {{ color: "#FFFFFF", width: 1 }},
      label: nodes,
      color: nodeColors,
    }},
    link: {{
      source: edges.map(e => idx["From: " + e.source_state]),
      target: edges.map(e => idx["To: " + e.target_state]),
      value: edges.map(e => e.transition_count),
      color: edges.map(e => linkColors[e.transition_type] || "rgba(100,116,139,0.35)"),
    }},
  }}], {{ margin: {{ l: 12, r: 12, t: 14, b: 14 }}, font: {{ size: 11.5 }} }}, {{ responsive: true }});
}}

function renderSwimlaneTables() {{
  document.getElementById("tbl-pingpong").innerHTML = `<table>
    <thead><tr><th>From Group</th><th>To Group</th><th class="num">Handoffs</th><th class="num">Tickets</th></tr></thead>
    <tbody>${{D.pingpong_directed.map(r =>
      `<tr><td>${{r.from_group}}</td><td>${{r.to_group}}</td><td class="num">${{fmtNum(r.handoff_count)}}</td><td class="num">${{fmtNum(r.unique_tickets)}}</td></tr>`
    ).join("")}}</tbody></table>`;

  document.getElementById("tbl-variants").innerHTML = `<table>
    <thead><tr><th>State Path</th><th class="num">Share</th><th class="num">Med Hrs</th><th class="num">SLA Breach</th></tr></thead>
    <tbody>${{D.variants.map(r =>
      `<tr><td style="font-size:11.2px;">${{r.variant}}</td><td class="num">${{fmtNum(r.ticket_share_pct, 1)}}%</td><td class="num">${{fmtNum(r.median_cycle_hrs, 1)}}</td><td class="num">${{fmtNum(r.sla_breach_pct, 1)}}%</td></tr>`
    ).join("")}}</tbody></table>`;
}}

function renderNVACharts() {{
  const dec = D.nva_decomposition;
  const barColors = ["#059669", "#D97706", "#DC2626", "#EA580C", "#7C3AED", "#BE123C"];
  Plotly.newPlot("chart-nva-bar", [{{
    x: dec.map(d => d.component),
    y: dec.map(d => d.mean_hrs_all_tickets),
    type: "bar",
    marker: {{ color: barColors }},
    text: dec.map(d => `${{fmtNum(d.mean_hrs_all_tickets, 1)}}h (${{fmtNum(d.share_of_cycle_time_pct, 1)}}%)`),
    textposition: "outside",
  }}], {{
    margin: {{ t: 28, l: 50, r: 16, b: 92 }},
    yaxis: {{ title: "Mean Hours / Ticket", range: [0, Math.max(...dec.map(d => d.mean_hrs_all_tickets)) * 1.26] }},
    xaxis: {{ tickangle: -20 }},
  }}, {{ responsive: true }});

  const pp = D.nva_pce_priority;
  Plotly.newPlot("chart-pce-prio", [
    {{ x: pp.map(d => d.priority), y: pp.map(d => d.pce_first_pass_pct), name: "Active First-Pass (PCE)", type: "bar", marker: {{ color: "#059669" }} }},
    {{ x: pp.map(d => d.priority), y: pp.map(d => d.pct_new_queue), name: "New Queue", type: "bar", marker: {{ color: "#D97706" }} }},
    {{ x: pp.map(d => d.priority), y: pp.map(d => d.pct_awaiting_user), name: "Awaiting User", type: "bar", marker: {{ color: "#DC2626" }} }},
    {{ x: pp.map(d => d.priority), y: pp.map(d => d.pct_awaiting_vendor), name: "Awaiting Vendor", type: "bar", marker: {{ color: "#EA580C" }} }},
    {{ x: pp.map(d => d.priority), y: pp.map(d => d.pct_rework), name: "Rework", type: "bar", marker: {{ color: "#BE123C" }} }},
  ], {{
    barmode: "stack",
    margin: {{ t: 36, l: 48, r: 14, b: 52 }},
    yaxis: {{ title: "% of Total Cycle Time", range: [0, 108] }},
    legend: {{ orientation: "h", y: 1.15 }},
  }}, {{ responsive: true }});

  const rb = D.nva_reassignment_buckets;
  Plotly.newPlot("chart-pingpong-esc", [
    {{ x: rb.map(d => d.reassignment_bucket + " (" + fmtNum(d.ticket_share_pct, 1) + "%)"), y: rb.map(d => d.mean_cycle_hrs), name: "Mean Cycle Hrs", type: "bar", marker: {{ color: "#2563EB" }} }},
    {{ x: rb.map(d => d.reassignment_bucket + " (" + fmtNum(d.ticket_share_pct, 1) + "%)"), y: rb.map(d => d.sla_breach_pct), name: "SLA Breach %", type: "scatter", mode: "lines+markers", yaxis: "y2", line: {{ color: "#DC2626", width: 2.5 }} }},
  ], {{
    margin: {{ t: 32, l: 52, r: 52, b: 55 }},
    yaxis: {{ title: "Mean Cycle Hours" }},
    yaxis2: {{ title: "SLA Breach %", overlaying: "y", side: "right", range: [0, 100] }},
    legend: {{ orientation: "h", y: 1.14 }},
  }}, {{ responsive: true }});

  const rc = D.nva_reassignment_categories;
  Plotly.newPlot("chart-re-cats", [{{
    y: rc.map(d => d.category).reverse(),
    x: rc.map(d => d.pct_reassigned_2plus).reverse(),
    type: "bar", orientation: "h",
    marker: {{ color: "#EA580C" }},
    text: rc.map(d => `${{fmtNum(d.pct_reassigned_2plus, 1)}}%`).reverse(),
    textposition: "outside",
  }}], {{
    margin: {{ t: 18, l: 108, r: 48, b: 44 }},
    xaxis: {{ title: "% Tickets Reassigned ≥ 2 Times", range: [0, Math.max(...rc.map(d => d.pct_reassigned_2plus)) * 1.26] }},
  }}, {{ responsive: true }});

  document.getElementById("tbl-rework-groups").innerHTML = `<table>
    <thead><tr><th>Support Group</th><th class="num">Tickets</th><th class="num">Reopen %</th><th class="num">Rework Hrs</th></tr></thead>
    <tbody>${{D.nva_rework_groups.map(r =>
      `<tr><td>${{r.final_assignment_group}}</td><td class="num">${{fmtNum(r.ticket_count)}}</td><td class="num">${{fmtNum(r.reopen_rate_pct, 2)}}%</td><td class="num">${{fmtNum(r.total_rework_hrs, 0)}}</td></tr>`
    ).join("")}}</tbody></table>`;

  document.getElementById("tbl-wait-impact").innerHTML = `<table>
    <thead><tr><th>Waiting State</th><th>Entered?</th><th class="num">Tickets</th><th class="num">Med Hrs</th><th class="num">SLA Breach</th></tr></thead>
    <tbody>${{D.nva_wait_impact.map(r =>
      `<tr><td>${{r.state}}</td><td><span class="badge ${{r.entered_state ? "red" : "green"}}">${{r.entered_state ? "Yes" : "No"}}</span></td><td class="num">${{fmtNum(r.ticket_count)}}</td><td class="num">${{fmtNum(r.median_cycle_hrs, 1)}}</td><td class="num">${{fmtNum(r.sla_breach_pct, 1)}}%</td></tr>`
    ).join("")}}</tbody></table>`;
}}

function applyPreset(cap, route, user, vendor, rework) {{
  document.getElementById("sl-cap").value = (cap === null) ? 4 : cap;
  document.getElementById("sl-route").value = route;
  document.getElementById("sl-user").value = user;
  document.getElementById("sl-vendor").value = vendor;
  document.getElementById("sl-rework").value = rework;
  updateSim();
}}

function updateSim() {{
  const cap = Number(document.getElementById("sl-cap").value);
  const routeEff = Number(document.getElementById("sl-route").value) / 100.0;
  const userRed = Number(document.getElementById("sl-user").value) / 100.0;
  const vendorRed = Number(document.getElementById("sl-vendor").value) / 100.0;
  const reworkRed = Number(document.getElementById("sl-rework").value) / 100.0;

  document.getElementById("lbl-cap").textContent = cap;
  document.getElementById("lbl-route").textContent = Math.round(routeEff * 100) + "%";
  document.getElementById("lbl-user").textContent = Math.round(userRed * 100) + "%";
  document.getElementById("lbl-vendor").textContent = Math.round(vendorRed * 100) + "%";
  document.getElementById("lbl-rework").textContent = Math.round(reworkRed * 100) + "%";

  let totN = 0, baseSum = 0, saveUser = 0, saveVendor = 0, saveRework = 0, saveRoute = 0;
  D.simulator_bins.forEach(b => {{
    totN += b.n;
    baseSum += b.sum_ct;
    const sU = b.sum_user * userRed;
    const sV = b.sum_vendor * vendorRed;
    const sRw = b.sum_rework * reworkRed;
    const direct = sU + sV + sRw;
    const nvaPool = Math.max(b.sum_ct - b.sum_va, 0);
    const remShare = nvaPool > 0 ? Math.max(0, Math.min(1, (nvaPool - direct) / nvaPool)) : 0;
    const excessRatio = b.avg_re > cap ? (b.avg_re - cap) / Math.max(b.avg_re, 1) : 0;
    const sR = b.sum_misroute * excessRatio * routeEff * remShare;
    const cappedSave = Math.min(direct + sR, nvaPool);
    const scale = (direct + sR) > 0 ? cappedSave / (direct + sR) : 0;
    saveUser += sU * scale;
    saveVendor += sV * scale;
    saveRework += sRw * scale;
    saveRoute += sR * scale;
  }});

  const totalSave = saveUser + saveVendor + saveRework + saveRoute;
  const baseMean = baseSum / totN;
  const redMean = (baseSum - totalSave) / totN;
  const pctRed = (baseMean - redMean) / baseMean * 100.0;
  const annSaved = totalSave * D.meta.annualization_factor;

  document.getElementById("sim-base-mean").textContent = baseMean.toFixed(1) + "h";
  document.getElementById("sim-red-mean").textContent = redMean.toFixed(1) + "h";
  document.getElementById("sim-pct-red").textContent = Math.abs(pctRed) < 0.05 ? "0.0%" : ("-" + pctRed.toFixed(1) + "%");
  document.getElementById("sim-hrs-saved").textContent = fmtNum(annSaved / 1000, 0) + "k";

  const labels = ["Baseline Mean", "− Auto-Routing", "− User Nudges", "− Vendor SLA", "− QA / Rework", "Redesigned Mean"];
  const vals = [baseMean, -saveRoute / totN, -saveUser / totN, -saveVendor / totN, -saveRework / totN, redMean];
  Plotly.newPlot("chart-sim-compare", [{{
    type: "waterfall",
    x: labels,
    y: vals,
    measure: ["absolute", "relative", "relative", "relative", "relative", "total"],
    decreasing: {{ marker: {{ color: "#0D9488" }} }},
    totals: {{ marker: {{ color: "#059669" }} }},
    connector: {{ line: {{ color: "#94A3B8" }} }},
    text: vals.map(v => v.toFixed(1) + "h"),
    textposition: "outside",
  }}], {{
    margin: {{ t: 26, l: 52, r: 18, b: 56 }},
    yaxis: {{ title: "Mean Cycle Time (hrs)", range: [0, baseMean * 1.2] }},
  }}, {{ responsive: true }});
}}

function renderRedesignStatic() {{
  const sc = D.redesign_scenarios.filter(s => s.key !== "baseline");
  Plotly.newPlot("chart-scenarios-ci", [{{
    type: "bar",
    orientation: "h",
    y: sc.map(s => s.scenario).reverse(),
    x: sc.map(s => s.pct_mean_reduction).reverse(),
    marker: {{ color: sc.map(s => s.key === "combined_base" ? "#059669" : (s.key.startsWith("combined") ? "#0D9488" : "#2563EB")).reverse() }},
    error_x: {{
      type: "data", symmetric: false,
      array: sc.map(s => Math.max(0, s.pct_mean_ci_high - s.pct_mean_reduction)).reverse(),
      arrayminus: sc.map(s => Math.max(0, s.pct_mean_reduction - s.pct_mean_ci_low)).reverse(),
    }},
  }}], {{
    margin: {{ t: 18, l: 16, r: 28, b: 46 }},
    yaxis: {{ automargin: true }},
    xaxis: {{ title: "% Mean Cycle-Time Reduction (95% Bootstrap CI)" }},
  }}, {{ responsive: true }});

  const termLabels = {{
    reassignment_count: "Each Reassignment (+1 hop)",
    reopen_count: "Each Reopen (+1 rework)",
    has_awaiting_user: "Enters Awaiting User Info",
    has_awaiting_vendor: "Enters Awaiting Vendor",
    has_awaiting_problem: "Enters Awaiting Problem",
  }};
  const winT = D.regression_win.terms;
  const logT = D.regression_log.terms;
  document.getElementById("tbl-regression").innerHTML = `
    <div style="font-size:11.5px;color:#475569;margin-bottom:6px;">
      <strong>R&sup2; (P99 Winsorized OLS):</strong> ${{D.regression_win.r_squared}} |
      <strong>R&sup2; (Log-Linear OLS):</strong> ${{D.regression_log.r_squared}} |
      n = ${{fmtNum(D.regression_win.n_obs)}}
    </div>
    <table>
      <thead><tr><th>Driver</th><th class="num">OLS Hrs (P99)</th><th class="num">95% CI</th><th class="num">Log-Linear %</th><th class="num">p-value</th></tr></thead>
      <tbody>${{Object.keys(termLabels).map(k => {{
        const w = winT[k], l = logT[k];
        if (!w || !l) return "";
        const pTxt = w.p_value < 0.001 ? "&lt;0.001" : w.p_value.toFixed(4);
        return `<tr><td>${{termLabels[k]}}</td><td class="num">+${{w.coef.toFixed(1)}}h</td><td class="num">[${{w.ci_low.toFixed(1)}}, ${{w.ci_high.toFixed(1)}}]</td><td class="num">+${{l.approx_pct_change.toFixed(1)}}%</td><td class="num">${{pTxt}}</td></tr>`;
      }}).join("")}}</tbody>
    </table>`;
}}

function renderKPIs() {{
  const wk = D.weekly;
  const slaMasked = wk.map(d => d.tickets_resolved >= 50 ? d.sla_breach_pct : null);
  Plotly.newPlot("chart-weekly", [
    {{ x: wk.map(d => d.week_str), y: wk.map(d => d.tickets_resolved), name: "Resolved / wk", type: "bar", marker: {{ color: "#BAE6FD" }} }},
    {{ x: wk.map(d => d.week_str), y: wk.map(d => d.resolved_4wk_avg), name: "Resolved (4-wk Avg)", type: "scatter", mode: "lines", line: {{ color: "#2563EB", width: 2.5 }} }},
    {{ x: wk.map(d => d.week_str), y: wk.map(d => d.opened_4wk_avg), name: "Opened (4-wk Avg)", type: "scatter", mode: "lines", line: {{ color: "#1B2A4A", width: 2, dash: "dash" }} }},
    {{ x: wk.map(d => d.week_str), y: slaMasked, name: "SLA Breach % (n≥50/wk)", type: "scatter", mode: "lines+markers", connectgaps: false, yaxis: "y2", line: {{ color: "#DC2626", width: 2 }}, marker: {{ size: 4.5 }} }},
  ], {{
    margin: {{ t: 32, l: 52, r: 52, b: 48 }},
    yaxis: {{ title: "Tickets / Week" }},
    yaxis2: {{ title: "SLA Breach % (n≥50/wk)", overlaying: "y", side: "right", range: [0, 105] }},
    legend: {{ orientation: "h", y: 1.13 }},
  }}, {{ responsive: true }});

  const grp = [...D.groups].sort((a, b) => (a.capacity_utilization_pct || 0) - (b.capacity_utilization_pct || 0));
  Plotly.newPlot("chart-grp-util", [{{
    type: "bar", orientation: "h",
    y: grp.map(g => g.assignment_group),
    x: grp.map(g => g.capacity_utilization_pct || 0),
    marker: {{ color: grp.map(g => (g.capacity_utilization_pct || 0) >= 85 ? "#DC2626" : ((g.capacity_utilization_pct || 0) <= 40 ? "#0D9488" : "#2563EB")) }},
    text: grp.map(g => `${{Math.round(g.capacity_utilization_pct || 0)}}%`),
    textposition: "outside",
  }}], {{
    margin: {{ t: 16, l: 84, r: 46, b: 46 }},
    xaxis: {{ title: "Avg Active Load / P90 Capacity (%)" }},
    shapes: [{{ type: "line", x0: 85, x1: 85, y0: -0.5, y1: grp.length - 0.5, line: {{ color: "#DC2626", width: 1.5, dash: "dash" }} }}],
  }}, {{ responsive: true }});

  const minSla = Math.min(...D.groups.map(g => g.sla_breach_pct));
  const maxSla = Math.max(...D.groups.map(g => g.sla_breach_pct));
  const minRo = Math.min(...D.groups.map(g => g.reopen_rate_pct));
  const maxRo = Math.max(...D.groups.map(g => g.reopen_rate_pct));
  Plotly.newPlot("chart-grp-scatter", [{{
    type: "scatter", mode: "markers+text",
    x: D.groups.map(g => g.sla_breach_pct),
    y: D.groups.map(g => g.reopen_rate_pct),
    text: D.groups.map(g => g.assignment_group),
    textposition: "top center",
    textfont: {{ size: 9.5 }},
    marker: {{
      size: D.groups.map(g => Math.max(10, Math.sqrt(g.tickets_resolved) * 0.9)),
      color: D.groups.map(g => g.pce_pct),
      colorscale: [[0, "#dc2626"], [0.25, "#f97316"], [0.5, "#fef08a"], [0.75, "#34d399"], [1, "#059669"]], cmin: 10, cmax: 65,
      showscale: true, colorbar: {{ title: "PCE %" }},
      line: {{ color: "#1B2A4A", width: 1 }},
    }},
  }}], {{
    margin: {{ t: 20, l: 50, r: 28, b: 46 }},
    xaxis: {{ title: "SLA Breach Rate (%)", range: [Math.max(0, minSla - 8), maxSla + 10] }},
    yaxis: {{ title: "Reopen Rate (%)", range: [Math.max(-0.3, minRo - 0.35), maxRo + 0.4] }},
  }}, {{ responsive: true }});

  // Populate priority filter dropdown only once
  const sel = document.getElementById("prio-filter");
  if (sel.options.length <= 1) {{
    D.priorities.forEach(p => {{
      const opt = document.createElement("option");
      opt.value = p.priority;
      opt.textContent = p.priority;
      sel.appendChild(opt);
    }});
  }}
  renderPriorityTable();

  document.getElementById("tbl-groups").innerHTML = `<table>
    <thead><tr>
      <th>Group</th><th class="num">Resolved</th><th class="num">Avg/Wk</th>
      <th class="num">Load/Cap %</th><th>Status</th><th class="num">PCE %</th>
      <th class="num">Med Hrs</th><th class="num">SLA Breach</th><th class="num">Reopen %</th><th class="num">FGR %</th>
    </tr></thead>
    <tbody>${{D.groups.map(g => {{
      const cls = g.utilization_status.startsWith("Overloaded") ? "red" : (g.utilization_status.startsWith("Spare") ? "green" : "blue");
      return `<tr>
        <td><strong>${{escHtml(g.assignment_group)}}</strong></td>
        <td class="num">${{fmtNum(g.tickets_resolved)}}</td>
        <td class="num">${{fmtNum(g.avg_weekly_throughput, 1)}}</td>
        <td class="num">${{fmtNum(g.capacity_utilization_pct, 1)}}%</td>
        <td><span class="badge ${{cls}}">${{escHtml(g.utilization_status)}}</span></td>
        <td class="num">${{fmtNum(g.pce_pct, 1)}}%</td>
        <td class="num">${{fmtNum(g.median_cycle_hrs, 1)}}</td>
        <td class="num">${{fmtNum(g.sla_breach_pct, 1)}}%</td>
        <td class="num">${{fmtNum(g.reopen_rate_pct, 2)}}%</td>
        <td class="num">${{fmtNum(g.fgr_rate_pct, 1)}}%</td>
      </tr>`;
    }}).join("")}}</tbody></table>`;
}}

function renderPriorityTable() {{
  const val = document.getElementById("prio-filter").value;
  const rows = val === "ALL" ? D.priorities : D.priorities.filter(p => p.priority === val);
  document.getElementById("tbl-priority").innerHTML = `<table>
    <thead><tr>
      <th>Priority</th><th class="num">Tickets</th><th class="num">Share</th>
      <th class="num">Med Hrs</th><th class="num">Mean Hrs</th><th class="num">PCE %</th>
      <th class="num">SLA Breach</th><th class="num">Reopen %</th><th class="num">Reassigned %</th><th class="num">FGR %</th>
    </tr></thead>
    <tbody>${{rows.map(p =>
      `<tr><td><strong>${{escHtml(p.priority)}}</strong></td><td class="num">${{fmtNum(p.tickets_resolved)}}</td><td class="num">${{fmtNum(p.share_pct, 1)}}%</td>
      <td class="num">${{fmtNum(p.median_cycle_hrs, 1)}}</td><td class="num">${{fmtNum(p.mean_cycle_hrs, 1)}}</td><td class="num">${{fmtNum(p.pce_pct, 1)}}%</td>
      <td class="num">${{fmtNum(p.sla_breach_pct, 1)}}%</td><td class="num">${{fmtNum(p.reopen_rate_pct, 2)}}%</td><td class="num">${{fmtNum(p.reassigned_pct, 1)}}%</td><td class="num">${{fmtNum(p.fgr_rate_pct, 1)}}%</td></tr>`
    ).join("")}}</tbody></table>`;
}}

// Initialize header KPIs and ONLY the visible initial tab (lazy-render others on click)
safeRun("Headline KPIs", "headline-kpis", initHeaderAndKPIs);
renderTabIfNeeded("swimlane");
document.querySelectorAll(".tab-btn").forEach((btn, idx, list) => {{
  const pid = btn.getAttribute("aria-controls");
  const panel = pid ? document.getElementById(pid) : null;
  if (panel) {{ panel.setAttribute("role", "tabpanel"); panel.setAttribute("aria-labelledby", btn.id); panel.setAttribute("aria-hidden", String(!panel.classList.contains("active"))); }}
  btn.addEventListener("keydown", e => {{
    if (e.key === "ArrowRight" || e.key === "ArrowLeft") {{ e.preventDefault(); const nxt = list[(idx + (e.key === "ArrowRight" ? 1 : -1) + list.length) % list.length]; switchTab(nxt.dataset.tab, nxt); nxt.focus(); }}
  }});
}});
</script>
</body>
</html>
"""
    out_path = DASHBOARD_DIR / "index.html"
    out_path.write_text(html, encoding="utf-8")
    return out_path
