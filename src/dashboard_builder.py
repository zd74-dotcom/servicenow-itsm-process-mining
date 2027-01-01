"""Self-contained interactive HTML5 executive dashboard (works completely offline)."""
import json
import math
from pathlib import Path
from typing import Any, Dict

import numpy as np
import pandas as pd
import plotly

from .config import DASHBOARD_DIR, FIGURES_DIR, REDESIGN_SCENARIOS, ensure_dirs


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
        return v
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
        },
        "headline": kpis["headline"],
        "dq": dq,
        "triage": redesign["triage"],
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
        "presets": REDESIGN_SCENARIOS,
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
        f"{dq['raw_rows']:,} events &middot; {dq['unique_tickets']:,} incidents &middot; "
        f"{dq['valid_resolved_tickets']:,} valid resolution windows &middot; {payload['meta']['date_range']}"
    )
    template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    workflow = (FIGURES_DIR / "workflow_changes.svg").read_text(encoding="utf-8")
    html = (template.replace("@@HEADER_SUB@@", header_sub)
            .replace("@@WORKFLOW@@", workflow)
            .replace("@@PLOTLY_INLINE@@", plotly_inline)
            .replace("@@DATA_JSON@@", data_json))
    out_path = DASHBOARD_DIR / "index.html"
    out_path.write_text(html, encoding="utf-8")
    return out_path
