"""Follow-up reminders: due today, overdue, upcoming, and stale customers.

Escalation: overdue and stale reminders carry an escalation level so a
manager view can surface the worst first. Level 1 = overdue/stale at
all, level 2 = at least ``escalate_level2_days`` (default 4) days past
due, level 3 = at least ``escalate_level3_days`` (default 8) days
past due. Due-today and upcoming reminders have level 0.

``reminders_to_ics`` renders reminders as an iCalendar (RFC 5545)
feed that calendar apps can subscribe to or import: one all-day
VEVENT per reminder, CRLF line endings, text escaping, and 75-octet
line folding.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from .models import Customer, FollowUp, Stage


@dataclass
class Reminder:
    kind: str  # "overdue" | "due" | "upcoming" | "stale"
    customer_id: str
    customer_name: str
    due_date: date
    days_delta: int  # negative = overdue by that many days; 0 = due today
    detail: str
    owner: str = ""
    escalation: int = 0  # 0 none, 1 overdue, 2 escalated, 3 critical


def _escalation(days_past_due: int, level2_days: int, level3_days: int) -> int:
    if days_past_due >= level3_days:
        return 3
    if days_past_due >= level2_days:
        return 2
    if days_past_due >= 1:
        return 1
    return 0


def generate_reminders(
    customers: list[Customer],
    followups: list[FollowUp],
    today: date,
    upcoming_days: int = 7,
    stale_days: int = 30,
    escalate_level2_days: int = 4,
    escalate_level3_days: int = 8,
) -> list[Reminder]:
    if upcoming_days < 0:
        raise ValueError("upcoming_days must be >= 0")
    if stale_days < 0:
        raise ValueError("stale_days must be >= 0")
    if not 1 <= escalate_level2_days <= escalate_level3_days:
        raise ValueError("escalation thresholds must satisfy 1 <= level2 <= level3")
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
            owner=cust.owner,
            escalation=_escalation(-delta, escalate_level2_days, escalate_level3_days) if delta < 0 else 0,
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
            due = ref + timedelta(days=stale_days)
            reminders.append(Reminder(
                kind="stale",
                customer_id=cust.id,
                customer_name=cust.name,
                due_date=due,
                days_delta=(due - today).days,
                detail=f"no follow-up since {ref.isoformat()}",
                owner=cust.owner,
                escalation=_escalation((today - due).days, escalate_level2_days, escalate_level3_days),
            ))

    order = {"overdue": 0, "due": 1, "upcoming": 2, "stale": 3}
    reminders.sort(key=lambda r: (order[r.kind], r.due_date, r.customer_id))
    return reminders


def _when_text(r: Reminder) -> str:
    if r.kind == "overdue":
        return f"overdue {-r.days_delta}d"
    if r.kind == "due":
        return "due today"
    if r.kind == "upcoming":
        return f"in {r.days_delta}d"
    return f"stale {-r.days_delta}d"


def format_reminders(reminders: list[Reminder]) -> str:
    if not reminders:
        return "no reminders"
    lines = []
    for r in reminders:
        marker = f" [L{r.escalation}]" if r.escalation >= 2 else ""
        lines.append(f"[{r.kind}] {r.customer_id} {r.customer_name} {r.due_date.isoformat()} ({_when_text(r)}){marker}: {r.detail}")
    return "\n".join(lines)


@dataclass
class OwnerSummary:
    owner: str
    total: int
    overdue: int
    due: int
    upcoming: int
    stale: int
    escalated: int  # escalation >= 2


def reminders_by_owner(reminders: list[Reminder]) -> dict[str, list[Reminder]]:
    grouped: dict[str, list[Reminder]] = {}
    for r in reminders:
        grouped.setdefault(r.owner or "(unassigned)", []).append(r)
    return {owner: grouped[owner] for owner in sorted(grouped)}


def owner_summaries(reminders: list[Reminder]) -> list[OwnerSummary]:
    summaries = []
    for owner, items in reminders_by_owner(reminders).items():
        summaries.append(OwnerSummary(
            owner=owner,
            total=len(items),
            overdue=sum(1 for r in items if r.kind == "overdue"),
            due=sum(1 for r in items if r.kind == "due"),
            upcoming=sum(1 for r in items if r.kind == "upcoming"),
            stale=sum(1 for r in items if r.kind == "stale"),
            escalated=sum(1 for r in items if r.escalation >= 2),
        ))
    return summaries


def format_reminders_by_owner(reminders: list[Reminder]) -> str:
    if not reminders:
        return "no reminders"
    lines: list[str] = []
    for summary in owner_summaries(reminders):
        lines.append(
            f"== {summary.owner}: total={summary.total} overdue={summary.overdue} "
            f"due={summary.due} upcoming={summary.upcoming} stale={summary.stale} "
            f"escalated={summary.escalated} =="
        )
        lines.append(format_reminders(reminders_by_owner(reminders)[summary.owner]))
    return "\n".join(lines)


def _ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _ics_fold(line: str) -> list[str]:
    """Fold a content line to at most 75 octets per physical line."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return [line]
    parts: list[str] = []
    current = ""
    current_bytes = 0
    limit = 75
    for ch in line:
        ch_bytes = len(ch.encode("utf-8"))
        if current_bytes + ch_bytes > limit:
            parts.append(current)
            current = " " + ch
            current_bytes = 1 + ch_bytes
            limit = 75
        else:
            current += ch
            current_bytes += ch_bytes
    parts.append(current)
    return parts


def reminders_to_ics(
    reminders: list[Reminder],
    *,
    dtstamp: datetime | None = None,
    prodid: str = "-//crm-lite//reminders//EN",
) -> str:
    """Render reminders as iCalendar text (CRLF endings).

    Each reminder becomes an all-day VEVENT on its due date with a
    stable UID derived from customer, kind, and date. Pass ``dtstamp``
    for reproducible output in tests."""
    stamp = dtstamp or datetime.now(timezone.utc)
    if stamp.tzinfo is None:
        raise ValueError("dtstamp must be timezone-aware")
    stamp_text = stamp.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    logical_lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{prodid}",
        "CALSCALE:GREGORIAN",
    ]
    for r in reminders:
        summary = f"[{r.kind}] {r.customer_name} ({r.customer_id})"
        description = f"{r.detail} ({_when_text(r)})"
        if r.owner:
            description += f" owner: {r.owner}"
        if r.escalation:
            description += f" escalation: L{r.escalation}"
        logical_lines.extend([
            "BEGIN:VEVENT",
            f"UID:{r.customer_id}-{r.kind}-{r.due_date.strftime('%Y%m%d')}@crm-lite",
            f"DTSTAMP:{stamp_text}",
            f"DTSTART;VALUE=DATE:{r.due_date.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(r.due_date + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_ics_escape(summary)}",
            f"DESCRIPTION:{_ics_escape(description)}",
            "END:VEVENT",
        ])
    logical_lines.append("END:VCALENDAR")
    physical: list[str] = []
    for line in logical_lines:
        physical.extend(_ics_fold(line))
    return "\r\n".join(physical) + "\r\n"
