"""Data models for crm-lite.

Money note: ``Customer.total_amount`` and ``expected_amount`` are stored
as floats for backward compatibility with the 0.1 API, but every value
is validated to be finite and non-negative, and all money arithmetic in
the analytics layer (see :mod:`crm_lite.pipeline`) is done with
``decimal.Decimal``. Use :meth:`Customer.total_amount_decimal` when an
exact decimal view is needed.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum


class Stage(Enum):
    LEAD = "lead"
    CONTACT = "contact"
    OPPORTUNITY = "opportunity"
    NEGOTIATION = "negotiation"
    WON = "won"
    LOST = "lost"

    @property
    def label(self) -> str:
        return {
            Stage.LEAD: "线索",
            Stage.CONTACT: "接触",
            Stage.OPPORTUNITY: "商机",
            Stage.NEGOTIATION: "谈判",
            Stage.WON: "成交",
            Stage.LOST: "流失",
        }[self]

    @classmethod
    def from_value(cls, value: str) -> "Stage":
        v = value.strip().lower()
        for member in cls:
            if member.value == v or member.label == value.strip():
                return member
        raise ValueError(f"unknown stage: {value!r}")


PIPELINE: list[Stage] = [
    Stage.LEAD,
    Stage.CONTACT,
    Stage.OPPORTUNITY,
    Stage.NEGOTIATION,
    Stage.WON,
]

#: Terminal stages: a customer in one of these cannot move forward.
TERMINAL_STAGES = (Stage.WON, Stage.LOST)


def _validate_money(value: float, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError(f"{field_name} must be a number")
    out = float(value)
    if not math.isfinite(out):
        raise ValueError(f"{field_name} must be finite")
    if out < 0:
        raise ValueError(f"{field_name} must be >= 0")
    return out


def _validate_email(email: str) -> None:
    if not email:
        return
    if any(ch.isspace() for ch in email) or "@" not in email:
        raise ValueError(f"invalid email: {email!r}")
    local, _, domain = email.partition("@")
    if not local or "." not in domain:
        raise ValueError(f"invalid email: {email!r}")


def _validate_phone(phone: str) -> None:
    if not phone:
        return
    if any(ch.isalpha() for ch in phone):
        raise ValueError(f"invalid phone: {phone!r}")


@dataclass
class Customer:
    id: str
    name: str
    company: str = ""
    email: str = ""
    phone: str = ""
    tags: set[str] = field(default_factory=set)
    stage: Stage = Stage.LEAD
    total_amount: float = 0.0
    deal_count: int = 0
    created_at: date = field(default_factory=date.today)
    notes: str = ""
    #: Sales owner responsible for this customer ("" = unassigned).
    owner: str = ""
    #: Expected deal value while the customer is in the pipeline.
    #: Used by the weighted revenue forecast; 0 means "not estimated".
    expected_amount: float = 0.0
    #: Date the customer entered the current stage. Defaults to
    #: ``created_at`` when not given.
    stage_entered_at: date | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("customer id must not be empty")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("customer name must not be empty")
        self.id = self.id.strip()
        self.name = self.name.strip()
        self.company = str(self.company).strip()
        self.email = str(self.email).strip()
        self.phone = str(self.phone).strip()
        self.owner = str(self.owner).strip()
        _validate_email(self.email)
        _validate_phone(self.phone)
        if isinstance(self.stage, str):
            self.stage = Stage.from_value(self.stage)
        if not isinstance(self.stage, Stage):
            raise ValueError(f"stage must be a Stage, got {type(self.stage).__name__}")
        self.total_amount = _validate_money(self.total_amount, "total_amount")
        self.expected_amount = _validate_money(self.expected_amount, "expected_amount")
        if isinstance(self.deal_count, bool) or not isinstance(self.deal_count, int):
            raise ValueError("deal_count must be an integer")
        if self.deal_count < 0:
            raise ValueError("deal_count must be >= 0")
        if not isinstance(self.created_at, date):
            raise ValueError("created_at must be a date")
        if self.stage_entered_at is None:
            self.stage_entered_at = self.created_at
        if not isinstance(self.stage_entered_at, date):
            raise ValueError("stage_entered_at must be a date")
        cleaned_tags: set[str] = set()
        for t in self.tags:
            if not isinstance(t, str):
                raise ValueError("tags must be strings")
            if t.strip():
                cleaned_tags.add(t.strip())
        self.tags = cleaned_tags

    @property
    def total_amount_decimal(self) -> Decimal:
        return Decimal(str(self.total_amount))

    @property
    def expected_amount_decimal(self) -> Decimal:
        return Decimal(str(self.expected_amount))

    @property
    def pipeline_index(self) -> int:
        """Index in PIPELINE, or -1 for the lost side state."""
        if self.stage in PIPELINE:
            return PIPELINE.index(self.stage)
        return -1

    def add_tag(self, tag: str) -> None:
        t = tag.strip()
        if t:
            self.tags.add(t)

    def remove_tag(self, tag: str) -> bool:
        t = tag.strip()
        if t in self.tags:
            self.tags.discard(t)
            return True
        return False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "company": self.company,
            "email": self.email,
            "phone": self.phone,
            "tags": sorted(self.tags),
            "stage": self.stage.value,
            "total_amount": self.total_amount,
            "deal_count": self.deal_count,
            "created_at": self.created_at.isoformat(),
            "notes": self.notes,
            "owner": self.owner,
            "expected_amount": self.expected_amount,
            "stage_entered_at": self.stage_entered_at.isoformat(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Customer":
        created = date.fromisoformat(str(data.get("created_at", date.today().isoformat())))
        entered_raw = data.get("stage_entered_at")
        return cls(
            id=str(data["id"]),
            name=str(data["name"]),
            company=str(data.get("company", "")),
            email=str(data.get("email", "")),
            phone=str(data.get("phone", "")),
            tags=set(data.get("tags", [])),
            stage=Stage.from_value(str(data.get("stage", "lead"))),
            total_amount=float(data.get("total_amount", 0.0)),
            deal_count=int(data.get("deal_count", 0)),
            created_at=created,
            notes=str(data.get("notes", "")),
            owner=str(data.get("owner", "")),
            expected_amount=float(data.get("expected_amount", 0.0)),
            stage_entered_at=date.fromisoformat(str(entered_raw)) if entered_raw else created,
        )


@dataclass
class FollowUp:
    id: str
    customer_id: str
    follow_date: date
    content: str
    next_date: date | None = None
    done: bool = False
    #: Contact channel, e.g. "phone", "wechat", "email", "visit".
    channel: str = ""
    #: Outcome note, e.g. "sent quote", "no answer".
    outcome: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("followup id must not be empty")
        if not self.customer_id.strip():
            raise ValueError("customer_id must not be empty")
        if not self.content.strip():
            raise ValueError("content must not be empty")
        if not isinstance(self.follow_date, date):
            raise ValueError("follow_date must be a date")
        if self.next_date is not None and not isinstance(self.next_date, date):
            raise ValueError("next_date must be a date")
        # Note: next_date earlier than follow_date is tolerated for
        # backward compatibility with 0.1 data; reminders simply treat
        # next_date as the due date.
        self.channel = str(self.channel).strip()
        self.outcome = str(self.outcome).strip()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "follow_date": self.follow_date.isoformat(),
            "content": self.content,
            "next_date": self.next_date.isoformat() if self.next_date else None,
            "done": self.done,
            "channel": self.channel,
            "outcome": self.outcome,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FollowUp":
        nd = data.get("next_date")
        return cls(
            id=str(data["id"]),
            customer_id=str(data["customer_id"]),
            follow_date=date.fromisoformat(str(data["follow_date"])),
            content=str(data["content"]),
            next_date=date.fromisoformat(str(nd)) if nd else None,
            done=bool(data.get("done", False)),
            channel=str(data.get("channel", "")),
            outcome=str(data.get("outcome", "")),
        )


@dataclass
class StageTransition:
    """One recorded stage change. The history behind pipeline analytics."""

    id: str
    customer_id: str
    from_stage: Stage
    to_stage: Stage
    changed_at: date
    note: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("transition id must not be empty")
        if not self.customer_id.strip():
            raise ValueError("customer_id must not be empty")
        if isinstance(self.from_stage, str):
            self.from_stage = Stage.from_value(self.from_stage)
        if isinstance(self.to_stage, str):
            self.to_stage = Stage.from_value(self.to_stage)
        if self.from_stage == self.to_stage:
            raise ValueError("from_stage and to_stage must differ")
        if not isinstance(self.changed_at, date):
            raise ValueError("changed_at must be a date")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "from_stage": self.from_stage.value,
            "to_stage": self.to_stage.value,
            "changed_at": self.changed_at.isoformat(),
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "StageTransition":
        return cls(
            id=str(data["id"]),
            customer_id=str(data["customer_id"]),
            from_stage=Stage.from_value(str(data["from_stage"])),
            to_stage=Stage.from_value(str(data["to_stage"])),
            changed_at=date.fromisoformat(str(data["changed_at"])),
            note=str(data.get("note", "")),
        )


def check_transition(from_stage: Stage, to_stage: Stage) -> None:
    """Validate a stage change; raise ValueError when it is illegal.

    Rules:
    - staying in the same stage is not a transition;
    - ``won`` is terminal: a won customer cannot move anywhere;
    - ``lost`` is terminal except for reopening to ``lead``;
    - pipeline stages may move forward (skipping allowed, it is
      recorded) or backward (regression, also recorded), and any
      pipeline stage may move to ``lost``.
    """
    if from_stage == to_stage:
        raise ValueError(f"customer is already in stage {to_stage.value}")
    if from_stage == Stage.WON:
        raise ValueError("won is a terminal stage; a won customer cannot change stage")
    if from_stage == Stage.LOST and to_stage != Stage.LEAD:
        raise ValueError("lost is a terminal stage; only reopening to lead is allowed")


@dataclass
class Activity:
    """One entry in a customer's activity log / timeline."""

    id: str
    customer_id: str
    kind: str  # created | stage_changed | merged | sequence | note | call | ...
    at: date
    detail: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("activity id must not be empty")
        if not self.customer_id.strip():
            raise ValueError("customer_id must not be empty")
        if not self.kind.strip():
            raise ValueError("activity kind must not be empty")
        if not isinstance(self.at, date):
            raise ValueError("at must be a date")
        self.kind = self.kind.strip()

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "kind": self.kind,
            "at": self.at.isoformat(),
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Activity":
        return cls(
            id=str(data["id"]),
            customer_id=str(data["customer_id"]),
            kind=str(data["kind"]),
            at=date.fromisoformat(str(data["at"])),
            detail=str(data.get("detail", "")),
        )
