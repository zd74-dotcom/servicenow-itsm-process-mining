"""Build, execute and validate the walkthrough against the local release."""
from pathlib import Path

import nbformat as nb
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "notebooks" / "itsm_process_mining_redesign.ipynb"


def build() -> None:
    doc = nb.v4.new_notebook(metadata={
        "kernelspec": {"name": "python3", "language": "python", "display_name": "Python 3"}
    })

    def add(kind: str, identifier: str, body: str) -> None:
        factory = nb.v4.new_markdown_cell if kind == "md" else nb.v4.new_code_cell
        doc.cells.append(factory(source=body.strip(), id=identifier))

    add("md", "decision", """
# Which ServiceNow incidents need faster triage?

Test reminders for routine tickets and paging for urgent incidents separately. This notebook rebuilds the event intervals, checks them against the published summary, and replays both eligibility rules.

Run `python scripts/download_data.py` and `python run_pipeline.py` from the repository root before executing these cells. The [pilot protocol](../reports/pilot_plan.md) specifies owners, measures and pause rules.
""")
    add("code", "reconstruct", """
from pathlib import Path
import json
import sys
import numpy as np
import pandas as pd
from IPython.display import display, Image

root = next(p for p in [Path.cwd(), *Path.cwd().parents] if (p / "src" / "triage.py").is_file())
sys.path.insert(0, str(root))
from src.data_loader import run_data_prep
from src.triage import build_triage
from src.config import REDESIGN_SCENARIOS
from src.redesign_model import apply_redesign_to_tickets

release = json.loads((root / "reports" / "executive_summary.json").read_text(encoding="utf-8"))
events, tickets, quality = run_data_prep(save=False)
valid = tickets[tickets.is_valid_resolved].copy()
assert quality == release["data_quality"]
assert len(valid) == release["headline_kpis"]["valid_resolved_tickets"]
print(f"{len(events):,} events • {len(tickets):,} incidents • {len(valid):,} valid windows")
print(f"{quality['excluded_missing_resolved_at']:,} missing resolution times")
""")
    add("md", "process", """
## Reconcile recorded time before estimating the opportunity

First-pass time requires an Active event. Operational time after a first resolution is rework. Terminal and unclassified states have their own bucket. The diagram includes all lane visits. The table includes only positive time inside valid opening-to-resolution windows.
""")
    add("code", "interval-audit", """
display(Image(filename=str(root / release["figures"][0]), width=900))
rows = pd.DataFrame(release["nva_summary"]["decomposition"])
columns = rows.column.tolist()
np.testing.assert_allclose(valid[columns].sum(axis=1), valid.cycle_time_hrs, atol=1e-8, rtol=0)
np.testing.assert_allclose(valid[columns].sum(), rows.total_hours, atol=0.051, rtol=0)
assert events.loc[events.dwell_bucket.eq("active_first_pass"), "incident_state"].eq("Active").all()
assert not (valid.hrs_active_first_pass.gt(0) & ~valid.visited_active).any()
print(rows[["component","tickets_affected","share_of_cycle_time_pct"]].to_string(index=False))
print(f"Counter above zero: {valid.is_reassigned.sum():,}")
print(f"At least two known groups: {valid.has_group_transfer.sum():,}")
""")
    add("md", "routine", """
## Who could receive a reminder?

Retrospective sizing excludes tickets ever flagged P1/P2. Check whether each continuous user wait lasted beyond the first 24 hours. Count only time after that threshold. A future trial must decide using information available at enrollment.
""")
    add("code", "reminders", """
triage = build_triage(events, tickets)
assert triage == release["triage"]
r = triage["routine"]
print(f"{triage['user_wait_tickets']:,} incidents had positive user wait across all priorities.")
print(f"{r['eligible']:,} of {r['tickets']:,} routine tickets qualified across {r['eligible_episodes']:,} episodes.")
for fraction in [0.0, 0.25, 0.40, 0.55]:
    print(f"{fraction:>4.0%} assumed reduction → {fraction*r['eligible_hours']:>10,.1f} fewer cohort hours")
""")
    add("md", "urgent", """
## When could urgent paging start?

The first row below intentionally overlaps two time pools. Each later row adds a restriction. The last case protects all time before the first urgent signal and narrows routing to observed problem or evidence waits before a known transfer. The final priority and final group are available only in retrospect. Deadlines are illustrative. No live intervention was observed.
""")
    add("code", "urgent-replay", """
u = triage["urgent"]
assert u["at_intake"] + u["escalated"] == u["final"]
print(f"{u['escalated']:,} of {u['final']:,} ultimately urgent incidents started at lower priority.")
print("Assumed deadlines in hours", u["proxy_hours"])
print(pd.DataFrame(u["cases"]).to_string(index=False))
print("\\nMilestones for one later escalation, in hours from intake")
print(pd.DataFrame(triage["timeline"]).to_string(index=False))
""")
    add("md", "sensitivity", """
## How much does the assumed change affect a typical ticket?

The separate full-cohort model includes user, routing, vendor and rework intervals. The four pools cannot overlap. Recalculate every preset from the incident rows and compare means and medians with the published table. The 95% intervals use 1,000 paired resamples with assumptions held fixed.
""")
    add("code", "verify-scenarios", """
scenarios = pd.DataFrame(release["redesign_highlights"]["all_scenarios"]).set_index("key")
for params in REDESIGN_SCENARIOS:
    reductions = {key: val for key, val in params.items() if key not in ("name","key","description")}
    hours = apply_redesign_to_tickets(valid, **reductions)
    row = scenarios.loc[params["key"]]
    np.testing.assert_allclose([hours.mean(), np.median(hours)], [row.mean_cycle_hrs,row.median_cycle_hrs],
                               atol=0.0051, rtol=0)
print(scenarios[["scenario","mean_cycle_hrs","median_cycle_hrs","pct_mean_reduction"]].to_string(index=False))
base = scenarios.loc["combined_base"]
print(f"Modeled mean reduction {base.pct_mean_reduction:.2f}% and median reduction {base.pct_median_reduction:.2f}%.")
print(f"{triage['opened_before_june_pct']:.2f}% opened before June 2016. Avoid annual extrapolation.")
display(Image(filename=str(root / release["figures"][3]),width=900))
""")
    add("md", "limitations", """
## Next decision

Measure remaining time to reply and unwanted closures in the reminder trial. For paging, measure time from the first observable urgent event to acknowledged ownership and check ordinary queue delays. Compare the two pilots separately. Elapsed calendar time cannot be converted directly into labor hours.

Data from Amaral, Fantinato and Peres (2018), [UCI Incident Management Process Enriched Event Log](https://doi.org/10.24432/C57S4H), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Intervals, charts and scenario estimates are derived here.
""")
    client = NotebookClient(doc, kernel_name="python3", timeout=240,
                            record_timing=False, allow_errors=False,
                            resources={"metadata": {"path": str(ROOT)}})
    client.execute()
    nb.validate(doc)
    OUT.parent.mkdir(exist_ok=True)
    nb.write(doc, OUT)
    print(f"Verified {sum(c.cell_type == 'code' for c in doc.cells)} code cells in {OUT.name}")


if __name__ == "__main__":
    build()
