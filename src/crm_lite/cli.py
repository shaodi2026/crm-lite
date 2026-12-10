"""Command line interface. Data lives in a JSON file (default crm.json)."""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .dedupe import find_duplicates
from .funnel import funnel_stats
from .health import health_report
from .io_csv import export_csv_file, export_segment, import_csv_report
from .models import Customer, FollowUp, Stage
from .pipeline import pipeline_report, revenue_forecast
from .reminders import (
    format_reminders,
    format_reminders_by_owner,
    generate_reminders,
    reminders_to_ics,
)
from .sequences import SequencePlan, SequenceStep, format_due_steps
from .store import CRMStore
from .tiers import tier_stats


def _load(db: str) -> CRMStore:
    p = Path(db)
    if p.exists():
        return CRMStore.load_json(p)
    return CRMStore()


def _save(store: CRMStore, db: str) -> None:
    store.save_json(db)


def _parse_date(raw: str | None, default: date | None = None) -> date | None:
    return date.fromisoformat(raw) if raw else default


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="crm-lite", description="Lightweight CRM for small sales teams")
    parser.add_argument("--db", default="crm.json", help="JSON data file (default: crm.json)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("add-customer", help="add a customer")
    p.add_argument("id")
    p.add_argument("name")
    p.add_argument("--company", default="")
    p.add_argument("--email", default="")
    p.add_argument("--phone", default="")
    p.add_argument("--tags", default="", help="semicolon-separated tags")
    p.add_argument("--stage", default="lead")
    p.add_argument("--amount", type=float, default=0.0)
    p.add_argument("--deals", type=int, default=0)
    p.add_argument("--owner", default="")
    p.add_argument("--expected", type=float, default=0.0, help="expected deal value for forecasting")
    p.add_argument("--created", default=None, help="creation date YYYY-MM-DD (default today)")

    p = sub.add_parser("list", help="list customers")
    p.add_argument("--tag", default=None)
    p.add_argument("--stage", default=None)
    p.add_argument("--owner", default=None)

    p = sub.add_parser("add-followup", help="add a follow-up record")
    p.add_argument("id")
    p.add_argument("customer_id")
    p.add_argument("content")
    p.add_argument("--date", default=None, help="follow date YYYY-MM-DD (default today)")
    p.add_argument("--next", dest="next_date", default=None, help="next follow date YYYY-MM-DD")
    p.add_argument("--channel", default="")
    p.add_argument("--outcome", default="")

    p = sub.add_parser("stage", help="change a customer's stage (validated, recorded)")
    p.add_argument("customer_id")
    p.add_argument("stage")
    p.add_argument("--date", default=None)
    p.add_argument("--note", default="")

    p = sub.add_parser("timeline", help="show a customer's interaction timeline")
    p.add_argument("customer_id")

    sub.add_parser("funnel", help="show funnel statistics")
    sub.add_parser("tiers", help="show value tiers")

    p = sub.add_parser("pipeline", help="show stage-flow analytics (dwell, conversion, loss points)")
    p.add_argument("--today", default=None)

    sub.add_parser("forecast", help="show probability-weighted revenue forecast (estimate)")

    p = sub.add_parser("health", help="show customer health scores, most at-risk first")
    p.add_argument("--today", default=None)

    p = sub.add_parser("reminders", help="show reminders")
    p.add_argument("--today", default=None, help="reference date YYYY-MM-DD (default today)")
    p.add_argument("--upcoming", type=int, default=7)
    p.add_argument("--stale", type=int, default=30)
    p.add_argument("--by-owner", action="store_true", help="group reminders by owner")
    p.add_argument("--ics", default=None, help="also write reminders as an .ics calendar file")

    p = sub.add_parser("dedupe", help="list likely duplicate customers")
    p.add_argument("--threshold", type=float, default=0.80)

    p = sub.add_parser("merge", help="merge DROP customer into KEEP customer (audited)")
    p.add_argument("keep_id")
    p.add_argument("drop_id")
    p.add_argument("--policy", choices=["max", "sum"], default="max")

    p = sub.add_parser("plan-add", help="add a follow-up sequence plan")
    p.add_argument("id")
    p.add_argument("name")
    p.add_argument("--step", action="append", required=True,
                   help="step as DAY_OFFSET:CHANNEL:TEMPLATE (repeatable)")

    p = sub.add_parser("enroll", help="enroll a customer in a sequence plan")
    p.add_argument("customer_id")
    p.add_argument("plan_id")
    p.add_argument("--date", default=None, help="start date YYYY-MM-DD (default today)")

    p = sub.add_parser("sequence-due", help="show due sequence steps")
    p.add_argument("--today", default=None)
    p.add_argument("--horizon", type=int, default=0)

    p = sub.add_parser("sequence-done", help="complete the next step of an enrollment")
    p.add_argument("enrollment_id")
    p.add_argument("--date", default=None)

    p = sub.add_parser("import", help="import customers from CSV")
    p.add_argument("path")
    p.add_argument("--policy", choices=["error", "skip", "merge"], default="error",
                   help="duplicate-id policy")

    p = sub.add_parser("export", help="export customers to CSV")
    p.add_argument("path")

    p = sub.add_parser("export-segment", help="export a filtered segment to CSV")
    p.add_argument("path")
    p.add_argument("--tag", action="append", default=None)
    p.add_argument("--tag-mode", choices=["any", "all"], default="any")
    p.add_argument("--stage", action="append", default=None)
    p.add_argument("--tier", action="append", default=None)
    p.add_argument("--owner", default=None)
    p.add_argument("--min-amount", type=float, default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    store = _load(args.db)

    if args.command == "add-customer":
        cust = Customer(
            id=args.id,
            name=args.name,
            company=args.company,
            email=args.email,
            phone=args.phone,
            tags={t.strip() for t in args.tags.split(";") if t.strip()},
            stage=Stage.from_value(args.stage),
            total_amount=args.amount,
            deal_count=args.deals,
            owner=args.owner,
            expected_amount=args.expected,
            created_at=_parse_date(args.created, date.today()),
        )
        store.add_customer(cust)
        _save(store, args.db)
        print(f"added {cust.id} {cust.name}")
    elif args.command == "list":
        stage = Stage.from_value(args.stage) if args.stage else None
        for c in store.list_customers(stage=stage, tag=args.tag, owner=args.owner):
            print(f"{c.id} {c.name} [{c.stage.value}] tags={';'.join(sorted(c.tags))} amount={c.total_amount:.2f} deals={c.deal_count}")
    elif args.command == "add-followup":
        f = FollowUp(
            id=args.id,
            customer_id=args.customer_id,
            follow_date=_parse_date(args.date, date.today()),
            content=args.content,
            next_date=_parse_date(args.next_date),
            channel=args.channel,
            outcome=args.outcome,
        )
        store.add_followup(f)
        _save(store, args.db)
        print(f"added followup {f.id} for {f.customer_id}")
    elif args.command == "stage":
        transition = store.change_stage(args.customer_id, args.stage,
                                        at=_parse_date(args.date), note=args.note)
        _save(store, args.db)
        print(f"{transition.customer_id}: {transition.from_stage.value} -> {transition.to_stage.value} on {transition.changed_at.isoformat()}")
    elif args.command == "timeline":
        print(store.format_timeline(args.customer_id))
    elif args.command == "funnel":
        print(funnel_stats(store.list_customers()).format_table())
    elif args.command == "tiers":
        print(tier_stats(store.list_customers()).format_table())
    elif args.command == "pipeline":
        today = _parse_date(args.today, date.today())
        print(pipeline_report(store.list_customers(), store.list_transitions(), today).format_table())
    elif args.command == "forecast":
        print(revenue_forecast(store.list_customers()).format_table())
    elif args.command == "health":
        today = _parse_date(args.today, date.today())
        print(health_report(store.list_customers(), store.list_followups(), today).format_table())
    elif args.command == "reminders":
        today = _parse_date(args.today, date.today())
        rems = generate_reminders(store.list_customers(), store.list_followups(), today, upcoming_days=args.upcoming, stale_days=args.stale)
        print(format_reminders_by_owner(rems) if args.by_owner else format_reminders(rems))
        if args.ics:
            Path(args.ics).write_text(reminders_to_ics(rems), encoding="utf-8")
            print(f"wrote {len(rems)} reminders to {args.ics}")
    elif args.command == "dedupe":
        groups = find_duplicates(store.list_customers(), threshold=args.threshold)
        if not groups:
            print("no duplicates found")
        for group in groups:
            print(f"group: {', '.join(group.customer_ids)} (max score {group.max_score:.2f})")
            for pair in group.pairs:
                print(f"  {pair.left_id} ~ {pair.right_id}: {pair.score:.2f} ({', '.join(pair.reasons)})")
    elif args.command == "merge":
        audit = store.merge_customers(args.keep_id, args.drop_id, amount_policy=args.policy)
        _save(store, args.db)
        print(f"merged {audit.drop_id} into {audit.keep_id}: "
              f"followups_moved={audit.followups_moved} conflicts={len(audit.conflicts)}")
        for conflict in audit.conflicts:
            print(f"  conflict: {conflict}")
    elif args.command == "plan-add":
        steps = []
        for raw in args.step:
            parts = raw.split(":", 2)
            if len(parts) != 3:
                print(f"ERROR step must be DAY_OFFSET:CHANNEL:TEMPLATE, got {raw!r}", file=sys.stderr)
                return 1
            steps.append(SequenceStep(day_offset=int(parts[0]), channel=parts[1], template=parts[2]))
        plan = store.add_plan(SequencePlan(id=args.id, name=args.name, steps=steps))
        _save(store, args.db)
        print(f"added plan {plan.id} with {len(plan.steps)} steps")
    elif args.command == "enroll":
        enrollment = store.enroll(args.customer_id, args.plan_id, started_at=_parse_date(args.date))
        _save(store, args.db)
        print(f"enrolled {enrollment.customer_id} in {enrollment.plan_id} as {enrollment.id}")
    elif args.command == "sequence-due":
        today = _parse_date(args.today, date.today())
        print(format_due_steps(store.due_sequence_steps(today, horizon_days=args.horizon)))
    elif args.command == "sequence-done":
        followup = store.complete_step(args.enrollment_id, at=_parse_date(args.date))
        _save(store, args.db)
        print(f"completed step, recorded followup {followup.id}: {followup.content}")
    elif args.command == "import":
        report = import_csv_report(Path(args.path).read_text(encoding="utf-8"),
                                   duplicate_policy=args.policy)
        for err in report.errors:
            print(f"ERROR {err}", file=sys.stderr)
        for skipped in report.skipped:
            print(f"SKIPPED {skipped}", file=sys.stderr)
        for merged in report.merged:
            print(f"MERGED {merged}", file=sys.stderr)
        for warning in report.warnings:
            print(f"WARNING {warning}", file=sys.stderr)
        added = 0
        store_errors = 0
        for c in report.customers:
            try:
                store.add_customer(c)
                added += 1
            except ValueError as exc:
                store_errors += 1
                print(f"ERROR {exc}", file=sys.stderr)
        _save(store, args.db)
        print(f"imported {added} customers, {len(report.errors)} bad rows")
        return 1 if (report.errors or store_errors) else 0
    elif args.command == "export":
        export_csv_file(store.list_customers(), args.path)
        print(f"exported {len(store)} customers to {args.path}")
    elif args.command == "export-segment":
        stages = [Stage.from_value(s) for s in args.stage] if args.stage else None
        text = export_segment(
            store.list_customers(),
            tags=args.tag,
            tag_mode=args.tag_mode,
            stages=stages,
            tiers=args.tier,
            owner=args.owner,
            min_amount=args.min_amount,
        )
        Path(args.path).write_text(text, encoding="utf-8")
        count = max(0, len(text.splitlines()) - 1)
        print(f"exported {count} customers to {args.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
