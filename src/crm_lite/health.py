"""Customer health score (0-100), formula stated in full.

score = recency (0-40) + frequency (0-30) + value (0-30)

- recency: days since the last follow-up (or since ``created_at``
  when there is none). <=7d: 40, <=30d: 30, <=60d: 20, <=90d: 10,
  else 0. Follow-ups dated in the future count as 0 days.
- frequency: follow-ups in the last 90 days, capped at 6:
  ``min(count, 6) / 6 * 30``.
- value: total_amount >= 100000: 30, >= 30000: 22, >= 5000: 14,
  > 0: 7, else 0.

Grades: >= 75 ``healthy``, >= 50 ``watch``, >= 25 ``at_risk``,
else ``critical``. Lost customers score 0 with grade ``lost`` (they
are out of the active book; the score would only mislead).

This is a transparent heuristic for triage, not a churn model: every
input is visible on the customer record and the formula above is the
whole computation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from .models import Customer, FollowUp, Stage

RECENCY_BANDS = ((7, 40.0), (30, 30.0), (60, 20.0), (90, 10.0))
VALUE_BANDS = ((100000.0, 30.0), (30000.0, 22.0), (5000.0, 14.0))
FREQUENCY_WINDOW_DAYS = 90
FREQUENCY_CAP = 6


@dataclass
class HealthScore:
    customer_id: str
    customer_name: str
    score: float
    grade: str
    recency_points: float
    frequency_points: float
    value_points: float
    days_since_contact: int
    followups_90d: int


def _recency_points(days: int) -> float:
    for limit, points in RECENCY_BANDS:
        if days <= limit:
            return points
    return 0.0


def _value_points(amount: float) -> float:
    for limit, points in VALUE_BANDS:
        if amount >= limit:
            return points
    return 7.0 if amount > 0 else 0.0


def grade_for(score: float) -> str:
    if score >= 75:
        return "healthy"
    if score >= 50:
        return "watch"
    if score >= 25:
        return "at_risk"
    return "critical"


def health_score(customer: Customer, followups: list[FollowUp], today: date) -> HealthScore:
    """Score one customer. ``followups`` may contain other customers'
    records; only this customer's are used."""
    mine = [f for f in followups if f.customer_id == customer.id]
    if customer.stage == Stage.LOST:
        last = max([customer.created_at] + [f.follow_date for f in mine])
        return HealthScore(
            customer_id=customer.id,
            customer_name=customer.name,
            score=0.0,
            grade="lost",
            recency_points=0.0,
            frequency_points=0.0,
            value_points=0.0,
            days_since_contact=max(0, (today - last).days),
            followups_90d=0,
        )
    last_contact = max([customer.created_at] + [f.follow_date for f in mine])
    days = max(0, (today - last_contact).days)
    window_start = today - timedelta(days=FREQUENCY_WINDOW_DAYS)
    recent = sum(1 for f in mine if window_start <= f.follow_date <= today)
    recency = _recency_points(days)
    frequency = min(recent, FREQUENCY_CAP) / FREQUENCY_CAP * 30.0
    value = _value_points(customer.total_amount)
    score = round(recency + frequency + value, 2)
    return HealthScore(
        customer_id=customer.id,
        customer_name=customer.name,
        score=score,
        grade=grade_for(score),
        recency_points=recency,
        frequency_points=round(frequency, 2),
        value_points=value,
        days_since_contact=days,
        followups_90d=recent,
    )


@dataclass
class HealthReport:
    scores: list[HealthScore]  # most at-risk first, lost last
    grade_counts: dict[str, int]

    def format_table(self) -> str:
        lines = ["customer  score  grade     recency  frequency  value  days_since  followups_90d"]
        for s in self.scores:
            lines.append(
                f"{s.customer_id:<9} {s.score:>5.1f}  {s.grade:<9} "
                f"{s.recency_points:>7.1f}  {s.frequency_points:>9.1f}  {s.value_points:>5.1f}  "
                f"{s.days_since_contact:>10}  {s.followups_90d:>13}"
            )
        counts = " ".join(f"{g}={n}" for g, n in self.grade_counts.items())
        lines.append(f"grades: {counts}" if counts else "grades: (none)")
        return "\n".join(lines)


def health_report(customers: list[Customer], followups: list[FollowUp], today: date) -> HealthReport:
    by_customer: dict[str, list[FollowUp]] = {}
    for f in followups:
        by_customer.setdefault(f.customer_id, []).append(f)
    scores = [health_score(c, by_customer.get(c.id, []), today) for c in customers]
    scores.sort(key=lambda s: (s.grade == "lost", s.score, s.customer_id))
    grade_counts: dict[str, int] = {}
    for s in scores:
        grade_counts[s.grade] = grade_counts.get(s.grade, 0) + 1
    ordered = {g: grade_counts[g] for g in ("critical", "at_risk", "watch", "healthy", "lost") if g in grade_counts}
    return HealthReport(scores=scores, grade_counts=ordered)
