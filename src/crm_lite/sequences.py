"""Multi-step follow-up sequences (cadences).

A :class:`SequencePlan` is an ordered list of steps, each with a day
offset from enrollment, a channel, and a message template. Templates
may use ``{name}``, ``{company}`` and ``{owner}`` placeholders; any
other placeholder is rejected at plan creation so a typo fails loudly
instead of reaching a customer.

An :class:`Enrollment` binds one customer to one plan. Steps complete
strictly in order. ``CRMStore.complete_step`` records a real
:class:`~crm_lite.models.FollowUp` for the completed step, so sequence
work shows up in reminders and timelines like any other follow-up.
"""
from __future__ import annotations

import string
from dataclasses import dataclass, field
from datetime import date, timedelta

from .models import Customer

ALLOWED_PLACEHOLDERS = {"name", "company", "owner"}


def _validate_template(template: str) -> None:
    if not template.strip():
        raise ValueError("step template must not be empty")
    for _, field_name, _, _ in string.Formatter().parse(template):
        if field_name is not None and field_name not in ALLOWED_PLACEHOLDERS:
            raise ValueError(
                f"unknown template placeholder: {{{field_name}}} "
                f"(allowed: {', '.join(sorted(ALLOWED_PLACEHOLDERS))})"
            )


def render_template(template: str, customer: Customer) -> str:
    _validate_template(template)
    return template.format(
        name=customer.name,
        company=customer.company or customer.name,
        owner=customer.owner or "我",
    )


@dataclass
class SequenceStep:
    day_offset: int
    channel: str
    template: str

    def __post_init__(self) -> None:
        if isinstance(self.day_offset, bool) or not isinstance(self.day_offset, int):
            raise ValueError("day_offset must be an integer")
        if self.day_offset < 0:
            raise ValueError("day_offset must be >= 0")
        if not self.channel.strip():
            raise ValueError("step channel must not be empty")
        self.channel = self.channel.strip()
        _validate_template(self.template)

    def to_dict(self) -> dict:
        return {"day_offset": self.day_offset, "channel": self.channel, "template": self.template}

    @classmethod
    def from_dict(cls, data: dict) -> "SequenceStep":
        return cls(
            day_offset=int(data["day_offset"]),
            channel=str(data["channel"]),
            template=str(data["template"]),
        )


@dataclass
class SequencePlan:
    id: str
    name: str
    steps: list[SequenceStep]

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("plan id must not be empty")
        if not self.name.strip():
            raise ValueError("plan name must not be empty")
        if not self.steps:
            raise ValueError("a sequence plan needs at least one step")
        offsets = [s.day_offset for s in self.steps]
        if offsets != sorted(offsets) or len(set(offsets)) != len(offsets):
            raise ValueError("step day_offsets must be strictly increasing")

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "steps": [s.to_dict() for s in self.steps]}

    @classmethod
    def from_dict(cls, data: dict) -> "SequencePlan":
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            steps=[SequenceStep.from_dict(s) for s in data.get("steps", [])],
        )


@dataclass
class Enrollment:
    id: str
    customer_id: str
    plan_id: str
    started_at: date
    completed_steps: list[int] = field(default_factory=list)
    status: str = "active"  # active | completed | cancelled

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("enrollment id must not be empty")
        if not self.customer_id.strip():
            raise ValueError("customer_id must not be empty")
        if not self.plan_id.strip():
            raise ValueError("plan_id must not be empty")
        if not isinstance(self.started_at, date):
            raise ValueError("started_at must be a date")
        if self.status not in ("active", "completed", "cancelled"):
            raise ValueError(f"unknown enrollment status: {self.status!r}")
        if self.completed_steps != list(range(len(self.completed_steps))):
            raise ValueError("completed_steps must be a prefix [0..k-1]")

    def next_step_index(self, plan: SequencePlan) -> int | None:
        idx = len(self.completed_steps)
        return idx if idx < len(plan.steps) else None

    def step_due_date(self, plan: SequencePlan, step_index: int) -> date:
        if not 0 <= step_index < len(plan.steps):
            raise ValueError(f"step index out of range: {step_index}")
        return self.started_at + timedelta(days=plan.steps[step_index].day_offset)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "plan_id": self.plan_id,
            "started_at": self.started_at.isoformat(),
            "completed_steps": list(self.completed_steps),
            "status": self.status,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Enrollment":
        return cls(
            id=str(data["id"]),
            customer_id=str(data["customer_id"]),
            plan_id=str(data["plan_id"]),
            started_at=date.fromisoformat(str(data["started_at"])),
            completed_steps=[int(x) for x in data.get("completed_steps", [])],
            status=str(data.get("status", "active")),
        )


@dataclass
class DueStep:
    enrollment_id: str
    customer_id: str
    customer_name: str
    plan_id: str
    step_index: int
    channel: str
    due_date: date
    overdue_days: int  # >0 overdue, 0 due today, <0 due in -overdue_days
    text: str


def due_steps(
    enrollments: list[Enrollment],
    plans: dict[str, SequencePlan],
    customers: dict[str, Customer],
    today: date,
    horizon_days: int = 0,
) -> list[DueStep]:
    """The work queue: next pending step of each active enrollment whose
    due date is at most ``today + horizon_days``. Sorted by due date,
    then customer id. Enrollments whose customer or plan is missing
    raise KeyError rather than being silently skipped."""
    if horizon_days < 0:
        raise ValueError("horizon_days must be >= 0")
    out: list[DueStep] = []
    for enrollment in enrollments:
        if enrollment.status != "active":
            continue
        plan = plans.get(enrollment.plan_id)
        if plan is None:
            raise KeyError(f"plan not found: {enrollment.plan_id}")
        customer = customers.get(enrollment.customer_id)
        if customer is None:
            raise KeyError(f"customer not found: {enrollment.customer_id}")
        idx = enrollment.next_step_index(plan)
        if idx is None:
            continue
        due = enrollment.step_due_date(plan, idx)
        if due > today + timedelta(days=horizon_days):
            continue
        step = plan.steps[idx]
        out.append(DueStep(
            enrollment_id=enrollment.id,
            customer_id=customer.id,
            customer_name=customer.name,
            plan_id=plan.id,
            step_index=idx,
            channel=step.channel,
            due_date=due,
            overdue_days=(today - due).days,
            text=render_template(step.template, customer),
        ))
    out.sort(key=lambda d: (d.due_date, d.customer_id, d.enrollment_id))
    return out


def format_due_steps(items: list[DueStep]) -> str:
    if not items:
        return "no sequence steps due"
    lines = []
    for item in items:
        if item.overdue_days > 0:
            when = f"overdue {item.overdue_days}d"
        elif item.overdue_days == 0:
            when = "due today"
        else:
            when = f"in {-item.overdue_days}d"
        lines.append(
            f"[{item.channel}] {item.customer_id} {item.customer_name} "
            f"step {item.step_index + 1} {item.due_date.isoformat()} ({when}): {item.text}"
        )
    return "\n".join(lines)
