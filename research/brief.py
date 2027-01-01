"""Decision note regenerated from the pinned incident window."""


def compose(r):
    display = r["windows"]["display"]
    created = r["windows"]["created"]
    half = [display["earlier"], display["later"]]
    table = "\n".join(
        f"| {s['minutes']} min | {s['flagged']} / {s['incidents']} | "
        f"{s['flagged']} / {s['exposed'] or '—'} | {s['gaps_over']} | {s['prompts']} | "
        f"{s['rate']:.1f} | {s['minutes_over']:.1f} |" for s in display["all"])
    split = "\n".join(
        f"| {a['minutes']} min | {a['rate']:.1f} | {b['rate']:.1f} | "
        f"{c['prompts']} | {d['prompts']} |"
        for a, b, c, d in zip(*half, display["all"], created["all"]))
    stress = r["influence"]["display"][str(r["budget"])]
    if stress["trials"]:
        stability = (f"I removed one incident at a time, holding the original split fixed. "
                     f"The interval stayed the same in **{stress['same_choice']} of {stress['trials']}** "
                     f"valid replays. The later 45-minute rate ranged from {stress['later_45_min']:.1f} "
                     f"to {stress['later_45_max']:.1f} per 100 hours. "
                     f"{stress['omissions_without_exposure']} omissions left a group with no exposure.")
    else:
        stability = "There is too little exposure to remove a case from either group."
    choice = r["choice"]
    alternative = next(x["minutes"] for x in r["sensitivity"] if x["cap"] == 25)
    trial = (f"Record when the {choice}-minute reminder would have fired without sending a page."
             if choice else "Revisit the alert budget before sending any reminders.")
    over = max(s[1]["rate"] for s in half)
    return f"""# When should an incident lead check in?

**{r['decision']}** {r['headline']} The question here is public communication cadence. The [internal triage study](../reports/itsm_executive_report.md) measures a different process.

## What a timer would have done

I replayed {r['gaps']} gaps across {display['all'][0]['hours']:.2f} incident-hours. A timer starts on each posted update, repeats until the next post and stops at the resolution message. A post exactly at the threshold wins the tie. The longest gap was {r['max_minutes']:.1f} minutes.

| Interval | Flagged / all | Flagged / exposed | Long gaps | Prompts | Per 100 hours | Minutes over |
|---|---:|---:|---:|---:|---:|---:|
{table}

**Exposure matters.** An incident is exposed only if its first-to-last reporting span exceeds the interval. Long incidents have more chances to trigger. “Minutes over” sums only the excess part of each gap. It measures observed silence and provides no estimate of minutes saved.

## Does the decision survive a time split?

I split incidents by resolution time at {r['boundary_utc']}. The earlier group contains {half[0][0]['incidents']} incidents, the later group {half[1][0]['incidents']}. Both rate columns count simulated prompts per 100 incident-hours. The last two columns compare the two timestamp fields over the full sample. {r['clock_changes']} eligible posts have different displayed and creation times.

| Interval | Earlier rate | Later rate | Display-time prompts | Creation-time prompts |
|---|---:|---:|---:|---:|
{split}

**Decision rule.** Pick the shortest interval with at most {r['budget']} prompts per 100 incident-hours overall and in both halves. This is a proposed workload budget. The higher half at 45 minutes reaches {over:.1f}. Raising the cap to 25 would select {str(alternative) + ' minutes' if alternative else 'no interval'}. The split is a sensitivity check within a small convenience sample.

## Could one case change the choice?

{stability}

These replays share most incidents. They measure sensitivity to individual observations and cannot estimate a success probability. Confirm the workload on newly resolved incidents before tightening the timer.

## Prospective test

1. **Incident communications lead.** {trial} Record timestamps and ownership only. Keep urgent escalation and customer commitments unchanged.
2. **Operations analyst.** Over the next 30 eligible incidents, compare prompts per 100 observed hours and the fraction judged useful by owners. Pause if the workload cap is exceeded. Require at least 10 reviewed prompts and a majority rated useful before considering a live test. If too few prompts occur, extend observation.
3. **Before rollout.** Randomize eligible incidents to usual communication or an advisory reminder. Compare minutes beyond the agreed cadence per incident-hour and time to resolution. Stop on any reminder-related missed escalation. An interval is useful only if silence falls without slowing resolution.

## Scope and limitations

The [GitHub Status API](https://www.githubstatus.com/api) supplies a rolling [incident feed](https://www.githubstatus.com/api/v2/incidents.json). The sample covers {r['from']} through {r['through']} UTC. Of {r['sample']} records, {r['open']} were unresolved and {r['single']} resolved with one post. I excluded both groups. Public post times omit detection, private work and later postmortems. Incident-hours can overlap in clock time. These data cannot measure internal user wait, set a ServiceNow priority or establish that a reminder would improve resolution."""
