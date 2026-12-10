"""In-memory store with JSON persistence.

The store owns customers, follow-ups, stage transitions, the activity
log, follow-up sequence plans/enrollments, and merge audits. Every
stage change goes through :meth:`CRMStore.change_stage`, which
validates the transition (see :func:`crm_lite.models.check_transition`)
and records it, so pipeline analytics always have a history to work
from. JSON written by 0.1 (only ``customers``/``followups`` keys)
still loads; missing collections default to empty.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .dedupe import MergeAudit, merge_pair
from .models import (
    Activity,
    Customer,
    FollowUp,
    Stage,
    StageTransition,
    check_transition,
)
from .sequences import Enrollment, SequencePlan, due_steps, render_template


@dataclass
class TimelineEvent:
    at: date
    kind: str  # created | followup | stage_changed | activity kind
    title: str
    detail: str = ""


class CRMStore:
    def __init__(self) -> None:
        self._customers: dict[str, Customer] = {}
        self._followups: dict[str, FollowUp] = {}
        self._transitions: dict[str, StageTransition] = {}
        self._activities: dict[str, Activity] = {}
        self._plans: dict[str, SequencePlan] = {}
        self._enrollments: dict[str, Enrollment] = {}
        self._merge_audits: list[MergeAudit] = []
        self._counters: dict[str, int] = {}

    # --- internal helpers ---
    def _next_id(self, prefix: str, existing: dict) -> str:
        n = self._counters.get(prefix, 0)
        while True:
            n += 1
            candidate = f"{prefix}{n}"
            if candidate not in existing:
                self._counters[prefix] = n
                return candidate

    def _log_activity(self, customer_id: str, kind: str, at: date, detail: str = "") -> Activity:
        activity = Activity(
            id=self._next_id("A", self._activities),
            customer_id=customer_id,
            kind=kind,
            at=at,
            detail=detail,
        )
        self._activities[activity.id] = activity
        return activity

    # --- customers CRUD ---
    def add_customer(self, customer: Customer) -> Customer:
        if customer.id in self._customers:
            raise ValueError(f"duplicate customer id: {customer.id}")
        self._customers[customer.id] = customer
        self._log_activity(customer.id, "created", customer.created_at,
                           f"customer created at stage {customer.stage.value}")
        return customer

    def get_customer(self, customer_id: str) -> Customer:
        try:
            return self._customers[customer_id]
        except KeyError:
            raise KeyError(f"customer not found: {customer_id}") from None

    def update_customer(self, customer_id: str, **changes) -> Customer:
        cust = self.get_customer(customer_id)
        allowed = {"name", "company", "email", "phone", "tags", "stage", "total_amount",
                   "deal_count", "created_at", "notes", "owner", "expected_amount",
                   "stage_entered_at"}
        for key in changes:
            if key not in allowed:
                raise ValueError(f"unknown field: {key}")
        # Validate a stage change before mutating anything.
        new_stage: Stage | None = None
        if "stage" in changes:
            raw = changes["stage"]
            new_stage = Stage.from_value(raw) if isinstance(raw, str) else raw
            if not isinstance(new_stage, Stage):
                raise ValueError("stage must be a Stage or stage string")
            if new_stage != cust.stage:
                check_transition(cust.stage, new_stage)
        # Validate the merged values through the model rules before
        # mutating anything, so a rejected update changes nothing.
        merged = {
            "name": cust.name, "company": cust.company, "email": cust.email,
            "phone": cust.phone, "tags": set(cust.tags), "stage": cust.stage,
            "total_amount": cust.total_amount, "deal_count": cust.deal_count,
            "created_at": cust.created_at, "notes": cust.notes, "owner": cust.owner,
            "expected_amount": cust.expected_amount, "stage_entered_at": cust.stage_entered_at,
        }
        for key, value in changes.items():
            if key == "stage":
                continue
            if key == "tags":
                value = {t.strip() for t in value if str(t).strip()}
            merged[key] = value
        validated = Customer(id=cust.id, **merged)
        for key, value in changes.items():
            if key == "stage":
                continue
            setattr(cust, key, getattr(validated, key))
        if new_stage is not None and new_stage != cust.stage:
            at = changes.get("stage_entered_at") or date.today()
            self._record_transition(cust, new_stage, at, note="via update_customer")
        return cust

    def delete_customer(self, customer_id: str) -> bool:
        if customer_id not in self._customers:
            return False
        del self._customers[customer_id]
        for collection in (self._followups, self._transitions, self._activities, self._enrollments):
            to_remove = [k for k, v in collection.items() if v.customer_id == customer_id]
            for k in to_remove:
                del collection[k]
        return True

    def list_customers(
        self,
        stage: Stage | None = None,
        tag: str | None = None,
        owner: str | None = None,
    ) -> list[Customer]:
        result = list(self._customers.values())
        if stage is not None:
            result = [c for c in result if c.stage == stage]
        if tag is not None:
            result = [c for c in result if tag in c.tags]
        if owner is not None:
            result = [c for c in result if c.owner == owner]
        return sorted(result, key=lambda c: c.id)

    def owners(self) -> list[str]:
        return sorted({c.owner for c in self._customers.values() if c.owner})

    def filter_by_tags(self, tags: list[str], mode: str = "any") -> list[Customer]:
        if mode not in ("any", "all"):
            raise ValueError("mode must be 'any' or 'all'")
        wanted = {t.strip() for t in tags if t.strip()}
        if not wanted:
            return self.list_customers()
        if mode == "any":
            return [c for c in self.list_customers() if c.tags & wanted]
        return [c for c in self.list_customers() if wanted.issubset(c.tags)]

    def segment(
        self,
        *,
        tags: list[str] | None = None,
        tag_mode: str = "any",
        stages: list[Stage] | None = None,
        tiers: list[str] | None = None,
        owner: str | None = None,
        min_amount: float | None = None,
        tier_config=None,
    ) -> list[Customer]:
        """Filter customers by tag / stage / tier / owner / amount.

        All given criteria must hold (AND across criteria). Tier names
        are matched against :func:`crm_lite.tiers.classify`."""
        from .tiers import classify  # local import: tiers has no store dependency

        result = self.list_customers()
        if tags:
            tagged = {c.id for c in self.filter_by_tags(tags, mode=tag_mode)}
            result = [c for c in result if c.id in tagged]
        if stages:
            stage_set = set(stages)
            result = [c for c in result if c.stage in stage_set]
        if tiers:
            tier_set = set(tiers)
            result = [c for c in result if classify(c, tier_config) in tier_set]
        if owner is not None:
            result = [c for c in result if c.owner == owner]
        if min_amount is not None:
            result = [c for c in result if c.total_amount >= min_amount]
        return result

    def search(self, keyword: str) -> list[Customer]:
        kw = keyword.strip().lower()
        if not kw:
            return self.list_customers()
        out = []
        for c in self.list_customers():
            hay = " ".join([c.id, c.name, c.company, c.email, c.phone, c.notes, c.owner]).lower()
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

    # --- stage transitions ---
    def _record_transition(self, cust: Customer, to_stage: Stage, at: date, note: str = "") -> StageTransition:
        transition = StageTransition(
            id=self._next_id("T", self._transitions),
            customer_id=cust.id,
            from_stage=cust.stage,
            to_stage=to_stage,
            changed_at=at,
            note=note,
        )
        self._transitions[transition.id] = transition
        cust.stage = to_stage
        cust.stage_entered_at = at
        self._log_activity(cust.id, "stage_changed", at,
                           f"{transition.from_stage.value} -> {to_stage.value}" + (f": {note}" if note else ""))
        return transition

    def change_stage(
        self,
        customer_id: str,
        to_stage: Stage | str,
        at: date | None = None,
        note: str = "",
    ) -> StageTransition:
        """Move a customer to a new stage, validating the transition.

        Illegal moves (out of ``won``, out of ``lost`` except reopening
        to ``lead``, or staying put) raise ValueError and change
        nothing. ``at`` defaults to today and must not precede the
        customer's current stage entry."""
        cust = self.get_customer(customer_id)
        target = Stage.from_value(to_stage) if isinstance(to_stage, str) else to_stage
        check_transition(cust.stage, target)
        when = at or date.today()
        if when < (cust.stage_entered_at or cust.created_at):
            raise ValueError("stage change date must not precede current stage entry")
        return self._record_transition(cust, target, when, note=note)

    def list_transitions(self, customer_id: str | None = None) -> list[StageTransition]:
        result = list(self._transitions.values())
        if customer_id is not None:
            result = [t for t in result if t.customer_id == customer_id]
        return sorted(result, key=lambda t: (t.changed_at, t.id))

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

    # --- activities and timeline ---
    def add_activity(self, customer_id: str, kind: str, at: date, detail: str = "") -> Activity:
        self.get_customer(customer_id)
        return self._log_activity(customer_id, kind, at, detail)

    def list_activities(self, customer_id: str | None = None, kind: str | None = None) -> list[Activity]:
        result = list(self._activities.values())
        if customer_id is not None:
            result = [a for a in result if a.customer_id == customer_id]
        if kind is not None:
            result = [a for a in result if a.kind == kind]
        return sorted(result, key=lambda a: (a.at, a.id))

    def timeline(self, customer_id: str) -> list[TimelineEvent]:
        """Chronological interaction timeline: creation, follow-ups,
        stage changes, and logged activities, oldest first."""
        cust = self.get_customer(customer_id)
        history = self.list_transitions(customer_id)
        initial_stage = history[0].from_stage if history else cust.stage
        events: list[TimelineEvent] = [
            TimelineEvent(at=cust.created_at, kind="created",
                          title=f"customer created ({cust.name})",
                          detail=f"initial stage {initial_stage.value}")
        ]
        for f in self.list_followups(customer_id):
            title = f"follow-up{f' via {f.channel}' if f.channel else ''}: {f.content}"
            detail = f"outcome: {f.outcome}" if f.outcome else ""
            if f.next_date:
                detail = (detail + f" next: {f.next_date.isoformat()}").strip()
            events.append(TimelineEvent(at=f.follow_date, kind="followup", title=title, detail=detail))
        for t in self.list_transitions(customer_id):
            events.append(TimelineEvent(
                at=t.changed_at, kind="stage_changed",
                title=f"stage {t.from_stage.value} -> {t.to_stage.value}", detail=t.note))
        for a in self.list_activities(customer_id):
            if a.kind in ("created", "stage_changed"):
                continue  # already represented above
            events.append(TimelineEvent(at=a.at, kind=a.kind, title=a.kind, detail=a.detail))
        order = {"created": 0, "stage_changed": 1, "followup": 2}
        events.sort(key=lambda e: (e.at, order.get(e.kind, 3), e.title))
        return events

    def format_timeline(self, customer_id: str) -> str:
        lines = []
        for event in self.timeline(customer_id):
            suffix = f" ({event.detail})" if event.detail else ""
            lines.append(f"{event.at.isoformat()} [{event.kind}] {event.title}{suffix}")
        return "\n".join(lines)

    # --- dedupe merge ---
    def merge_customers(
        self,
        keep_id: str,
        drop_id: str,
        *,
        amount_policy: str = "max",
        at: date | None = None,
    ) -> MergeAudit:
        """Merge ``drop_id`` into ``keep_id`` with a stored audit.

        Follow-ups, transitions, activities, and enrollments of the
        dropped customer are reassigned to the kept one; the dropped
        record is removed. Returns the audit (also kept in
        :meth:`merge_audits`)."""
        if keep_id == drop_id:
            raise ValueError("cannot merge a customer with itself")
        keep = self.get_customer(keep_id)
        drop = self.get_customer(drop_id)
        merged, audit = merge_pair(keep, drop, amount_policy=amount_policy, at=at)
        for collection, attr in (
            (self._followups, "followups_moved"),
            (self._transitions, "transitions_moved"),
            (self._activities, "activities_moved"),
        ):
            moved = 0
            for item in collection.values():
                if item.customer_id == drop_id:
                    item.customer_id = keep_id
                    moved += 1
            setattr(audit, attr, moved)
        for enrollment in self._enrollments.values():
            if enrollment.customer_id == drop_id:
                enrollment.customer_id = keep_id
        self._customers[keep_id] = merged
        del self._customers[drop_id]
        self._merge_audits.append(audit)
        self._log_activity(keep_id, "merged", audit.at,
                           f"merged {drop_id} into {keep_id} (policy={amount_policy})")
        return audit

    def merge_audits(self) -> list[MergeAudit]:
        return list(self._merge_audits)

    # --- sequences ---
    def add_plan(self, plan: SequencePlan) -> SequencePlan:
        if plan.id in self._plans:
            raise ValueError(f"duplicate plan id: {plan.id}")
        self._plans[plan.id] = plan
        return plan

    def get_plan(self, plan_id: str) -> SequencePlan:
        try:
            return self._plans[plan_id]
        except KeyError:
            raise KeyError(f"plan not found: {plan_id}") from None

    def list_plans(self) -> list[SequencePlan]:
        return [self._plans[k] for k in sorted(self._plans)]

    def enroll(
        self,
        customer_id: str,
        plan_id: str,
        started_at: date | None = None,
        enrollment_id: str | None = None,
    ) -> Enrollment:
        cust = self.get_customer(customer_id)
        self.get_plan(plan_id)
        if cust.stage == Stage.LOST:
            raise ValueError("cannot enroll a lost customer in a follow-up sequence")
        for existing in self._enrollments.values():
            if (existing.customer_id == customer_id and existing.plan_id == plan_id
                    and existing.status == "active"):
                raise ValueError(f"customer {customer_id} already has an active enrollment in plan {plan_id}")
        eid = enrollment_id or self._next_id("E", self._enrollments)
        if eid in self._enrollments:
            raise ValueError(f"duplicate enrollment id: {eid}")
        enrollment = Enrollment(
            id=eid, customer_id=customer_id, plan_id=plan_id,
            started_at=started_at or date.today(),
        )
        self._enrollments[eid] = enrollment
        self._log_activity(customer_id, "sequence", enrollment.started_at,
                           f"enrolled in plan {plan_id} ({eid})")
        return enrollment

    def get_enrollment(self, enrollment_id: str) -> Enrollment:
        try:
            return self._enrollments[enrollment_id]
        except KeyError:
            raise KeyError(f"enrollment not found: {enrollment_id}") from None

    def list_enrollments(self, customer_id: str | None = None) -> list[Enrollment]:
        result = list(self._enrollments.values())
        if customer_id is not None:
            result = [e for e in result if e.customer_id == customer_id]
        return sorted(result, key=lambda e: e.id)

    def cancel_enrollment(self, enrollment_id: str) -> Enrollment:
        enrollment = self.get_enrollment(enrollment_id)
        if enrollment.status != "active":
            raise ValueError(f"enrollment {enrollment_id} is not active (status={enrollment.status})")
        enrollment.status = "cancelled"
        return enrollment

    def complete_step(self, enrollment_id: str, at: date | None = None) -> FollowUp:
        """Complete the next pending step and record it as a follow-up.

        Steps complete strictly in order; completing a finished or
        cancelled enrollment raises ValueError. The generated follow-up
        carries the rendered template text and a next_date pointing at
        the following step (or None after the last step)."""
        enrollment = self.get_enrollment(enrollment_id)
        if enrollment.status != "active":
            raise ValueError(f"enrollment {enrollment_id} is not active (status={enrollment.status})")
        plan = self.get_plan(enrollment.plan_id)
        idx = enrollment.next_step_index(plan)
        if idx is None:
            raise ValueError(f"enrollment {enrollment_id} has no pending steps")
        cust = self.get_customer(enrollment.customer_id)
        when = at or date.today()
        if when < enrollment.started_at:
            raise ValueError("step completion date must not precede enrollment start")
        step = plan.steps[idx]
        next_idx = idx + 1
        next_date = enrollment.step_due_date(plan, next_idx) if next_idx < len(plan.steps) else None
        if next_date is not None and next_date < when:
            next_date = when
        followup = FollowUp(
            id=f"{enrollment.id}-step{idx + 1}",
            customer_id=cust.id,
            follow_date=when,
            content=render_template(step.template, cust),
            next_date=next_date,
            channel=step.channel,
            outcome=f"sequence {plan.id} step {idx + 1}",
        )
        self.add_followup(followup)
        enrollment.completed_steps.append(idx)
        if enrollment.next_step_index(plan) is None:
            enrollment.status = "completed"
        self._log_activity(cust.id, "sequence", when,
                           f"completed step {idx + 1} of plan {plan.id} ({enrollment.id})")
        return followup

    def due_sequence_steps(self, today: date, horizon_days: int = 0):
        return due_steps(
            self.list_enrollments(),
            {p.id: p for p in self.list_plans()},
            {c.id: c for c in self.list_customers()},
            today,
            horizon_days=horizon_days,
        )

    def __len__(self) -> int:
        return len(self._customers)

    # --- persistence ---
    def to_dict(self) -> dict:
        return {
            "version": 2,
            "customers": [c.to_dict() for c in self.list_customers()],
            "followups": [f.to_dict() for f in self.list_followups()],
            "transitions": [t.to_dict() for t in self.list_transitions()],
            "activities": [a.to_dict() for a in self.list_activities()],
            "plans": [p.to_dict() for p in self.list_plans()],
            "enrollments": [e.to_dict() for e in self.list_enrollments()],
            "merge_audits": [a.to_dict() for a in self._merge_audits],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CRMStore":
        store = cls()
        for cd in data.get("customers", []):
            store.add_customer(Customer.from_dict(cd))
        for fd in data.get("followups", []):
            store.add_followup(FollowUp.from_dict(fd))
        for td in data.get("transitions", []):
            transition = StageTransition.from_dict(td)
            if transition.id in store._transitions:
                raise ValueError(f"duplicate transition id: {transition.id}")
            store._transitions[transition.id] = transition
        # Activities recorded by add_customer are replaced by the saved
        # log when one exists, so a round-trip does not duplicate them.
        saved_activities = data.get("activities")
        if saved_activities is not None:
            store._activities = {}
            for ad in saved_activities:
                activity = Activity.from_dict(ad)
                store._activities[activity.id] = activity
        for pd in data.get("plans", []):
            store.add_plan(SequencePlan.from_dict(pd))
        for ed in data.get("enrollments", []):
            enrollment = Enrollment.from_dict(ed)
            store.get_customer(enrollment.customer_id)
            store.get_plan(enrollment.plan_id)
            if enrollment.id in store._enrollments:
                raise ValueError(f"duplicate enrollment id: {enrollment.id}")
            store._enrollments[enrollment.id] = enrollment
        store._merge_audits = [MergeAudit.from_dict(a) for a in data.get("merge_audits", [])]
        return store

    def save_json(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> "CRMStore":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls.from_dict(data)
