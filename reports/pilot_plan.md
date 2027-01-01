# Pilot plan for the service desk

Keep current service commitments and escalation paths in force. The rates and review thresholds below are proposed decision rules for a future trial. Agree on acceptable harm and minimum useful effects with service owners before launch.

| Pilot and owner | Entry rule | Primary measure | Reviews | Pause rule |
|---|---|---|---|---|
| Routine reminders · Service desk manager | First uninterrupted 24-hour wait for user information, with no P1/P2 signal so far | Time from eligibility to first substantive user reply | Days 7 and 28 | Any confirmed unwanted closure linked to the reminder, or a rise in 7-day reopening of more than 2 percentage points versus control |
| Urgent paging · Incident commander | First visible P1 or P2 event on an unresolved ticket | Minutes to acknowledged ownership from the triggering update | Daily safety review, then days 7 and 28 | Any missed mandatory escalation, more than 10% unnecessary pages, or a rise of more than 10% in the routine queue’s P90 time to ownership versus matched weeks |

![Comparison of the logged and proposed workflows](figures/workflow_changes.svg)

## Routine reminders

1. At the first eligible wait, assign the ticket 1:1 to one reminder or usual care. Stratify by support group and shift. Store the arm against the ticket and retain it for subsequent episodes. Limit the treatment to one reminder per qualifying episode. Updates within the same state must never reset the clock.
2. Confirm that the request remains unanswered immediately before sending. Suppress reminders after a priority escalation, a reply, resolution, an opt-out or a state change. Never auto-close. Handle a later P1/P2 through the urgent protocol in either arm.
3. Keep escalations in their original assigned arm for analysis. The retrospective sizing excludes tickets ever urgent. Enrollment must use only information visible at the decision time.
4. Use each ticket’s first eligible wait for the primary comparison. Track the 72-hour reply share and restricted mean reply time over 72 hours. Treat no reply within 72 hours, including closure without reply, as 72 hours. Separately report total resolution time, closures without reply, complaints and 7-day reopens. Retain unfinished follow-up until the observation window matures.

## Urgent paging

1. Record the trigger even if the first urgent event occurs long after intake. Send one page and record acknowledgment time, named owner, priority at trigger and any fallback escalation. Preserve the existing mandatory response path. Record the reason for duplicate or unnecessary pages.
2. Match historical controls on priority at trigger, urgent at intake versus later escalation, group at trigger, category, shift and day of week. Use the first visible urgent event as time zero in both cohorts. Exclude future information such as final priority or the ultimate resolving group from matching. Document unmatchable cases and the match rate.
3. Compare median and P90 minutes to acknowledgment and the share without an owner after 30 minutes. Analyze intake and later escalation separately. Review missing acknowledgments, 7-day reopens, unnecessary pages and ordinary-queue delays. A simple assignment field cannot confirm acknowledgment. If historical acknowledgment events are absent, use a prospective, staggered comparison across similar groups.
4. Have a second incident lead adjudicate unnecessary pages without seeing resolution outcomes. Report unresolved tickets and missing timestamps explicitly. Matched comparisons can still reflect unobserved changes in workload and case mix.

## Before any rollout

Log a pseudonymous ticket key, eligibility and trigger clocks, stratum, assignment, intervention timestamps, acknowledgments, replies, resolution, closure, reopen and complaint flags. Use UTC for trial events. Deduplicate using the ticket and episode. Do not publish incident records or message contents.

Before enrolling, estimate sample size using the immediately preceding representative intake period, the proposed minimum effects, 80% power and a two-sided 5% significance level. Account for clustering by team for a staggered rollout. Use the day 7 check for data quality and harm. At day 28, extend observation if follow-up or enrollment is incomplete.

Proposed expansion criteria are at least a 10% reduction in restricted mean reply time for reminders and a 15% reduction in median acknowledgment time for urgent paging. Require the 95% interval for the improvement to exclude zero and all guardrails to pass. Resample independent tickets for the reminder trial and matched sets or rollout groups for urgent paging. Continue existing procedures when results are inconclusive. Evaluate each change separately.

[Decision report](itsm_executive_report.md) · [Replay assumptions](../src/triage.py)
