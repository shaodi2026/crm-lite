# Changelog

## 2.0.0 - 2026-12-11

- Stage history: every stage change is validated (won terminal, lost reopens only to lead, illegal moves raise and change nothing) and recorded as a transition with an activity-log entry.
- Pipeline flow analytics: entered counts, historical conversion, current/completed stage dwell, loss points, transition matrix, bottleneck stage.
- Weighted revenue forecast with Decimal arithmetic (per-stage probabilities, realized won revenue separate, missing expected amounts counted; labeled as an estimate).
- Customer health score 0-100 with a fully stated formula (recency 40 + frequency 30 + value 30) and healthy/watch/at_risk/critical grades.
- Duplicate detection (email/phone exact, name+company fuzzy scoring, union-find groups) and audited merging that migrates follow-ups, transitions, and activities.
- Follow-up sequences: multi-step plans with templates, enrollments, due-step queue, and step completion recorded as follow-ups.
- Interaction timeline and activity log per customer.
- Reminders: escalation levels L1-L3, per-owner summaries, iCalendar (.ics) export.
- CSV import deepening: Chinese/English header aliases, explicit field maps, Decimal money parsing, multiple date formats, duplicate-id error/skip/merge policies, full import report; segment export by tag/stage/tier/owner/amount. Export gains owner and expected_amount columns.
- Customer model: owner, expected_amount, stage_entered_at; stricter validation (finite money, email/phone shape); FollowUp gains channel/outcome.
- CLI: new subcommands stage, timeline, pipeline, forecast, health, dedupe, merge, plan-add, enroll, sequence-due, sequence-done, export-segment; reminders --by-owner/--ics; import --policy.
- Benchmarks in benchmarks/bench.py; CI workflow in ci/tests.yml (Python 3.11/3.12).
- Backward compatible: the 0.1 API and JSON files keep working (all 39 original tests pass unchanged).

## 0.1.0 - 2026-12-09

- Initial release.
- Customer records with CRUD, tags, tag filtering (any/all), keyword search, and tag rename/counts.
- Follow-up log with due-today, overdue, upcoming, and stale-customer reminders.
- Sales funnel statistics: per-stage counts, reached counts, step conversion rates, shares, won/lost rates.
- Customer value tiers A/B/C/D by total amount and deal count, with configurable rules.
- CSV import/export; bad rows are reported with 1-based line numbers.
- JSON persistence and a command line interface (`crm-lite`).
