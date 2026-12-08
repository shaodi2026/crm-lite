"""Command line interface. Data lives in a JSON file (default crm.json)."""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from .funnel import funnel_stats
from .io_csv import export_csv_file, import_csv_file
from .models import Customer, FollowUp, Stage
from .reminders import format_reminders, generate_reminders
from .store import CRMStore
from .tiers import tier_stats


def _load(db: str) -> CRMStore:
    p = Path(db)
    if p.exists():
        return CRMStore.load_json(p)
    return CRMStore()


def _save(store: CRMStore, db: str) -> None:
    store.save_json(db)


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

    p = sub.add_parser("list", help="list customers")
    p.add_argument("--tag", default=None)
    p.add_argument("--stage", default=None)

    p = sub.add_parser("add-followup", help="add a follow-up record")
    p.add_argument("id")
    p.add_argument("customer_id")
    p.add_argument("content")
    p.add_argument("--date", default=None, help="follow date YYYY-MM-DD (default today)")
    p.add_argument("--next", dest="next_date", default=None, help="next follow date YYYY-MM-DD")

    sub.add_parser("funnel", help="show funnel statistics")
    sub.add_parser("tiers", help="show value tiers")

    p = sub.add_parser("reminders", help="show reminders")
    p.add_argument("--today", default=None, help="reference date YYYY-MM-DD (default today)")
    p.add_argument("--upcoming", type=int, default=7)
    p.add_argument("--stale", type=int, default=30)

    p = sub.add_parser("import", help="import customers from CSV")
    p.add_argument("path")

    p = sub.add_parser("export", help="export customers to CSV")
    p.add_argument("path")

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
        )
        store.add_customer(cust)
        _save(store, args.db)
        print(f"added {cust.id} {cust.name}")
    elif args.command == "list":
        stage = Stage.from_value(args.stage) if args.stage else None
        for c in store.list_customers(stage=stage, tag=args.tag):
            print(f"{c.id} {c.name} [{c.stage.value}] tags={';'.join(sorted(c.tags))} amount={c.total_amount:.2f} deals={c.deal_count}")
    elif args.command == "add-followup":
        f = FollowUp(
            id=args.id,
            customer_id=args.customer_id,
            follow_date=date.fromisoformat(args.date) if args.date else date.today(),
            content=args.content,
            next_date=date.fromisoformat(args.next_date) if args.next_date else None,
        )
        store.add_followup(f)
        _save(store, args.db)
        print(f"added followup {f.id} for {f.customer_id}")
    elif args.command == "funnel":
        print(funnel_stats(store.list_customers()).format_table())
    elif args.command == "tiers":
        print(tier_stats(store.list_customers()).format_table())
    elif args.command == "reminders":
        today = date.fromisoformat(args.today) if args.today else date.today()
        rems = generate_reminders(store.list_customers(), store.list_followups(), today, upcoming_days=args.upcoming, stale_days=args.stale)
        print(format_reminders(rems))
    elif args.command == "import":
        customers, errors = import_csv_file(args.path)
        for err in errors:
            print(f"ERROR {err}", file=sys.stderr)
        added = 0
        for c in customers:
            try:
                store.add_customer(c)
                added += 1
            except ValueError as exc:
                print(f"ERROR {exc}", file=sys.stderr)
        _save(store, args.db)
        print(f"imported {added} customers, {len(errors)} bad rows")
        return 1 if errors else 0
    elif args.command == "export":
        export_csv_file(store.list_customers(), args.path)
        print(f"exported {len(store)} customers to {args.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
