"""End-to-end orchestrator for the ServiceNow ITSM Process Mining & Redesign project."""
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import EXECUTIVE_SUMMARY_PATH, ensure_dirs
from src.dashboard_builder import _sanitize_for_json, build_dashboard
from src.triage import build_triage
from src.report_generator import write_reports
from src.data_loader import run_data_prep
from src.kpi_engine import run_kpi_engine
from src.nva_analysis import run_nva_analysis
from src.process_mining import run_process_mining
from src.redesign_model import run_redesign_model
from src.visualizations import generate_all_figures


def main() -> None:
    ensure_dirs()
    print("[1/6] Loading raw events & computing exact interval dwell times ...")
    events, tickets, dq = run_data_prep(save=True)
    print(
        f"      Loaded {dq['raw_rows']:,} events -> {dq['unique_tickets']:,} unique tickets "
        f"({dq['valid_resolved_tickets']:,} valid resolved; dwell invariant max diff = "
        f"{dq['dwell_invariant_max_abs_diff_hrs']} hrs)"
    )

    print("[2/6] Running process mining (DFG, swimlanes, ping-pong pairs, variants) ...")
    pm = run_process_mining(events, tickets, save=True)
    print(
        f"      Computed {len(pm['dfg'])} DFG transitions, {len(pm['pingpong_directed'])} "
        f"directed group handoff pairs, top {len(pm['variants'])} variants."
    )

    print("[3/6] Reconciling seven recorded time categories ...")
    nva = run_nva_analysis(tickets, save=True)
    print(
        f"      First-pass Active / resolution time = {nva['waiting']['pce_first_pass_pct']:.2f}% "
        f"| Other states = {nva['waiting']['nonfirst_pass_pct']:.2f}%"
    )

    print("[4/6] Fitting regressions & running counterfactual redesign simulator (1,000 bootstrap iters) ...")
    redesign = run_redesign_model(tickets, n_boot=1000, save=True)
    redesign["triage"] = build_triage(events, tickets)
    sc = redesign["scenarios"]
    base_row = sc.loc[sc["key"] == "combined_base"].iloc[0]
    cons_row = sc.loc[sc["key"] == "combined_conservative"].iloc[0]
    opt_row = sc.loc[sc["key"] == "combined_optimistic"].iloc[0]
    print(
        f"      Combined Base reduction: -{base_row['pct_mean_reduction']:.2f}% "
        f"[95% CI: {base_row['pct_mean_ci_low']:.2f}% to {base_row['pct_mean_ci_high']:.2f}%] "
        f"({base_row['total_hrs_saved']:,.0f} modeled cohort hours)"
    )

    print("[5/6] Computing dashboard KPIs (throughput and service quality) ...")
    kpis = run_kpi_engine(events, tickets, save=True)
    hl = kpis["headline"]
    print(
        f"      Avg Weekly Throughput: {hl['avg_weekly_throughput']:.1f} | "
        f"SLA Breach: {hl['sla_breach_pct']:.2f}% | Reopen: {hl['reopen_rate_pct']:.2f}% | "
        f"FGR: {hl['fgr_rate_pct']:.2f}% | High throughput ratios: {hl['high_ratio_groups_count']}"
    )

    print("[6/6] Rendering 6 publication-grade figures & interactive offline HTML dashboard ...")
    figs = generate_all_figures(pm, nva, redesign, kpis, dq)
    dash_path = build_dashboard(pm, nva, redesign, kpis, dq)

    exec_summary = {
        "data_quality": dq,
        "headline_kpis": hl,
        "triage": redesign["triage"],
        "nva_summary": {
            "pce_first_pass_pct": nva["waiting"]["pce_first_pass_pct"],
            "nonfirst_pass_pct": nva["waiting"]["nonfirst_pass_pct"],
            "total_cycle_hrs": nva["waiting"]["total_cycle_hrs"],
            "total_rework_hrs": nva["rework"]["total_rework_hrs"],
            "decomposition": nva["waiting"]["decomposition"].to_dict(orient="records"),
            "reassignment_buckets": nva["pingpong"]["by_bucket"].to_dict(orient="records"),
        },
        "redesign_highlights": {
            "conservative": cons_row.to_dict(),
            "base": base_row.to_dict(),
            "optimistic": opt_row.to_dict(),
            "all_scenarios": sc.to_dict(orient="records"),
            "empirical_crosscheck": redesign["empirical_crosscheck"],
        },
        "regression_summary": redesign["regression_summary"],
        "top_pingpong_directed": pm["pingpong_directed"].head(10).to_dict(orient="records"),
        "top_variants": pm["variants"].head(5).to_dict(orient="records"),
        "priority_kpis": kpis["priorities"].to_dict(orient="records"),
        "top_groups": kpis["groups"].loc[kpis["groups"]["assignment_group"] != "Unassigned"].head(10).to_dict(orient="records"),
        "figures": [f"reports/figures/{name}" for name in figs],
        "dashboard_path": str(dash_path.relative_to(PROJECT_ROOT)),
    }

    with open(EXECUTIVE_SUMMARY_PATH, "w", encoding="utf-8") as f:
        json.dump(_sanitize_for_json(exec_summary), f, indent=2, allow_nan=False)
    write_reports(json.loads(EXECUTIVE_SUMMARY_PATH.read_text(encoding="utf-8")))

    print(f"\n[DONE] Saved executive summary -> {EXECUTIVE_SUMMARY_PATH}")
    print(f"[DONE] Saved {len(figs)} figures -> {PROJECT_ROOT / 'reports' / 'figures'}")
    print(f"[DONE] Saved interactive dashboard -> {dash_path}")


if __name__ == "__main__":
    main()
