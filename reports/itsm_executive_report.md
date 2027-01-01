# ServiceNow ITSM Process Mining & Workflow Redesign — Executive Report

> **Dataset Provenance:** **Real Enterprise Audit Log** — UCI ML Repository #498 / Kaggle `mexwell/incident-event-log-dataset` (`141,712` state-transition events across `24,918` unique incidents; `23,362` resolved with valid resolution timestamps; `36` attributes).  
> **Data Integrity Guarantee:** Every dwell interval is clipped strictly to `[opened_at, resolved_at]`, achieving **`0.0 hrs` max additive dwell error** across `100.0%` (`23,362 / 23,362`) of valid resolved incidents. Auto-close lag (`120.55 h` median `closed_at − resolved_at`) is excluded so administrative closure does not inflate resolution time.

---

## 1. Executive Summary

Process mining across `23,362` resolved IT incidents reveals that **only `33.3%` (`59.35 h`)** of mean resolution time (`178.17 h`, median **`22.10 h`**, P90 **`381.55 h`**) occurs in the `Active` state — **`66.7%` is queue, wait, or rework**.

| Headline KPI | Current Baseline (As-Is) | Operational Risk / Meaning |
| :--- | ---: | :--- |
| **Resolved Incidents (Valid TS)** | `23,362` *(of `24,918`)* | `1,556` auto-closed without `resolved_at` excluded (see §2 MNAR audit) |
| **Median / Mean / P90 Cycle Time** | `22.10 h` / `178.17 h` / `381.55 h` | Severe right-tail skew driven by reassignments & external waits |
| **State-Level PCE (`Active` Share)** | **`33.31%`** *(upper bound)* | **`66.69%` NVA** (`New` `26.1%`, `User` `29.2%`, `Vendor` `6.5%`, `Problem` `2.5%`, `Rework` `2.4%`) |
| **Overall SLA Breach (`made_sla=False`)** | **`38.22%`** | **Acute urgent crisis:** P1 **`98.15%`**, P2 **`99.51%`** breached |
| **Reassignment Rate (`≥1` / `≥2` hops)** | `48.62%` / `21.96%` | `4+` hop tickets hit **`81.04%` SLA breach** & **`4.21%` reopen** |
| **First-Group Resolution (FGR)** | `51.12%` | Zero reassignments & zero reopens |
| **Reopen Rate (`reopen_count > 0`)** | `1.17%` (`274` tickets) | `828` tickets carry post-first-resolution rework dwell (`2.43%` of hrs) |
| **Base Redesign (Levers 1–4)** | **`146.70 h` (`−17.66%`)** | 95% CI `[16.98%, 18.32%]`; **`760,736` wait-hrs/yr** (`86.84` ticket wait-yrs) |
| **Base + Lever 0 (P1/P2 Fast-Track)** | **`104` urgent rescues** *(vs. `4`)* | Adds targeted triage cutting `hrs_new` & misrouting on P1/P2 (§5) |

---

## 2. Methodological Transparency & Data Audit

1. **State-Level PCE (`33.31%`) Is an Upper Bound — Not Wrench Time:**
   - **`8,678 / 23,362` (`37.15%`)** resolved tickets never entered `Active` (e.g., top variant `New → Resolved → Closed`, `6,281` tickets / `26.89%`), logging **`0.0 h`** `Active`.
   - Conversely, tickets *entering* `Active` (`14,684` tickets) average **`94.43 h`** (median **`3.18 h`**), because ServiceNow mixes overnight/weekend elapsed clock time inside `Active`. Treat `33.31%` as an **upper-bound state-level PCE** — true hands-on analyst time requires badge-in or session logs.
2. **MNAR Censoring Audit (`1,556` Excluded Auto-Closed Tickets, `6.24%`):**
   - All `1,556` excluded rows have `final_state = Closed` with missing `resolved_at`, **`0` P1/P2 tickets**, **`0.006`** mean reassignments (vs. `1.002` in valid rows), and **`11.89%`** SLA breach (vs. `38.22%`).
   - Because these are predominantly simple auto-closed tickets, dropping them slightly **upward-biases** headline SLA breach and reassignment rates.
3. **OLS Endogeneity & Cohort-Tail Skew:**
   - Controlled P99-winsorized HC3 OLS (`n = 23,362`, `R² = 0.3067`) shows strong directional associations (`+42.68 h`/reassignment, `+67.30 h`/reopen, `+173.4 h` `Awaiting User`), but includes post-treatment wait indicators and `final_priority` (`368` tickets changed priority mid-lifecycle).
   - **`22,900 / 23,362` (`98.02%`)** of tickets opened **March–May 2016** (`458/wk` mean vs. `24/wk` median across all 51 full weeks).

---

## 3. Lean Analysis — Dwell Decomposition, TIMWOODS & Ping-Pong

### A. VA / BVA / NVA Dwell Decomposition
| Dwell State | Lean Class | Mean Hrs / Ticket | Share of Cycle | Tickets Affected | Note |
| :--- | :---: | ---: | ---: | ---: | :--- |
| `Active` (First-Pass) | **VA** *(upper bound)* | `59.35 h` | **`33.31%`** | `14,684` (`62.9%`) | Median `3.18 h` when triggered; floored in simulator |
| `Awaiting User Info` | **NVA (Wait)** | `52.00 h` | **`29.18%`** | `5,417` (`23.2%`) | #1 total wait-hour driver (`1.21M` hrs) |
| `New` (Intake Queue) | **NVA (Queue)** | `46.49 h` | **`26.09%`** | `16,367` (`70.1%`) | **Untouched by Base Levers 1–4**; targeted by **Lever 0** |
| `Awaiting Vendor` | **NVA (Wait)** | `11.49 h` | **`6.45%`** | `253` (`1.1%`) | Rare extreme-tail external tickets |
| `Awaiting Problem / Evidence` | **NVA (Wait)** | `4.51 h` | **`2.53%`** | `262` (`1.1%`) | External dependency |
| `Rework` (Post-First-Resolved) | **NVA (Rework)** | `4.34 h` | **`2.43%`** | `828` (`3.5%`) | Source fix `>` stops 554 non-reopened tickets on next rerun |

![NVA Cycle Time Waterfall](figures/02_nva_cycle_time_waterfall.png)

### B. TIMWOODS 8-Waste Mapping
| Waste | ServiceNow Audit Evidence | Countermeasure |
| :--- | :--- | :--- |
| **T — Transportation** | `Group 20 ↔ Group 70` (`1,080` + `790` transfers) & `Group 70 → 39` (`974`) ping-pong loops. | Auto-routing classifier + intake mandatory fields. |
| **I — Inventory** | Backlog spikes in Jun 2016 tail (`median 495.8–817.7 h`, `99–100%` breach). | WIP-age alerts (`>24h P2`, `>72h P3`). |
| **M — Motion** | Analysts manually re-triaging `48.6%` reassigned tickets (`≥1` hop). | Automated category/CI-based assignment rules. |
| **W — Waiting** | `64.3%` pure wait (`User` `29.2%` + `New` `26.1%` + `Vendor` `6.5%` + `Problem` `2.5%`). | **Lever 0** fast-track + 48h auto-nudge + vendor escalation. |
| **O — Overproduction** | `53.0%` P1 / `31.4%` P2 escalated mid-lifecycle after delayed intake. | Dynamic priority intake scoring at ticket creation. |
| **O — Overprocessing** | `120.55 h` median auto-close lag (`Resolved → Closed`) cluttering queues. | Automated 72h zero-touch closure timer. |
| **D — Defects** | `38.22%` SLA breach; `274` reopened tickets (`4.21%` at `4+` hops). | Resolution QA checklist & knowledge-article attachment gate. |
| **S — Skills** | L2/L3 engineers handling L1 intake classification inside `Active`. | Swarming channel reserved for P1/P2; self-service templates for L1. |

---

## 4. Matched Group Utilization vs. L1 Triage Hubs

Replacing the earlier touched-vs-resolved ratio (which flagged `62/73` groups up to `550%`) with **matched resolution utilization** (`avg_weekly_throughput / p90_weekly_capacity × 100`) reveals a completely different operational truth:
- **Matched Overloaded (`≥85%`):** **`11 / 73` groups** — and **every single one has only `1–6` resolved tickets total** (single-week spikes where `avg == p90` = `100.0%`). **Zero** high-volume groups (`≥100` resolved) exceed `85%`.
- **Hidden Bottleneck = Triage Pass-Through Churn:** **`Group 20`** runs at **`41.25%`** matched utilization but **`216.58%`** touched-load pass-through ratio (`25.39%` FGR). **`Group 28`** runs at **`55.53%`** matched vs. **`115.21%`** pass-through (`35.22%` FGR). They are **misrouting hubs**, not understaffed resolvers.

![Group Utilization and Defect Matrix](figures/06_group_utilization_defect_matrix.png)

---

## 5. Redesign Model & **Lever 0: P1/P2 Fast-Track Triage & Swarming**

### Why Base Levers 1–4 Miss the P1/P2 Crisis
Under Base Levers 1–4 (targeting routing `≥2` hops, `User` wait, `Vendor`, `Rework`), **`92.9%` (`286 / 308`)** of SLA breaches avoided are **P3 Moderate**, rescuing only **`2` of `265` P1** and **`2` of `406` P2** breaches:
1. **`hrs_new` Has Zero Lever in Base:** Intake queue accounts for **`35.3%` (`53.82 h`)** of P2 cycle time and **`9.0%` (`24.02 h`)** of P1 cycle time!
2. **Mid-Lifecycle Priority Escalations:** **`53.0%` (`143/270`)** of P1 and **`31.4%` (`128/408`)** of P2 tickets changed priority after creation (`initial_priority != priority`) — tickets sit in slow P3 queues before getting escalated!
3. **Physical Active Floor & Proxy Mismatch:** **`55.2%` (`149/270`)** P1 and **`33.6%` (`131/408`)** P2 have `hrs_active_first_pass >` proxy SLA (`4.0 h` / `12.0 h`), and `36` P1 / `132` P2 breached tickets already sit below the proxy cutoff.

### Exact Ticket-Level Replay: Base vs. Lever 0 (Strict VA Active Floor)
*(Lever 0 adds automated P1/P2 paging/swarming to cut **`hrs_new` by `85%`** and **`hrs_misrouting_wait` by `80%`**, strictly floored at observed `hrs_active_first_pass`.)*

| Priority (Proxy SLA) | Valid `n` | Breached (`made_sla=False`) | `hrs_new` Mean (% Cycle) | Prio Changed | Base Flips (Levers 1–4) | **Lever 0 Only Flips** | **Lever 0 + Base Flips** | Lever 0 Hours Saved (VA-Floored) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **1 - Critical (`4.0 h`)** | `270` | `265` (`98.15%`) | `24.02 h` (`9.0%`) | `143` (`53.0%`) | `2` | **`19`** | **`21`** | **`6,919.3 h`** (`25.63 h/tkt`) |
| **2 - High (`12.0 h`)** | `408` | `406` (`99.51%`) | `53.82 h` (`35.3%`) | `128` (`31.4%`) | `2` | **`82`** | **`83`** | **`21,307.6 h`** (`52.22 h/tkt`) |
| **3 - Moderate (`77.15 h`)** | `22,010` | `8,136` (`36.97%`) | `47.32 h` (`27.1%`) | `53` (`0.2%`) | `286` | `1,565` *(if expanded)* | `1,952` | *(Base: 66.3% of network savings)* |
| **4 - Low (`235.78 h`)** | `674` | `123` (`18.25%`) | `23.82 h` (`8.4%`) | `44` (`6.5%`) | `18` | `13` *(if expanded)* | `25` | — |
| **Total P1 + P2 Focus** | **`678`** | **`671`** | — | **`271` (`40.0%`)** | **`4`** | **`101` (25×)** | **`104` (26×)** | **`28,226.9 h`** *(P1+P2)* |

> **Recommendation:** Deploy **Lever 0 (Major Incident Swarming + Auto-Dispatch within `<15 min`)** *before* general P3 user-nudge emails. Track `initial_priority` SLA timers separately so escalated tickets do not retroactively mask slow intake queues. Note also that Base saves **`760,736` annualized ticket-wait hrs** = **`86.84` ticket wait-years** (not FTE headcount).

### As-Is vs. To-Be Workflow Swimlane

```mermaid
flowchart LR
    subgraph ASIS["As-Is (FIFO Intake + Ping-Pong — 178.2h Mean, 38.2% Breach)"]
        A1["Ticket Opened\n(Unclassified)"] --> A2["New Queue\n(46.5h mean)"]
        A2 --> A3["L1 Triage Hub\n(Group 20: 217% pass-thru)"]
        A3 --> A4["Multi-Hop Reassign\n(48.6% >=1 hop)"]
        A4 --> A5["User / Vendor Stalls\n(63.5h combined)"]
        A5 --> A6["Manual Resolve\n(Rework 2.4%)"]
    end

    subgraph TOBE["To-Be (Lever 0 Fast-Track + Levers 1–4 — 146.7h Base / 25× Urgent Rescues)"]
        B1["Auto-Classified\nIntake Form"] --> B2{"P1 / P2?"}
        B2 -- "Yes" --> B3["Lever 0: Swarm\n(<15m Dispatch, -85% New)"]
        B2 -- "No" --> B4["Auto-Route L2/L3\n(Cap <=1 Hop)"]
        B3 --> B5["QA Checklist Gate\n(First-Time Fix)"]
        B4 --> B6["48h Auto-Nudge +\nVendor SLA Timer"]
        B6 --> B5
    end
```

---

## 6. DMAIC Control Phase — SPC Limits & Control Plan

### A. Active-Window SPC Limits (`16` Full Weeks, `tickets_resolved ≥ 100`: `2016-03-01` → `2016-06-14`)
- **Weekly Median Cycle Time (`XmR` Chart):**
  - `CL = 104.69 h` · `MR-bar = 63.72 h` · `LCL = 0.00 h` · `UCL = 274.18 h`
  - **Out-of-Control Signals (`2` weeks):** **`2016-06-07` (`495.75 h`)** and **`2016-06-14` (`817.69 h`)** — classic cohort-tail drain where aging unresolved tickets close last.
- **Weekly SLA Breach Rate (Variable-`n` `p-chart`, `22,540` resolved, `8,309` breached):**
  - `p-bar = 36.86%` · **Out-of-Control Signals (`15 / 16` weeks outside `±3σ`):** Process is **unstable**, oscillating between **`20.3%`** (`2016-05-03`) and **`94.7%–100.0%`** (`2016-03-08`, `2016-06-07`, `2016-06-14`). Because the process is out of statistical control, stabilizing **intake triage (Lever 0)** and **auto-routing** is required *before* tightening SLA targets.

### B. Operational Control Plan & RACI

| KPI / Guardrail | Target | Green | Yellow Trigger | Red Trigger | SPC Rule | Owner (R) / Accountable (A) | Cadence & Escalation Playbook |
| :--- | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| **P1/P2 Time in `New` (`hrs_new`)** | `≤ 0.25 h` P1 / `≤ 1.0 h` P2 | `≤ Target` | `1–2× Target` | `> 2× Target` | Real-time timer + XmR | Incident Cmdr (R) / ITSM Dir (A) | Live page -> Auto-escalate to Swarm bridge + Manager. |
| **P1/P2 SLA Breach Rate** | `≤ 5.0%` | `≤ 5%` | `5.1–10%` | `> 10%` | Variable-`n` `p-chart` | Service Desk Lead (R) / VP IT (A) | Daily standup -> Post-incident 5-Whys on every breach. |
| **Overall Median Cycle Time** | `≤ 19.0 h` | `≤ 19 h` | `19.1–24 h` | `> 24 h` | Weekly `XmR` (`UCL=274h` BL) | Ops Analyst (R) / ITSM Lead (A) | Weekly WBR -> Audit aging backlog `>72h`. |
| **First-Group Resolution (FGR)** | `≥ 65.0%` | `≥ 65%` | `55–64.9%` | `< 55%` | Weekly `p-chart` | Routing Owner (R) / Desk Mgr (A) | Weekly WBR -> Retrain top 3 misrouting pairs (`20↔70`). |
| **Pass-Through Ratio (`Group 20/28`)** | `≤ 110%` | `≤ 110%` | `111–140%` | `> 140%` | Weekly Ratio Trend | L1 Lead (R) / Ops Mgr (A) | Biweekly -> Update Jira/SNOW auto-assignment rules. |
| **Reopen Rate** | `≤ 1.0%` | `≤ 1.0%` | `1.01–1.5%` | `> 1.5%` | Weekly `p-chart` | QA Lead (R) / Support Mgr (A) | Monthly -> Audit `hrs_rework` & enforce Resolution QA gate. |

---

*Note: All metrics above come directly from the real UCI #498 / Kaggle ServiceNow event log (`executive_summary.json`, `ticket_summary.csv`, `weekly_kpis.csv`, `group_kpis.csv`). The interactive single-file dashboard lives at [`../dashboard/index.html`](../dashboard/index.html).*
