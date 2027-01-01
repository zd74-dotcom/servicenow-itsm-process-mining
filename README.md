# ServiceNow ITSM Process Mining & Workflow Redesign

An end-to-end operations analytics, process mining, and workflow redesign case study built on the real-world **ServiceNow Incident Management Enriched Event Log** ([Kaggle: `mexwell/incident-event-log-dataset`](https://www.kaggle.com/datasets/mexwell/incident-event-log-dataset) / [UCI ML Repository #498](https://archive.ics.uci.edu/dataset/498/incident+management+process+enriched+event+log)): **141,712 audit events** across **24,918 unique incidents** (23,362 resolved with valid resolution timestamps; 36 columns).

---

## Executive Findings at a Glance

| Metric | Value | Why It Matters |
|---|---:|---|
| **Process Cycle Efficiency (PCE)** | **33.3%** | Only one-third of resolution elapsed time is first-pass active work; **66.7%** is queue, waiting, or rework (NVA). |
| **Median / Mean Resolution Cycle Time** | **22.1h / 178.2h** | Right-skewed tail driven by multi-hop reassignments, `Awaiting User Info` stalls, and vendor waits. |
| **Auto-Close Lag (Excluded)** | **120.6h median** | Excluded from resolution cycle time (`closed_at - resolved_at`) to prevent ~5-day administrative inflation. |
| **Reassignment Rate (`≥1` hop / `≥2` hops)** | **48.6% / 22.0%** | Nearly half of resolved tickets leave their initial group; `4+` hop tickets hit **81.0% SLA breach** & **4.21% reopen**. |
| **Overall SLA Breach Rate (`made_sla=False`)** | **38.2%** | **P1 Critical: 98.2% breached**, **P2 High: 99.5% breached** — acute governance risk on urgent tickets. |
| **Reopen Rate (`reopen_count > 0`)** | **1.17%** | 274 reopened tickets (plus post-first-resolution rework totaling **2.4%** of all cycle hours). |
| **First-Group Resolution (FGR)** | **51.1%** | Tickets resolved with zero reassignments and zero reopens. |
| **Projected Cycle-Time Reduction (Base)** | **-17.7%** | **95% Bootstrap CI: [17.0%–18.3%]**, ~**760.7k annualized ticket-wait hrs saved** (strictly floored at active work). |

> **Data Integrity Guarantee:** Every event dwell interval is clipped strictly to `[opened_at, resolved_at]`, producing **0.0 hrs max additive error** across **100.0% (23,362 / 23,362)** valid resolved tickets.

---

## 1. Swimlane Process Map (As-Is)

Tickets flow across four explicit operational swimlanes: **End User / Caller**, **Service Desk / Intake (L1)**, **Support Groups (L2/L3)**, and **External Vendor / Problem Mgmt**.

![Swimlane Process Map](reports/figures/01_swimlane_process_map.png)

---

## 2. Non-Value-Added (NVA) Waste Quantification

### A. Waiting & Queue Waste vs. Active Work
| Dwell Component | Classification | Mean Hrs / Ticket | Share of Total Time |
|---|---|---:|---:|
| Active (First-Pass) | Value-Added | 59.35 hrs | **33.31%** |
| Awaiting User Info | NVA (Wait) | 52.00 hrs | **29.18%** |
| New (Intake Queue) | NVA (Queue) | 46.49 hrs | **26.09%** |
| Awaiting Vendor | NVA (Wait) | 11.49 hrs | **6.45%** |
| Awaiting Problem / Evidence | NVA (Wait) | 4.51 hrs | **2.53%** |
| Rework (Post-First-Resolved) | NVA (Rework) | 4.34 hrs | **2.43%** |

![NVA Cycle Time Waterfall](reports/figures/02_nva_cycle_time_waterfall.png)

### B. Reassignment "Ping-Pong" Escalation
| Reassignments | Ticket Share | Median Cycle Hrs | Mean Cycle Hrs | SLA Breach % | Reopen % |
|---:|---:|---:|---:|---:|---:|
| 0 | 51.38% | 0.68h | 94.98h | 22.93% | 0.51% |
| 1 | 26.66% | 42.05h | 173.32h | 42.85% | 1.01% |
| 2 | 9.77% | 102.97h | 315.63h | 60.14% | 1.97% |
| 3 | 5.28% | 146.10h | 372.60h | 67.10% | 3.00% |
| 4+ | 6.91% | 239.31h | 472.47h | 81.04% | 4.21% |

![Reassignment Ping-Pong Impact](reports/figures/03_reassignment_pingpong_impact.png)

---

## 3. Cycle-Time Regression & Defensible Redesign Model

### Controlled Regression (P99-Winsorized OLS, HC3 Robust SEs, `n = 23,362`, `R² = 0.307`)
Controlling for priority, contact channel, and top incident categories:
- **Each additional reassignment (`+1 hop`):** **+42.7 hrs** (95% CI: `[38.5, 46.9]`, `p < 0.001`)
- **Each reopen (`+1 rework loop`):** **+67.3 hrs** (95% CI: `[26.3, 108.3]`, `p = 0.0013`)
- **Entering `Awaiting User Info`:** **+173.4 hrs** (95% CI: `[159.9, 186.9]`, `p < 0.001`)
- **Entering `Awaiting Vendor`:** **+1,627.7 hrs** (95% CI: `[1,497.6, 1,757.8]`, `p < 0.001` — rare extreme-tail vendor tickets)

### Counterfactual Workflow Redesign Scenarios (1,000-Iter Bootstrap 95% CIs)
All scenarios enforce a **non-overlapping savings safeguard** (no double-counting between misrouting wait and direct wait/rework savings) and strictly floor every ticket at its observed `hrs_active_first_pass`.

| Scenario | Mean Hrs | % Reduction | 95% Bootstrap CI | Annualized Hrs Saved | Est. SLA Breach |
|---|---:|---:|---:|---:|---:|
| Baseline (As-Is) | 178.2h | 0.0% | — | — | 38.22% |
| Lever 1: Auto-Routing (Cap `≤1`) | 170.7h | **-4.2%** | [3.8%–4.6%] | 181,284 | 37.81% |
| Lever 2: User Follow-Up Nudges | 157.4h | **-11.7%** | [11.1%–12.3%] | 502,747 | 37.53% |
| Lever 3: Vendor SLA Escalation | 175.3h | **-1.6%** | [1.3%–1.9%] | 69,435 | 38.22% |
| Lever 4: Resolution QA Gate | 176.7h | **-0.9%** | [0.7%–1.0%] | 36,698 | 38.18% |
| Combined: Conservative | 157.3h | **-11.7%** | [11.2%–12.2%] | 503,650 | 37.69% |
| **Combined: Base (Recommended)** | **146.7h** | **-17.7%** | **[17.0%–18.3%]** | **760,736** | **36.91%** |
| Combined: Optimistic | 136.6h | **-23.3%** | [22.5%–24.1%] | 1,003,901 | 35.62% |

![Redesign Scenarios](reports/figures/04_redesign_scenarios_ci.png)

---

## 4. Operational Dashboard KPIs

- **Throughput:** **458.0 tickets/week** average across full observation weeks (peak ~2,000/wk in March–May 2016 before the extract cohort tail).
- **Matched Resolution Utilization vs. Pass-Through Triage Hubs:** `11 / 73` low-volume groups (`1–6` resolved tickets each) hit `100%` of their own P90 resolution capacity — **zero high-volume groups (`≥100` resolved) exceed `85%`**. High touched-load ratios highlight L1 routing/triage hubs rather than understaffed resolvers (e.g., `Group 20`: **`41.3%`** matched utilization vs. **`216.6%`** pass-through ratio, **`25.4%`** FGR; `Group 28`: `55.5%` matched vs. `115.2%` pass-through).
- **Defect Rates:** 38.2% SLA breach overall, 1.17% reopen rate, 51.1% First-Group Resolution (FGR).
- **Executive Report, Lever 0 & SPC Control Plan:** See [reports/itsm_executive_report.md](reports/itsm_executive_report.md) for the **Lever 0 P1/P2 Fast-Track Triage replay** (`101` urgent rescues vs. `4` under Base), MNAR censoring audit (`1,556` auto-closed rows), `33.3%` state-level PCE caveat, and 16-week `XmR` / `p-chart` SPC Control Plan.

![Weekly Throughput and Defects](reports/figures/05_kpi_throughput_defects_trend.png)
![Group Utilization and Defect Matrix](reports/figures/06_group_utilization_defect_matrix.png)

---

## Interactive Offline Dashboard & Repository Structure

Open [`dashboard/index.html`](dashboard/index.html) directly in any browser (zero server or internet needed — **single-file HTML with `plotly.min.js` inlined**), or view live once GitHub Pages is enabled at `https://zd74-dotcom.github.io/servicenow-itsm-process-mining/`. Includes:
- Keyboard- & touch-accessible interactive SVG **Swimlane Process Map**
- **Sankey State-Flow** & Top Ping-Pong Pairs / Variants tables
- **NVA Diagnostics** (dwell waterfall, PCE by priority, reassignment escalation, rework hotspots)
- **Live Workflow Redesign Simulator** (264 micro-cohorts, `≤ 0.01 pp` JS↔Python parity)
- **Operational KPIs** (weekly throughput, matched group utilization, defect quadrant, priority filter)

```text
servicenow-itsm-process-mining/
├── .github/workflows/
│   └── ci.yml                    # GitHub Actions CI (syntax, inline JS check & pytest)
├── scripts/
│   ├── download_data.py          # Fetches UCI #498 / Kaggle ServiceNow CSV
│   └── build_notebook.py         # Builds portfolio Jupyter notebook
├── src/
│   ├── config.py                 # Paths, swimlane mappings, redesign scenarios
│   ├── data_loader.py            # Cleaning + exact interval dwell-time engine
│   ├── process_mining.py         # DFG, swimlane edges, ping-pong pairs, variants
│   ├── nva_analysis.py           # Ping-pong, rework, and waiting/PCE metrics
│   ├── redesign_model.py         # HC3 OLS/Log-OLS + counterfactual bootstrap simulator
│   ├── kpi_engine.py             # Weekly, matched group, priority & analyst KPIs
│   ├── visualizations.py         # 6 publication-grade PNG figures (200 DPI)
│   └── dashboard_builder.py      # Single-file offline interactive HTML5 dashboard builder
├── notebooks/
│   └── itsm_process_mining_redesign.ipynb
├── reports/
│   ├── itsm_executive_report.md  # Full DMAIC report, Lever 0, MNAR audit & SPC Control Plan
│   ├── executive_summary.json
│   └── figures/                  # 01–06 PNG charts
├── dashboard/
│   └── index.html                # Self-contained single-file dashboard (Plotly inlined)
├── tests/
│   └── test_pipeline.py          # Automated data, model, parity & artifact tests
├── .gitignore
├── .nojekyll                     # Clean GitHub Pages static serving
├── index.html                    # Root GitHub Pages redirect -> dashboard/
├── LICENSE
├── README.md
├── run_pipeline.py               # End-to-end runner
└── requirements.txt
```

## Quick Start

```bash
pip install -r requirements.txt
python3 scripts/download_data.py
python3 run_pipeline.py
pytest -v tests/test_pipeline.py
python3 -m http.server 8060 --directory dashboard
```

---

## Dataset Attribution & License

- **Code & Documentation License:** Released under the [MIT License](LICENSE).
- **Source Dataset:** **Incident Management Process Enriched Event Log** — [UCI ML Repository #498](https://archive.ics.uci.edu/dataset/498/incident+management+process+enriched+event+log) / [Kaggle `mexwell/incident-event-log-dataset`](https://www.kaggle.com/datasets/mexwell/incident-event-log-dataset) (licensed **CC BY 4.0** by original authors). Raw dataset CSVs are excluded via `.gitignore`; run `python3 scripts/download_data.py` to fetch locally.
