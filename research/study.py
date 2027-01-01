"""Replay communication prompts on observed public posts, never on ticket durations."""
from .source import instant

INTERVALS = (30, 45, 60)
BUDGET = 20  # Suggested prompts per 100 observed incident-hours, for sensitivity only.


def gaps(row, clock="display"):
    times = sorted(instant(u["at"] if clock == "display" else u.get("created", u["at"]))
                   for u in row["updates"])
    return [round((b - a).total_seconds() * 1000) for a, b in zip(times, times[1:])]


def count_prompts(gap_ms, minutes):
    """A real post at t = k * interval suppresses that prompt."""
    if gap_ms < 0 or minutes <= 0:
        raise ValueError("Use a nonnegative elapsed time and a positive interval")
    return max(0, (gap_ms - 1) // (minutes * 60_000))


def replay(series, minutes):
    cut = minutes * 60_000
    elapsed = sum(map(sum, series))
    prompts = sum(count_prompts(g, minutes) for incident in series for g in incident)
    return {
        "minutes": minutes, "incidents": len(series),
        "hours": elapsed / 3_600_000,
        "exposed": sum(sum(t) > cut for t in series),
        "flagged": sum(any(g > cut for g in t) for t in series),
        "gaps_over": sum(g > cut for t in series for g in t),
        "minutes_over": sum(max(g - cut, 0) for t in series for g in t) / 60_000,
        "prompts": prompts,
        "rate": prompts * 360_000_000 / elapsed if elapsed else None,
    }


def choose(windows, cap):
    """Require the aggregate and both chronological halves to fit the same budget."""
    for j, cut in enumerate(INTERVALS):
        rates = [windows[part][j]["rate"] for part in ("all", "earlier", "later")]
        if all(rate is not None and rate <= cap for rate in rates):
            return cut
    return None


def split_replay(sequences, middle):
    groups = {"all": sequences, "earlier": sequences[:middle], "later": sequences[middle:]}
    return {name: [replay(s, m) for m in INTERVALS] for name, s in groups.items()}


def influence(sequences, middle, cap=BUDGET):
    """Leave out one incident at a time, preserving each survivor's time group."""
    baseline = choose(split_replay(sequences, middle), cap)
    choices, later_rates = [], []
    for j in range(len(sequences)):
        kept = sequences[:j] + sequences[j + 1:]
        split = split_replay(kept, middle - int(j < middle))
        if any(part[0]["rate"] is None for part in split.values()):
            continue
        choices.append(choose(split, cap))
        later_rates.append(split["later"][INTERVALS.index(45)]["rate"])
    return {
        "trials": len(choices), "same_choice": choices.count(baseline),
        "omissions_without_exposure": len(sequences) - len(choices),
        "later_45_min": min(later_rates, default=None),
        "later_45_max": max(later_rates, default=None),
    }


def analyze(rows):
    resolved = [r for r in rows if r["state"] == "resolved"]
    completed = sorted((r for r in resolved if len(r["updates"]) > 1),
                       key=lambda r: (r["updates"][-1]["at"], r["key"]))
    if len(completed) < 2:
        raise ValueError("Too few resolved incidents to compare time periods")
    middle = len(completed) // 2
    by_clock, robustness = {}, {}
    for clock in ("display", "created"):
        sequences = [gaps(r, clock) for r in completed]
        by_clock[clock] = split_replay(sequences, middle)
        if any(s[0]["rate"] is None for s in by_clock[clock].values()):
            raise ValueError("Need positive observed exposure in both halves")
        robustness[clock] = {str(b): influence(sequences, middle, b) for b in (10, 20, 25, 50, 100)}
    options = by_clock["display"]
    selected = choose(options, BUDGET)
    first, mid, last = options["all"]
    label = f"Log {selected}-minute reminders without sending them." if selected else "Hold the prompt trial."
    return {
        "from": min(r["created"] for r in rows)[:10],
        "through": max(r["updates"][-1]["at"] for r in completed)[:10],
        "boundary_utc": completed[middle]["updates"][-1]["at"],
        "sample": len(rows), "analyzed": len(completed), "open": len(rows) - len(resolved),
        "single": len(resolved) - len(completed),
        "gaps": sum(len(r["updates"]) - 1 for r in completed),
        "max_minutes": max(max(gaps(r)) for r in completed) / 60_000,
        "clock_changes": sum("created" in u for r in completed for u in r["updates"]),
        "influence": robustness,
        "windows": by_clock, "budget": BUDGET, "choice": selected,
        "sensitivity": [{"cap": b, "minutes": choose(options, b)} for b in (10, 20, 25, 50, 100)],
        "decision": label,
        "headline": (f"{first['flagged']} of {len(completed)} resolved incidents with multiple posts had a public "
                     f"update gap over 30 minutes. A 45-minute timer would have logged "
                     f"{mid['prompts']} prompts, versus {last['prompts']} at 60 minutes."),
    }


def change(before, after):
    """Count incident IDs that newly enter the analysis, including resolved carryovers."""
    previous = analyze(before)
    latest = analyze(after)
    eligible = {r["key"] for r in before if r["state"] == "resolved" and len(r["updates"]) > 1}
    additions = [r for r in after if r["key"] not in eligible and r["state"] == "resolved"
                 and len(r["updates"]) > 1]
    check = replay([gaps(r) for r in additions], 45)
    diff = latest["windows"]["display"]["all"][1]["rate"] - previous["windows"]["display"]["all"][1]["rate"]
    overlap = len({r["key"] for r in before} & {r["key"] for r in after})
    coverage = ("The windows overlap. The comparison is descriptive." if overlap else
                "No shared IDs. The rolling API may have skipped incidents between captures.")
    return (f"{len(additions)} newly eligible IDs, {check['flagged']} with a gap over 45 minutes. "
            f"The full-window 45-minute rate changed by {diff:+.1f} prompts per 100 hours. "
            f"Prior recommendation — {previous['decision']} {coverage}")
