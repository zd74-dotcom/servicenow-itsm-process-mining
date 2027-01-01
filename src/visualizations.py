"""Publication-grade matplotlib/seaborn visualizations (200 DPI)."""
from typing import Any, Dict, List

import matplotlib
matplotlib.use("Agg")
import matplotlib.patches as mpatches
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .config import FIGURES_DIR, PALETTE, ensure_dirs

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "axes.edgecolor": "#CBD5E1",
    "axes.linewidth": 0.9,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "grid.color": "#E2E8F0",
    "grid.linestyle": "--",
    "grid.linewidth": 0.7,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def plot_swimlane_process_map(pm: Dict[str, Any], dq: Dict[str, Any]) -> None:
    """Figure 1: Executive 4-lane Swimlane Process Map with real volumes & loops."""
    lane_nodes = pm["swimlane_nodes"].set_index("swimlane")
    lane_edges = pm["swimlane_edges"]
    dfg = pm["dfg"]

    def _edge_count(src_s: str, dst_s: str) -> int:
        sub = dfg[(dfg["source_state"] == src_s) & (dfg["target_state"] == dst_s)]
        return int(sub["transition_count"].sum()) if len(sub) else 0

    def _lane_edge_count(label_substr: str) -> int:
        sub = lane_edges[lane_edges["handoff_label"].str.contains(label_substr, regex=False)]
        return int(sub["handoff_count"].sum()) if len(sub) else 0

    total_tickets = dq["unique_tickets"]
    reopen_cnt = dq["reopened_tickets_count"]
    reassigned_cnt = dq["reassigned_tickets_count"]

    fig, ax = plt.subplots(figsize=(14, 7.8), dpi=200)
    ax.set_xlim(0, 14)
    ax.set_ylim(0, 8.2)
    ax.axis("off")

    # Title banner
    ax.text(0.25, 7.82, "ServiceNow Incident Management — As-Is Swimlane Process Map",
            fontsize=15.5, fontweight="bold", color=PALETTE["navy"])
    ax.text(0.25, 7.46,
            f"Derived from {dq['raw_rows']:,} event-log rows across {total_tickets:,} tickets "
            f"| Reassigned: {dq['reassigned_rate_pct']:.1f}% | SLA Breached: {dq['sla_breach_rate_pct']:.1f}%",
            fontsize=9.5, color=PALETTE["slate"])

    # 4 horizontal swimlanes (top to bottom)
    lanes = [
        ("End User / Caller", 5.55, 1.55, "#EFF6FF", PALETTE["blue"]),
        ("Service Desk /\nIntake (L1)", 3.85, 1.55, "#F0FDFA", PALETTE["teal"]),
        ("Support Groups\n(L2 / L3)", 1.95, 1.75, "#F8FAFC", PALETTE["navy"]),
        ("External Vendor /\nProblem Mgmt", 0.30, 1.50, "#FFF7ED", PALETTE["orange"]),
    ]

    for label, y0, h, bg, accent in lanes:
        rect = mpatches.FancyBboxPatch(
            (0.2, y0), 13.55, h, boxstyle="round,pad=0.03,rounding_size=0.08",
            facecolor=bg, edgecolor="#CBD5E1", linewidth=1.0, zorder=1
        )
        ax.add_patch(rect)
        # Left lane header strip
        hdr = mpatches.FancyBboxPatch(
            (0.2, y0), 1.95, h, boxstyle="round,pad=0.03,rounding_size=0.08",
            facecolor=accent, edgecolor=accent, linewidth=0.5, zorder=2
        )
        ax.add_patch(hdr)
        ax.text(1.17, y0 + h / 2, label, color="white", fontsize=9.5,
                fontweight="bold", ha="center", va="center", zorder=3)

    def _box(x, y, w, h, title, subtitle, fc="white", ec=PALETTE["navy"], lw=1.4, tc=PALETTE["navy"]):
        p = mpatches.FancyBboxPatch(
            (x, y), w, h, boxstyle="round,pad=0.04,rounding_size=0.10",
            facecolor=fc, edgecolor=ec, linewidth=lw, zorder=4
        )
        ax.add_patch(p)
        ax.text(x + w / 2, y + h * 0.63, title, fontsize=8.8, fontweight="bold",
                color=tc, ha="center", va="center", zorder=5)
        ax.text(x + w / 2, y + h * 0.28, subtitle, fontsize=7.4,
                color=PALETTE["slate"], ha="center", va="center", zorder=5)

    def _arrow(x1, y1, x2, y2, color=PALETTE["slate"], label=None, lx=None, ly=None,
               rad=0.0, ls="-", lw=1.6, lcolor=None):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(
                arrowstyle="-|>,head_length=0.55,head_width=0.32",
                color=color, lw=lw, ls=ls,
                connectionstyle=f"arc3,rad={rad}",
            ),
            zorder=3.5,
        )
        if label:
            tx = (x1 + x2) / 2 if lx is None else lx
            ty = (y1 + y2) / 2 if ly is None else ly
            ax.text(tx, ty, label, fontsize=7.2, fontweight="bold",
                    color=lcolor or color, ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.88),
                    zorder=6)

    # Pull real metrics
    u_med = float(lane_nodes.loc["End User / Caller", "median_ticket_hrs"]) if "End User / Caller" in lane_nodes.index else 0.0
    u_tix = int(lane_nodes.loc["End User / Caller", "unique_tickets"]) if "End User / Caller" in lane_nodes.index else 0
    l1_med = float(lane_nodes.loc["Service Desk / Intake (L1)", "median_ticket_hrs"]) if "Service Desk / Intake (L1)" in lane_nodes.index else 0.0
    l2_med = float(lane_nodes.loc["Support Groups (L2/L3)", "median_ticket_hrs"]) if "Support Groups (L2/L3)" in lane_nodes.index else 0.0
    v_med = float(lane_nodes.loc["External Vendor / Problem Mgmt", "median_ticket_hrs"]) if "External Vendor / Problem Mgmt" in lane_nodes.index else 0.0
    v_tix = int(lane_nodes.loc["External Vendor / Problem Mgmt", "unique_tickets"]) if "External Vendor / Problem Mgmt" in lane_nodes.index else 0

    # End User Lane boxes
    _box(2.55, 5.95, 2.0, 0.80, "Report Incident", f"{total_tickets:,} tickets opened\n(Phone: 99.1%)", ec=PALETTE["blue"])
    _box(6.20, 5.95, 2.45, 0.80, "Awaiting User Info", f"{u_tix:,} tickets | med {u_med:.1f} hrs\n(NVA Wait: 29.2% of total hrs)", fc="#FEF2F2", ec=PALETTE["coral"], tc=PALETTE["coral"])
    _box(10.65, 5.95, 2.65, 0.80, "Confirm / Reject Fix", f"{reopen_cnt:,} reopened ({dq['reopened_rate_pct']:.2f}%)\nTriggers Rework Loop", ec=PALETTE["blue"])

    # L1 Intake Lane boxes
    _box(2.55, 4.22, 2.55, 0.82, "New / Intake Triage", f"Med {l1_med:.1f} hrs | 26.1% of total hrs\n(Queue Delay Before Active)", fc="#FEF3C7", ec=PALETTE["amber"], tc="#92400E")

    # L2/L3 Support Groups Lane boxes
    _box(4.65, 2.38, 2.50, 0.88, "Active Investigation", f"Med {l2_med:.1f} hrs across lane\nValue-Added: 33.3% (PCE)", ec=PALETTE["navy"])
    _box(7.85, 2.38, 2.15, 0.88, "Reassignment Hub", f"{reassigned_cnt:,} tickets ({dq['reassigned_rate_pct']:.1f}%)\n≥2 hops: {kpis['headline']['reassigned_2plus_pct']:.1f}% of resolved tickets", fc="#FEF2F2", ec=PALETTE["coral"], tc=PALETTE["coral"])
    _box(10.65, 2.38, 2.65, 0.88, "Resolved → Closed", f"{dq['valid_resolved_tickets']:,} resolved w/ timestamp\nAuto-close lag: med {dq['auto_close_lag_median_hrs']:.0f}h", fc="#ECFDF5", ec=PALETTE["emerald"], tc="#065F46")

    # Vendor / Problem Lane box
    _box(5.65, 0.65, 3.60, 0.80, "Awaiting Vendor / Problem / Evidence", f"{v_tix:,} tickets | med {v_med:.1f} hrs\n(9.0% of total cycle hrs)", fc="#FFFBEB", ec=PALETTE["orange"], tc="#9A3412")

    # Primary forward arrows
    _arrow(3.55, 5.95, 3.55, 5.04, PALETTE["blue"], "Log ticket", lx=2.95, ly=5.50)
    _arrow(5.10, 4.45, 5.65, 3.26, PALETTE["teal"], "Assign to\nL2/L3", lx=4.80, ly=3.92)
    _arrow(7.15, 2.82, 7.85, 2.82, PALETTE["slate"])
    _arrow(10.00, 2.82, 10.65, 2.82, PALETTE["emerald"], "Fix", lx=10.33, ly=3.02)

    # Ping-pong loop on Reassignment Hub
    _arrow(8.92, 2.38, 5.90, 2.38, PALETTE["coral"], "NVA Ping-Pong Loop (reassignment_count ≥ 1)", lx=7.42, ly=1.96, rad=-0.26, ls="--", lw=1.7)

    # Support <-> End User (Awaiting User Info)
    _arrow(6.55, 3.26, 6.95, 5.95, PALETTE["coral"], "Request info\n(NVA wait)", lx=6.02, ly=4.72, ls="-", lw=1.5)
    _arrow(7.95, 5.95, 7.30, 3.26, PALETTE["teal"], "User reply", lx=8.12, ly=4.72, lw=1.4)

    # Support -> End User Confirm -> Rework loop
    _arrow(11.65, 3.26, 11.65, 5.95, PALETTE["emerald"], "Notify fix", lx=11.05, ly=4.68, lw=1.4)
    _arrow(12.35, 5.95, 12.35, 3.26, PALETTE["coral"], "Reject / Reopen\n(Rework)", lx=13.02, ly=4.68, ls="--", lw=1.5)

    # Support <-> Vendor
    _arrow(6.15, 2.38, 6.55, 1.45, PALETTE["orange"], "Escalate", lx=5.82, ly=1.82, lw=1.4)
    _arrow(8.15, 1.45, 8.45, 2.38, PALETTE["teal"], "Update", lx=8.70, ly=1.82, lw=1.4)

    # Legend strip at bottom
    legend_items = [
        mpatches.Patch(facecolor="#ECFDF5", edgecolor=PALETTE["emerald"], label="Value-Added / Target Completion"),
        mpatches.Patch(facecolor="#FEF2F2", edgecolor=PALETTE["coral"], label="NVA Waste Hotspot (Wait / Ping-Pong)"),
        mpatches.Patch(facecolor="#FEF3C7", edgecolor=PALETTE["amber"], label="Queue Delay (Intake / Vendor)"),
        mpatches.Patch(facecolor="white", edgecolor=PALETTE["navy"], label="Standard Process Step"),
    ]
    ax.legend(handles=legend_items, loc="lower center", bbox_to_anchor=(0.5, -0.02),
              ncol=4, frameon=False, fontsize=8.3)

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "01_swimlane_process_map.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_nva_cycle_time_waterfall(nva: Dict[str, Any]) -> None:
    """Figure 2: Waterfall decomposition of Value-Added vs Non-Value-Added cycle time."""
    decomp = nva["waiting"]["decomposition"].copy()
    pce = nva["waiting"]["pce_first_pass_pct"]
    mean_total = float(decomp["mean_hrs_all_tickets"].sum())

    labels = list(decomp["component"]) + ["Total Cycle\nTime (As-Is)"]
    values = list(decomp["mean_hrs_all_tickets"]) + [mean_total]
    shares = list(decomp["share_of_cycle_time_pct"]) + [100.0]

    colors = [
        PALETTE["emerald"],  # Active First-Pass (VA)
        PALETTE["amber"],    # New Intake Queue
        PALETTE["coral"],    # Awaiting User Info
        PALETTE["orange"],   # Awaiting Vendor
        PALETTE["purple"],   # Awaiting Problem/Evidence
        "#BE123C",           # Rework
        PALETTE["navy"],     # Total
    ]

    bottoms = []
    running = 0.0
    for i, v in enumerate(values):
        if i < len(values) - 1:
            bottoms.append(running)
            running += v
        else:
            bottoms.append(0.0)

    fig, ax = plt.subplots(figsize=(11.5, 6.2), dpi=200)
    x = np.arange(len(labels))
    bars = ax.bar(x, values, bottom=bottoms, color=colors, width=0.62, edgecolor="white", linewidth=1.2, zorder=3)

    # Connector lines
    for i in range(len(values) - 2):
        top = bottoms[i] + values[i]
        ax.plot([x[i] + 0.31, x[i + 1] - 0.31], [top, top], color="#94A3B8", lw=1.0, ls=":", zorder=2)

    for i, (b, bot, v, sh) in enumerate(zip(bars, bottoms, values, shares)):
        y_top = bot + v
        ax.text(b.get_x() + b.get_width() / 2, y_top + 3.2,
                f"{v:.1f} hrs\n({sh:.1f}%)",
                ha="center", va="bottom", fontsize=8.5, fontweight="bold",
                color=PALETTE["navy"] if i == len(values) - 1 else colors[i])

    # Callout box highlighting PCE vs NVA waste
    nva_hrs = mean_total - float(decomp.iloc[0]["mean_hrs_all_tickets"])
    callout = (
        f"Process Cycle Efficiency (PCE): {pce:.1f}%\n"
        f"NVA Time (Queue + Wait + Rework): {100-pce:.1f}% ({nva_hrs:.1f} hrs/ticket)"
    )
    ax.text(0.02, 0.94, callout, transform=ax.transAxes, fontsize=9.5, fontweight="bold",
            color=PALETTE["navy"], va="top",
            bbox=dict(boxstyle="round,pad=0.45", fc="#F1F5F9", ec=PALETTE["coral"], lw=1.3))

    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.8, rotation=14, ha="right")
    ax.set_ylabel("Mean Hours per Resolved Ticket", fontsize=10, fontweight="bold", color=PALETTE["navy"])
    ax.set_title("Cycle Time Decomposition: Value-Added vs. Non-Value-Added (NVA) Time",
                 fontsize=13.5, fontweight="bold", color=PALETTE["navy"], pad=14)
    ax.set_ylim(0, mean_total * 1.18)
    ax.yaxis.grid(True, zorder=0)

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "02_nva_cycle_time_waterfall.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_reassignment_pingpong_impact(nva: Dict[str, Any]) -> None:
    """Figure 3: Dual-panel impact of reassignment ping-pong on cycle time & defect rates."""
    b = nva["pingpong"]["by_bucket"]
    x = np.arange(len(b))
    labels = [f"{r}\n({sh:.1f}% tix)" for r, sh in zip(b["reassignment_bucket"], b["ticket_share_pct"])]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.4), dpi=200)

    # Left panel: Mean & Median cycle time hrs
    w = 0.36
    b1 = ax1.bar(x - w / 2, b["mean_cycle_hrs"], width=w, color=PALETTE["blue"], label="Mean Cycle Time (hrs)", zorder=3)
    b2 = ax1.bar(x + w / 2, b["median_cycle_hrs"], width=w, color=PALETTE["teal"], label="Median Cycle Time (hrs)", zorder=3)
    for bar in b1:
        ax1.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 7,
                 f"{bar.get_height():.0f}h", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=PALETTE["blue"])
    for bar in b2:
        ax1.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 7,
                 f"{bar.get_height():.0f}h", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color=PALETTE["teal"])
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.8)
    ax1.set_xlabel("Reassignment Count (Share of Tickets)", fontsize=9.8, fontweight="bold", color=PALETTE["navy"])
    ax1.set_ylabel("Resolution Cycle Time (Hours)", fontsize=9.8, fontweight="bold", color=PALETTE["navy"])
    ax1.set_title("Cycle Time Escalation by Reassignments", fontsize=12, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax1.set_ylim(0, float(b["mean_cycle_hrs"].max()) * 1.22)
    ax1.legend(frameon=False, fontsize=8.6, loc="upper left")
    ax1.yaxis.grid(True, zorder=0)

    # Right panel: SLA breach % & reopen %
    ax2.plot(x, b["sla_breach_pct"], marker="o", ms=7.5, lw=2.4, color=PALETTE["coral"], label="SLA Breach Rate (%)", zorder=4)
    for xi, yi in zip(x, b["sla_breach_pct"]):
        ax2.text(xi, yi + 2.4, f"{yi:.1f}%", ha="center", va="bottom", fontsize=8.2, fontweight="bold", color=PALETTE["coral"])
    ax2.set_ylabel("SLA Breach Rate (%)", fontsize=9.8, fontweight="bold", color=PALETTE["coral"])
    ax2.set_ylim(0, max(float(b["sla_breach_pct"].max()) * 1.22, 85))
    ax2.set_xticks(x)
    ax2.set_xticklabels(labels, fontsize=8.8)
    ax2.set_xlabel("Reassignment Count (Share of Tickets)", fontsize=9.8, fontweight="bold", color=PALETTE["navy"])
    ax2.yaxis.grid(True, zorder=0)

    ax2_r = ax2.twinx()
    ax2_r.spines["top"].set_visible(False)
    ax2_r.spines["right"].set_color(PALETTE["purple"])
    ax2_r.plot(x, b["reopen_pct"], marker="s", ms=6.5, lw=2.2, ls="--", color=PALETTE["purple"], label="Reopen Rate (%)", zorder=4)
    for xi, yi in zip(x, b["reopen_pct"]):
        ax2_r.text(xi, yi + 0.16, f"{yi:.2f}%", ha="center", va="bottom", fontsize=7.6, color=PALETTE["purple"])
    ax2_r.set_ylabel("Reopen Rate (%)", fontsize=9.8, fontweight="bold", color=PALETTE["purple"])
    ax2_r.set_ylim(0, max(float(b["reopen_pct"].max()) * 1.45, 4.0))

    lines1, lbl1 = ax2.get_legend_handles_labels()
    lines2, lbl2 = ax2_r.get_legend_handles_labels()
    ax2.legend(lines1 + lines2, lbl1 + lbl2, frameon=False, fontsize=8.5, loc="upper left")
    ax2.set_title("Defect Rate Escalation (SLA Breach & Reopen)", fontsize=12, fontweight="bold", color=PALETTE["navy"], pad=10)

    fig.suptitle("Reassignment 'Ping-Pong' Impact on Speed & Service Quality",
                 fontsize=14, fontweight="bold", color=PALETTE["navy"], y=1.02)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "03_reassignment_pingpong_impact.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_redesign_scenarios_ci(redesign: Dict[str, Any]) -> None:
    """Figure 4: Counterfactual redesign scenarios — % cycle time reduction with 95% bootstrap CIs."""
    sc = redesign["scenarios"].copy()
    sc = sc[sc["key"] != "baseline"].reset_index(drop=True)

    y = np.arange(len(sc))
    vals = sc["pct_mean_reduction"].values
    err_low = np.maximum(vals - sc["pct_mean_ci_low"].values, 0.0)
    err_high = np.maximum(sc["pct_mean_ci_high"].values - vals, 0.0)

    colors = []
    for k in sc["key"]:
        if k == "combined_base":
            colors.append(PALETTE["emerald"])
        elif k.startswith("combined"):
            colors.append(PALETTE["teal"])
        else:
            colors.append(PALETTE["blue"])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.5, 5.8), dpi=200, gridspec_kw={"width_ratios": [1.35, 1.0]})

    # Left: % Mean Reduction with 95% bootstrap CI
    bars = ax1.barh(y, vals, color=colors, height=0.60, zorder=3)
    ax1.errorbar(vals, y, xerr=[err_low, err_high], fmt="none", ecolor=PALETTE["navy"],
                 elinewidth=1.4, capsize=4, zorder=4)
    for yi, v, lo, hi, mean_h in zip(y, vals, sc["pct_mean_ci_low"], sc["pct_mean_ci_high"], sc["mean_cycle_hrs"]):
        ax1.text(hi + 0.6, yi, f"-{v:.1f}%  [CI: {lo:.1f}–{hi:.1f}%]  ({mean_h:.1f}h)",
                 va="center", fontsize=8.0, fontweight="bold", color=PALETTE["navy"])

    ax1.set_yticks(y)
    ax1.set_yticklabels(sc["scenario"], fontsize=8.9)
    ax1.invert_yaxis()
    ax1.set_xlabel("% Reduction in Mean Resolution Cycle Time (95% Bootstrap CI)", fontsize=9.6, fontweight="bold", color=PALETTE["navy"])
    ax1.set_title("Projected Cycle-Time Reduction by Scenario", fontsize=12, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax1.set_xlim(0, float(sc["pct_mean_ci_high"].max()) + 16.5)
    ax1.xaxis.grid(True, zorder=0)

    # Right: Annualized Hours Saved (in thousands) & SLA Breach % Improvement
    ann_k = sc["annualized_hrs_saved"].values / 1000.0
    bars2 = ax2.barh(y, ann_k, color=colors, height=0.60, zorder=3)
    for yi, ak, pp in zip(y, ann_k, sc["est_sla_pp_reduction"]):
        ax2.text(ak + 12, yi, f"{ak:,.0f}k hrs/yr  (−{pp:.1f}pp SLA)",
                 va="center", fontsize=7.9, fontweight="bold", color=PALETTE["slate"])
    ax2.set_yticks(y)
    ax2.set_yticklabels([""] * len(sc))
    ax2.invert_yaxis()
    ax2.set_xlabel("Annualized Ticket-Wait Hours Eliminated (Thousands)", fontsize=9.6, fontweight="bold", color=PALETTE["navy"])
    ax2.set_title("Annualized Hours & Est. SLA Impact", fontsize=12, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax2.set_xlim(0, float(ann_k.max()) * 1.48)
    ax2.xaxis.grid(True, zorder=0)

    base_mean = float(redesign["scenarios"].loc[redesign["scenarios"]["key"] == "baseline", "mean_cycle_hrs"].iloc[0])
    fig.suptitle(f"Workflow Redesign Impact Model (Baseline Mean: {base_mean:.1f} hrs | 1,000-Iter Bootstrap CIs)",
                 fontsize=13.5, fontweight="bold", color=PALETTE["navy"], y=1.01)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "04_redesign_scenarios_ci.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_kpi_throughput_defects_trend(kpis: Dict[str, Any]) -> None:
    """Figure 5: Weekly Throughput & Defect Rate time series."""
    wk = kpis["weekly"].copy()
    wk = wk.loc[~wk["is_partial_week"]].reset_index(drop=True)
    dates = pd.to_datetime(wk["week_start"])

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12.6, 7.2), dpi=200, sharex=True)

    # Top panel: Throughput (Opened vs Resolved + 4-wk rolling avg)
    ax1.bar(dates, wk["tickets_resolved"], width=5.0, color="#BAE6FD", edgecolor=PALETTE["sky"], label="Resolved / wk", zorder=2)
    ax1.plot(dates, wk["resolved_4wk_avg"], color=PALETTE["blue"], lw=2.3, label="Resolved (4-wk Avg)", zorder=4)
    ax1.plot(dates, wk["opened_4wk_avg"], color=PALETTE["navy"], lw=2.0, ls="--", label="Opened (4-wk Avg)", zorder=3)
    ax1.set_ylabel("Tickets / Week", fontsize=9.8, fontweight="bold", color=PALETTE["navy"])
    ax1.set_title("Weekly Throughput: Incidents Opened vs. Resolved (Full Weeks)", fontsize=12.5, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax1.legend(frameon=False, ncol=3, loc="upper right", fontsize=8.8)
    ax1.yaxis.grid(True, zorder=0)

    # Bottom panel: Defect rates (only plot high-volume weeks n>=50 to avoid small-sample tail spikes)
    hi_vol = wk["tickets_resolved"] >= 50
    sla_plot = wk["sla_breach_pct"].where(hi_vol, np.nan)
    ro_plot = wk["reopen_rate_pct"].where(hi_vol, np.nan)
    ax2.plot(dates, sla_plot, color=PALETTE["coral"], lw=2.2, marker="o", ms=4.5, label="SLA Breach Rate % (weeks n≥50)", zorder=3)
    if hi_vol.any():
        ax2.axhline(float(wk.loc[hi_vol, "sla_breach_pct"].mean()), color=PALETTE["coral"], ls=":", lw=1.2, alpha=0.7)
    ax2.set_ylabel("SLA Breach Rate (%)", fontsize=9.8, fontweight="bold", color=PALETTE["coral"])
    ax2.set_ylim(0, min(100, float(sla_plot.max()) * 1.20) if hi_vol.any() else 100)
    ax2.yaxis.grid(True, zorder=0)

    # Shade only the trailing low-volume extract tail after the last core week
    if hi_vol.any():
        last_hi = dates[hi_vol].max()
        tail_dates = dates[(dates > last_hi) & (~hi_vol)]
        if len(tail_dates) > 0:
            ax2.axvspan(last_hi, dates.max(), color="#F1F5F9", alpha=0.9, zorder=1)
            ax2.text(
                last_hi + (dates.max() - last_hi) * 0.5,
                ax2.get_ylim()[1] * 0.5,
                "Cohort extract tail\n(n < 50 resolved/wk;\nrates suppressed)",
                ha="center", va="center", fontsize=8.8, color=PALETTE["slate"], style="italic", zorder=2
            )

    ax2_r = ax2.twinx()
    ax2_r.spines["top"].set_visible(False)
    ax2_r.spines["right"].set_color(PALETTE["purple"])
    ax2_r.plot(dates, ro_plot, color=PALETTE["purple"], lw=2.0, ls="--", marker="s", ms=3.8, label="Reopen Rate % (weeks n≥50)", zorder=3)
    ax2_r.set_ylabel("Reopen Rate (%)", fontsize=9.8, fontweight="bold", color=PALETTE["purple"])
    ax2_r.set_ylim(0, max(float(ro_plot.max()) * 1.45, 5.0) if hi_vol.any() else 5.0)

    l1, lb1 = ax2.get_legend_handles_labels()
    l2, lb2 = ax2_r.get_legend_handles_labels()
    ax2.legend(l1 + l2, lb1 + lb2, frameon=False, ncol=2, loc="upper left", fontsize=8.6)
    ax2.set_title("Weekly Defect Rates: SLA Breach % & Reopen % (Core Operating Window n ≥ 50/wk)", fontsize=12.2, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax2.set_xlabel("Week Start Date", fontsize=9.8, fontweight="bold", color=PALETTE["navy"])
    fig.autofmt_xdate()

    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "05_kpi_throughput_defects_trend.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def plot_group_utilization_defect_matrix(kpis: Dict[str, Any]) -> None:
    """Figure 6: Top 15 Assignment Groups — Capacity Utilization & Defect Quadrant."""
    top15 = kpis["groups"].loc[kpis["groups"]["assignment_group"] != "Unassigned"].head(15).copy()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, 6.2), dpi=200)

    # Left: Capacity Utilization (Load vs P90 Capacity)
    u_sorted = top15.sort_values("capacity_utilization_pct", ascending=True)
    y = np.arange(len(u_sorted))
    u_colors = [
        PALETTE["coral"] if v >= 85 else (PALETTE["teal"] if v <= 40 else PALETTE["blue"])
        for v in u_sorted["capacity_utilization_pct"].fillna(0)
    ]
    ax1.barh(y, u_sorted["capacity_utilization_pct"].fillna(0), color=u_colors, height=0.62, zorder=3)
    ax1.axvline(85, color=PALETTE["coral"], ls="--", lw=1.4, label="Bottleneck Threshold (85%)")
    ax1.axvline(40, color=PALETTE["teal"], ls=":", lw=1.2, label="Spare Capacity (40%)")
    for yi, v, tix in zip(y, u_sorted["capacity_utilization_pct"].fillna(0), u_sorted["tickets_resolved"]):
        ax1.text(v + 2, yi, f"{v:.0f}% (n={tix:,})", va="center", fontsize=7.6, color=PALETTE["navy"])
    ax1.set_yticks(y)
    ax1.set_yticklabels(u_sorted["assignment_group"], fontsize=8.5)
    ax1.set_xlabel("Avg Weekly Active Load ÷ P90 Weekly Capacity (%)", fontsize=9.4, fontweight="bold", color=PALETTE["navy"])
    ax1.set_title("Group Capacity Utilization (Top 15 by Volume)", fontsize=11.8, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax1.set_xlim(0, max(float(u_sorted["capacity_utilization_pct"].max()) * 1.25, 115))
    ax1.legend(frameon=False, fontsize=8.0, loc="lower right")
    ax1.xaxis.grid(True, zorder=0)

    # Right: Defect Matrix (SLA Breach % vs Reopen %, sized by ticket volume)
    sizes = np.sqrt(top15["tickets_resolved"].values) * 16.0
    sc = ax2.scatter(
        top15["sla_breach_pct"], top15["reopen_rate_pct"],
        s=sizes, c=top15["pce_pct"], cmap="RdYlGn", vmin=10, vmax=65,
        alpha=0.88, edgecolors=PALETTE["navy"], linewidth=0.9, zorder=4
    )
    cbar = fig.colorbar(sc, ax=ax2, pad=0.02)
    cbar.set_label("Time-Based PCE (%)", fontsize=8.8, color=PALETTE["navy"])

    med_sla = float(top15["sla_breach_pct"].median())
    med_ro = float(top15["reopen_rate_pct"].median())
    ax2.axvline(med_sla, color=PALETTE["muted"], ls="--", lw=1.0, zorder=2)
    ax2.axhline(med_ro, color=PALETTE["muted"], ls="--", lw=1.0, zorder=2)

    for _, row in top15.iterrows():
        ax2.annotate(
            row["assignment_group"],
            (row["sla_breach_pct"], row["reopen_rate_pct"]),
            xytext=(5, 4), textcoords="offset points", fontsize=7.2, color=PALETTE["navy"], zorder=5
        )
    ax2.set_xlim(float(top15["sla_breach_pct"].min()) - 6, float(top15["sla_breach_pct"].max()) + 12)
    ax2.set_ylim(float(top15["reopen_rate_pct"].min()) - 0.25, float(top15["reopen_rate_pct"].max()) + 0.35)
    ax2.set_xlabel("SLA Breach Rate (%)", fontsize=9.4, fontweight="bold", color=PALETTE["navy"])
    ax2.set_ylabel("Reopen Rate (%)", fontsize=9.4, fontweight="bold", color=PALETTE["navy"])
    ax2.set_title("Defect Quadrant (Size = Volume, Color = PCE %)", fontsize=11.8, fontweight="bold", color=PALETTE["navy"], pad=10)
    ax2.grid(True, zorder=0)

    fig.suptitle("Support Group Operational Performance: Utilization, PCE & Defect Rates",
                 fontsize=13.5, fontweight="bold", color=PALETTE["navy"], y=1.01)
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "06_group_utilization_defect_matrix.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def generate_all_figures(
    pm: Dict[str, Any],
    nva: Dict[str, Any],
    redesign: Dict[str, Any],
    kpis: Dict[str, Any],
    dq: Dict[str, Any],
) -> List[str]:
    """Generate all 6 publication-grade PNG figures and return saved filenames."""
    ensure_dirs()
    plot_swimlane_process_map(pm, dq)
    plot_nva_cycle_time_waterfall(nva)
    plot_reassignment_pingpong_impact(nva)
    plot_redesign_scenarios_ci(redesign)
    plot_kpi_throughput_defects_trend(kpis)
    plot_group_utilization_defect_matrix(kpis)
    return [
        "01_swimlane_process_map.png",
        "02_nva_cycle_time_waterfall.png",
        "03_reassignment_pingpong_impact.png",
        "04_redesign_scenarios_ci.png",
        "05_kpi_throughput_defects_trend.png",
        "06_group_utilization_defect_matrix.png",
    ]
