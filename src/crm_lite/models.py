"""Data models for crm-lite."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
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

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("customer id must not be empty")
        if not self.name.strip():
            raise ValueError("customer name must not be empty")
        if self.total_amount < 0:
            raise ValueError("total_amount must be >= 0")
        if self.deal_count < 0:
            raise ValueError("deal_count must be >= 0")
        self.tags = {t.strip() for t in self.tags if t.strip()}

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
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Customer":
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
            created_at=date.fromisoformat(str(data.get("created_at", date.today().isoformat()))),
            notes=str(data.get("notes", "")),
        )


@dataclass
class FollowUp:
    id: str
    customer_id: str
    follow_date: date
    content: str
    next_date: date | None = None
    done: bool = False

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("followup id must not be empty")
        if not self.customer_id.strip():
            raise ValueError("customer_id must not be empty")
        if not self.content.strip():
            raise ValueError("content must not be empty")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "customer_id": self.customer_id,
            "follow_date": self.follow_date.isoformat(),
            "content": self.content,
            "next_date": self.next_date.isoformat() if self.next_date else None,
            "done": self.done,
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
        )
