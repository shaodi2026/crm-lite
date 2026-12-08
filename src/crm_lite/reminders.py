"""Follow-up reminders: due today, overdue, upcoming, and stale customers."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import Customer, FollowUp, Stage


@dataclass
class Reminder:
    kind: str  # "overdue" | "due" | "upcoming" | "stale"
    customer_id: str
    customer_name: str
    due_date: date
    days_delta: int  # negative = overdue by that many days; 0 = due today
    detail: str


def generate_reminders(
    customers: list[Customer],
    followups: list[FollowUp],
    today: date,
    upcoming_days: int = 7,
    stale_days: int = 30,
) -> list[Reminder]:
    by_id = {c.id: c for c in customers}
    reminders: list[Reminder] = []

    for f in followups:
        if f.done or f.next_date is None:
            continue
        cust = by_id.get(f.customer_id)
        if cust is None:
            continue
        delta = (f.next_date - today).days
        if delta < 0:
            kind = "overdue"
        elif delta == 0:
            kind = "due"
        elif delta <= upcoming_days:
            kind = "upcoming"
        else:
            continue
        reminders.append(Reminder(
            kind=kind,
            customer_id=cust.id,
            customer_name=cust.name,
            due_date=f.next_date,
            days_delta=delta,
            detail=f.content,
        ))

    # Stale: no follow-up (any) within stale_days, based on last follow date or created_at.
    last_follow: dict[str, date] = {}
    for f in followups:
        prev = last_follow.get(f.customer_id)
        if prev is None or f.follow_date > prev:
            last_follow[f.customer_id] = f.follow_date
    threshold = today - timedelta(days=stale_days)
    reminded_ids = {r.customer_id for r in reminders}
    for cust in customers:
        if cust.id in reminded_ids:
            continue
        if cust.stage == Stage.LOST:
            continue  # lost customers are not chased for stale follow-up
        ref = last_follow.get(cust.id, cust.created_at)
        if ref < threshold:
            reminders.append(Reminder(
                kind="stale",
                customer_id=cust.id,
                customer_name=cust.name,
                due_date=ref + timedelta(days=stale_days),
                days_delta=(ref + timedelta(days=stale_days) - today).days,
                detail=f"no follow-up since {ref.isoformat()}",
            ))

    order = {"overdue": 0, "due": 1, "upcoming": 2, "stale": 3}
    reminders.sort(key=lambda r: (order[r.kind], r.due_date, r.customer_id))
    return reminders


def format_reminders(reminders: list[Reminder]) -> str:
    if not reminders:
        return "no reminders"
    lines = []
    for r in reminders:
        if r.kind == "overdue":
            when = f"overdue {-r.days_delta}d"
        elif r.kind == "due":
            when = "due today"
        elif r.kind == "upcoming":
            when = f"in {r.days_delta}d"
        else:
            when = f"stale {-r.days_delta}d"
        lines.append(f"[{r.kind}] {r.customer_id} {r.customer_name} {r.due_date.isoformat()} ({when}): {r.detail}")
    return "\n".join(lines)
