# Which ServiceNow incidents need faster triage?

<!-- results:start -->
I reconstructed **23,362 resolved incidents** from 141,712 audit events. Waiting for users accounted for **29.18%** of resolution hours across 5,417 incidents with positive user wait. Of 678 incidents ultimately marked urgent, **250 began at a lower priority**. I recommend testing reminders and urgent paging separately.
<!-- results:end -->

[Explore the dashboard](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/) · [Read the decision report](reports/itsm_executive_report.md) · [See the pilot plan](reports/pilot_plan.md)

<!-- research:start -->
## Which public update interval is worth testing?

22 of 47 resolved incidents with multiple posts had a public update gap over 30 minutes. A 45-minute timer would have logged 10 prompts, versus 2 at 60 minutes. **Log 60-minute reminders without sending them.**

[Explore the evidence](https://zd74-dotcom.github.io/servicenow-itsm-process-mining/dashboard/research.html) · [Read the research note](research/brief.md) · [Reproduce the analysis](research/README.md) · Retrieved 2027-01-01
<!-- research:end -->

![Pilot proposals, an incident timeline, and urgent deadline sensitivity](reports/figures/dashboard.png)

## The workflow I would test

![Before and after the proposed reminder and urgent paging changes](reports/figures/workflow_changes.svg)

**Routine tickets.** Wait until a ticket has continuously needed user information for 24 hours. Compare one reminder with usual care and measure remaining time to reply. Preserve the normal closure policy.

**Urgent tickets.** Page when a P1 or P2 priority first appears. Measure time from that event to an acknowledged owner. Separate incidents that were urgent at intake from later escalations.

[![Current incident process with support, intake, user and vendor lanes](reports/figures/01_swimlane_process_map.png)](reports/figures/01_swimlane_process_map.png)

## How I checked the analysis

- I reconstructed [event intervals](src/data_loader.py) between opening and resolution. An explicit `Active` event is required for first-pass time. Rework, closed or resolved states, and unknown time stay separate. These are recorded states. The log cannot measure analyst effort.
- I [replayed the urgent scenario](src/triage.py) four ways to show how overlapping intervals, late escalation and missing group identifiers change the result. The 4-hour and 12-hour deadlines are assumptions. The [replay output](reports/triage_replay.json) includes both priority cohorts.
- I kept the [full-cohort simulator](src/redesign_model.py) separate from those pilots. Its four changes use disjoint time intervals. Browser controls reproduce the incident-level mean using totals grouped by the exact reassignment count. The [executed notebook](notebooks/itsm_process_mining_redesign.ipynb) checks the source against the [release summary](reports/executive_summary.json).

## Run locally

[Download the project](https://github.com/zd74-dotcom/servicenow-itsm-process-mining/archive/refs/heads/main.zip) and open `dashboard/index.html` to use the self-contained dashboard offline. For a fresh analysis, use Python 3.12 in the project root.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/download_data.py
python run_pipeline.py
python scripts/build_notebook.py
python -m pytest -q
```

The pipeline regenerates a local incident table, aggregate CSVs, figures, the dashboard, the decision report and this page’s results. The notebook executes in a fresh Python kernel. If the UCI download is unavailable, place the original `incident_event_log.csv` in `data/raw/` before running the pipeline.

[Browser tests](tests/browser.cjs) exercise all tabs, keyboard navigation, filters, presets and a custom slider at four widths. With Node and Chrome installed, run `npm install --no-save --no-package-lock playwright-core@1.52.0` and then `CHROME_PATH="/path/to/chrome" CAPTURE=1 node tests/browser.cjs` to refresh the screenshot.

## Source and limitations

C. Amaral, M. Fantinato and S. Peres (2018), [Incident Management Process Enriched Event Log](https://doi.org/10.24432/C57S4H), UCI Machine Learning Repository, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). I transformed the log into elapsed intervals, aggregate tables and figures. The raw log and the generated incident table stay local. The code is [MIT licensed](LICENSE).

This is an independent historical analysis. No reminder or paging trial has been run. Contract terms, staffing hours and causal effects are unobserved.
