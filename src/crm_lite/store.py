"""In-memory store with JSON persistence."""
from __future__ import annotations

import json
from pathlib import Path

from .models import Customer, FollowUp, Stage


class CRMStore:
    def __init__(self) -> None:
        self._customers: dict[str, Customer] = {}
        self._followups: dict[str, FollowUp] = {}

    # --- customers CRUD ---
    def add_customer(self, customer: Customer) -> Customer:
        if customer.id in self._customers:
            raise ValueError(f"duplicate customer id: {customer.id}")
        self._customers[customer.id] = customer
        return customer

    def get_customer(self, customer_id: str) -> Customer:
        try:
            return self._customers[customer_id]
        except KeyError:
            raise KeyError(f"customer not found: {customer_id}") from None

    def update_customer(self, customer_id: str, **changes) -> Customer:
        cust = self.get_customer(customer_id)
        allowed = {"name", "company", "email", "phone", "tags", "stage", "total_amount", "deal_count", "created_at", "notes"}
        for key, value in changes.items():
            if key not in allowed:
                raise ValueError(f"unknown field: {key}")
            if key == "stage" and isinstance(value, str):
                value = Stage.from_value(value)
            if key == "tags":
                value = {t.strip() for t in value if str(t).strip()}
            setattr(cust, key, value)
        # re-validate numeric fields
        if cust.total_amount < 0:
            raise ValueError("total_amount must be >= 0")
        if cust.deal_count < 0:
            raise ValueError("deal_count must be >= 0")
        if not cust.name.strip():
            raise ValueError("customer name must not be empty")
        return cust

    def delete_customer(self, customer_id: str) -> bool:
        if customer_id not in self._customers:
            return False
        del self._customers[customer_id]
        # cascade delete followups
        to_remove = [fid for fid, f in self._followups.items() if f.customer_id == customer_id]
        for fid in to_remove:
            del self._followups[fid]
        return True

    def list_customers(self, stage: Stage | None = None, tag: str | None = None) -> list[Customer]:
        result = list(self._customers.values())
        if stage is not None:
            result = [c for c in result if c.stage == stage]
        if tag is not None:
            result = [c for c in result if tag in c.tags]
        return sorted(result, key=lambda c: c.id)

    def filter_by_tags(self, tags: list[str], mode: str = "any") -> list[Customer]:
        if mode not in ("any", "all"):
            raise ValueError("mode must be 'any' or 'all'")
        wanted = {t.strip() for t in tags if t.strip()}
        if not wanted:
            return self.list_customers()
        if mode == "any":
            return [c for c in self.list_customers() if c.tags & wanted]
        return [c for c in self.list_customers() if wanted.issubset(c.tags)]

    def search(self, keyword: str) -> list[Customer]:
        kw = keyword.strip().lower()
        if not kw:
            return self.list_customers()
        out = []
        for c in self.list_customers():
            hay = " ".join([c.id, c.name, c.company, c.email, c.phone, c.notes]).lower()
            if kw in hay:
                out.append(c)
        return out

    # --- tags ---
    def all_tags(self) -> list[str]:
        tags: set[str] = set()
        for c in self._customers.values():
            tags.update(c.tags)
        return sorted(tags)

    def tag_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for c in self._customers.values():
            for t in c.tags:
                counts[t] = counts.get(t, 0) + 1
        return dict(sorted(counts.items()))

    def rename_tag(self, old: str, new: str) -> int:
        changed = 0
        for c in self._customers.values():
            if old in c.tags:
                c.tags.discard(old)
                if new.strip():
                    c.tags.add(new.strip())
                changed += 1
        return changed

    # --- followups ---
    def add_followup(self, followup: FollowUp) -> FollowUp:
        if followup.customer_id not in self._customers:
            raise KeyError(f"customer not found: {followup.customer_id}")
        if followup.id in self._followups:
            raise ValueError(f"duplicate followup id: {followup.id}")
        self._followups[followup.id] = followup
        return followup

    def get_followup(self, followup_id: str) -> FollowUp:
        try:
            return self._followups[followup_id]
        except KeyError:
            raise KeyError(f"followup not found: {followup_id}") from None

    def list_followups(self, customer_id: str | None = None) -> list[FollowUp]:
        result = list(self._followups.values())
        if customer_id is not None:
            result = [f for f in result if f.customer_id == customer_id]
        return sorted(result, key=lambda f: (f.follow_date, f.id))

    def mark_followup_done(self, followup_id: str) -> FollowUp:
        f = self.get_followup(followup_id)
        f.done = True
        return f

    def delete_followup(self, followup_id: str) -> bool:
        if followup_id not in self._followups:
            return False
        del self._followups[followup_id]
        return True

    def __len__(self) -> int:
        return len(self._customers)

    # --- persistence ---
    def to_dict(self) -> dict:
        return {
            "customers": [c.to_dict() for c in self.list_customers()],
            "followups": [f.to_dict() for f in self.list_followups()],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CRMStore":
        store = cls()
        for cd in data.get("customers", []):
            store.add_customer(Customer.from_dict(cd))
        for fd in data.get("followups", []):
            store.add_followup(FollowUp.from_dict(fd))
        return store

    def save_json(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> "CRMStore":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)
