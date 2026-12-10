"""Duplicate detection and audited merging.

Scoring rules (documented, deterministic):

- same normalized email (non-empty) -> score 1.0, reason ``email``;
- same normalized phone (at least 7 digits) -> score 0.95, reason ``phone``;
- name similarity >= 0.99 and company similarity >= 0.99 (both
  companies non-empty) -> 0.90, reasons ``name`` + ``company``;
- name similarity >= 0.90 and company similarity >= 0.80 -> 0.85;
- name similarity >= 0.95 alone -> 0.80, reason ``name``;
- otherwise score = 0.5 * name_sim + 0.3 * company_sim (always < 0.80
  when the rules above do not fire, so it never crosses the default
  threshold on its own).

Similarity is ``difflib.SequenceMatcher`` ratio over normalized text;
a containment bonus raises similarity to at least 0.9 when one
normalized string (length >= 2) contains the other.

``find_duplicates`` generates candidate pairs from buckets (email,
phone, name bigrams, company+first-name-character) instead of the
full O(n^2) cross product, then scores only those candidates. Every
pair that can reach the default threshold shares a bucket key: exact
email/phone pairs share their key, and name similarity >= 0.90 implies
a shared name bigram for names of length >= 3 (length-2 names at
>= 0.90 similarity are identical and share their single bigram).

Merging is explicit and audited: :func:`merge_pair` returns the merged
customer plus a :class:`MergeAudit` listing which fields came from the
dropped record and which conflicting values were discarded. Nothing is
merged silently.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher

from .models import PIPELINE, Customer, Stage

_PUNCT_RE = re.compile(r"[\s\-_·•,，.。;；:：/\\|()（）\[\]【】'\"`~!！?？]+")
_COMPANY_SUFFIXES = (
    "有限责任公司", "股份有限公司", "有限公司", "集团公司", "集团",
    "公司", "co.,ltd", "co.ltd", "ltd", "inc", "llc", "corp",
)
#: Buckets up to this size are paired exhaustively; larger buckets use
#: a sorted-neighbor window (see _candidate_pairs).
_BUCKET_PAIR_LIMIT = 128
_BUCKET_WINDOW = 16


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("0086") and len(digits) > 11:
        digits = digits[4:]
    elif digits.startswith("86") and len(digits) == 13:
        digits = digits[2:]
    return digits


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKC", name or "").lower()
    return _PUNCT_RE.sub("", text)


def normalize_company(company: str) -> str:
    text = normalize_name(company)
    for suffix in _COMPANY_SUFFIXES:
        if text.endswith(suffix) and len(text) > len(suffix):
            text = text[: -len(suffix)]
            break
    return text


def _similarity(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ratio = SequenceMatcher(None, a, b).ratio()
    if min(len(a), len(b)) >= 2 and (a in b or b in a):
        ratio = max(ratio, 0.9)
    return ratio


@dataclass
class PairScore:
    left_id: str
    right_id: str
    score: float
    reasons: list[str] = field(default_factory=list)


def _normalized_fields(c: Customer) -> tuple[str, str, str, str]:
    return (
        normalize_email(c.email),
        normalize_phone(c.phone),
        normalize_name(c.name),
        normalize_company(c.company),
    )


def pair_score(a: Customer, b: Customer) -> PairScore:
    """Score one pair. IDs in the result are ordered (left < right)."""
    left, right = (a, b) if a.id < b.id else (b, a)
    return _pair_score_norms(left.id, right.id, _normalized_fields(a), _normalized_fields(b))


def _pair_score_norms(
    left_id: str,
    right_id: str,
    fa: tuple[str, str, str, str],
    fb: tuple[str, str, str, str],
) -> PairScore:
    email_a, phone_a, name_a, company_a = fa
    email_b, phone_b, name_b, company_b = fb
    if email_a and email_a == email_b:
        return PairScore(left_id, right_id, 1.0, ["email"])
    if phone_a and phone_a == phone_b and len(phone_a) >= 7:
        return PairScore(left_id, right_id, 0.95, ["phone"])
    name_sim = _similarity(name_a, name_b)
    company_sim = _similarity(company_a, company_b)
    both_companies = bool(company_a) and bool(company_b)
    if both_companies and name_sim >= 0.99 and company_sim >= 0.99:
        return PairScore(left_id, right_id, 0.90, ["name", "company"])
    if both_companies and name_sim >= 0.90 and company_sim >= 0.80:
        return PairScore(left_id, right_id, 0.85, ["name", "company"])
    if name_sim >= 0.95:
        return PairScore(left_id, right_id, 0.80, ["name"])
    score = round(0.5 * name_sim + 0.3 * company_sim, 4)
    reasons = []
    if name_sim >= 0.7:
        reasons.append("name~")
    if company_sim >= 0.7:
        reasons.append("company~")
    return PairScore(left_id, right_id, score, reasons)


def _can_reach_threshold(fa: tuple[str, str, str, str], fb: tuple[str, str, str, str]) -> bool:
    """Cheap necessary condition for score >= 0.80 (default threshold).

    Without an email/phone match, reaching 0.80 needs name similarity
    >= 0.90; ``quick_ratio`` is an upper bound on the exact ratio, and
    the containment bonus is checked directly."""
    email_a, phone_a, name_a, _ = fa
    email_b, phone_b, name_b, _ = fb
    if email_a and email_a == email_b:
        return True
    if phone_a and phone_a == phone_b and len(phone_a) >= 7:
        return True
    if not name_a or not name_b:
        return False
    if min(len(name_a), len(name_b)) >= 2 and (name_a in name_b or name_b in name_a):
        return True
    return SequenceMatcher(None, name_a, name_b).quick_ratio() >= 0.90


@dataclass
class DuplicateGroup:
    customer_ids: list[str]
    pairs: list[PairScore]

    @property
    def max_score(self) -> float:
        return max((p.score for p in self.pairs), default=0.0)


def _candidate_pairs(customers: list[Customer]) -> set[tuple[str, str]]:
    buckets: dict[str, list[str]] = {}

    def add(key: str, cid: str) -> None:
        if key:
            buckets.setdefault(key, []).append(cid)

    for c in customers:
        add("e:" + normalize_email(c.email), c.id)
        phone = normalize_phone(c.phone)
        if len(phone) >= 7:
            add("p:" + phone, c.id)
        name = normalize_name(c.name)
        if len(name) == 1:
            add("n:" + name, c.id)
        for i in range(len(name) - 1):
            add("b:" + name[i : i + 2], c.id)
        company = normalize_company(c.company)
        if company and name:
            add(f"c:{company}:{name[0]}", c.id)
    pairs: set[tuple[str, str]] = set()
    name_by_id = {c.id: normalize_name(c.name) for c in customers}
    for ids in buckets.values():
        if len(ids) < 2:
            continue
        uniq = sorted(set(ids))
        if len(uniq) <= _BUCKET_PAIR_LIMIT:
            for i in range(len(uniq)):
                for j in range(i + 1, len(uniq)):
                    pairs.add((uniq[i], uniq[j]))
        else:
            # Degenerate bucket (e.g. every name shares one bigram):
            # pair sorted-by-name neighbors within a window instead of
            # the quadratic cross product. High-similarity names sort
            # next to each other, so the window keeps the pairs that
            # can reach the threshold while bounding the work.
            ordered = sorted(uniq, key=lambda cid: (name_by_id[cid], cid))
            for i, left in enumerate(ordered):
                for right in ordered[i + 1 : i + 1 + _BUCKET_WINDOW]:
                    pairs.add((min(left, right), max(left, right)))
    return pairs


def find_duplicates(customers: list[Customer], threshold: float = 0.80) -> list[DuplicateGroup]:
    """Group likely-duplicate customers (union-find over scored pairs)."""
    if not 0.0 < threshold <= 1.0:
        raise ValueError("threshold must be in (0, 1]")
    by_id = {c.id: c for c in customers}
    if len(by_id) != len(customers):
        raise ValueError("customer ids must be unique")
    norms = {c.id: _normalized_fields(c) for c in customers}
    hits: list[PairScore] = []
    for left_id, right_id in _candidate_pairs(customers):
        fa, fb = norms[left_id], norms[right_id]
        if threshold >= 0.80 and not _can_reach_threshold(fa, fb):
            continue
        scored = _pair_score_norms(left_id, right_id, fa, fb)
        if scored.score >= threshold:
            hits.append(scored)
    parent: dict[str, str] = {c.id: c.id for c in customers}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for hit in hits:
        ra, rb = find(hit.left_id), find(hit.right_id)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    groups: dict[str, list[str]] = {}
    for cid in parent:
        groups.setdefault(find(cid), []).append(cid)
    result: list[DuplicateGroup] = []
    for ids in groups.values():
        if len(ids) < 2:
            continue
        ids.sort()
        id_set = set(ids)
        pairs = sorted(
            (h for h in hits if h.left_id in id_set and h.right_id in id_set),
            key=lambda p: (p.left_id, p.right_id),
        )
        result.append(DuplicateGroup(customer_ids=ids, pairs=pairs))
    result.sort(key=lambda g: g.customer_ids[0])
    return result


@dataclass
class MergeAudit:
    keep_id: str
    drop_id: str
    at: date
    amount_policy: str
    fields_from_drop: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    followups_moved: int = 0
    transitions_moved: int = 0
    activities_moved: int = 0

    def to_dict(self) -> dict:
        return {
            "keep_id": self.keep_id,
            "drop_id": self.drop_id,
            "at": self.at.isoformat(),
            "amount_policy": self.amount_policy,
            "fields_from_drop": list(self.fields_from_drop),
            "conflicts": list(self.conflicts),
            "followups_moved": self.followups_moved,
            "transitions_moved": self.transitions_moved,
            "activities_moved": self.activities_moved,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "MergeAudit":
        return cls(
            keep_id=str(data["keep_id"]),
            drop_id=str(data["drop_id"]),
            at=date.fromisoformat(str(data["at"])),
            amount_policy=str(data.get("amount_policy", "max")),
            fields_from_drop=[str(x) for x in data.get("fields_from_drop", [])],
            conflicts=[str(x) for x in data.get("conflicts", [])],
            followups_moved=int(data.get("followups_moved", 0)),
            transitions_moved=int(data.get("transitions_moved", 0)),
            activities_moved=int(data.get("activities_moved", 0)),
        )


def _stage_rank(stage: Stage) -> int:
    return PIPELINE.index(stage) if stage in PIPELINE else -1


def merge_pair(
    keep: Customer,
    drop: Customer,
    *,
    amount_policy: str = "max",
    at: date | None = None,
) -> tuple[Customer, MergeAudit]:
    """Merge ``drop`` into ``keep`` and return (merged, audit).

    Field rules: non-empty keep values win; empty keep fields are
    filled from drop (recorded in the audit); differing non-empty
    values are recorded as conflicts and the keep value wins. Tags are
    unioned. The further-along pipeline stage wins (an active stage
    beats lost). ``amount_policy="max"`` (default) takes the larger
    total/deal count, for records that describe the same money twice;
    ``"sum"`` adds them, for records that describe separate money.
    ``created_at`` becomes the earlier of the two.
    """
    if keep is drop:
        raise ValueError("cannot merge a customer with itself")
    # Two distinct records sharing an id (e.g. duplicate CSV rows) may
    # be merged; CRMStore.merge_customers guards the keep==drop case.
    if amount_policy not in ("max", "sum"):
        raise ValueError("amount_policy must be 'max' or 'sum'")
    audit = MergeAudit(keep_id=keep.id, drop_id=drop.id, at=at or date.today(), amount_policy=amount_policy)

    def pick(field_name: str, keep_value: str, drop_value: str) -> str:
        if keep_value and drop_value and keep_value != drop_value:
            audit.conflicts.append(f"{field_name}: kept {keep_value!r}, dropped {drop_value!r}")
            return keep_value
        if not keep_value and drop_value:
            audit.fields_from_drop.append(field_name)
            return drop_value
        return keep_value

    name = pick("name", keep.name, drop.name)
    company = pick("company", keep.company, drop.company)
    email = pick("email", keep.email, drop.email)
    phone = pick("phone", keep.phone, drop.phone)
    owner = pick("owner", keep.owner, drop.owner)
    notes = keep.notes
    if drop.notes and drop.notes != keep.notes:
        notes = (keep.notes + "\n" + drop.notes).strip() if keep.notes else drop.notes
        audit.fields_from_drop.append("notes")

    if _stage_rank(drop.stage) > _stage_rank(keep.stage):
        stage = drop.stage
        stage_entered = drop.stage_entered_at
        audit.fields_from_drop.append("stage")
    else:
        stage = keep.stage
        stage_entered = keep.stage_entered_at
    if keep.stage != drop.stage and _stage_rank(drop.stage) <= _stage_rank(keep.stage):
        audit.conflicts.append(f"stage: kept {keep.stage.value!r}, dropped {drop.stage.value!r}")

    if amount_policy == "sum":
        total_amount = keep.total_amount + drop.total_amount
        deal_count = keep.deal_count + drop.deal_count
    else:
        total_amount = max(keep.total_amount, drop.total_amount)
        deal_count = max(keep.deal_count, drop.deal_count)
        if drop.total_amount > keep.total_amount:
            audit.fields_from_drop.append("total_amount")
        if drop.deal_count > keep.deal_count:
            audit.fields_from_drop.append("deal_count")
    expected_amount = max(keep.expected_amount, drop.expected_amount)
    if drop.expected_amount > keep.expected_amount:
        audit.fields_from_drop.append("expected_amount")

    merged = Customer(
        id=keep.id,
        name=name,
        company=company,
        email=email,
        phone=phone,
        tags=set(keep.tags) | set(drop.tags),
        stage=stage,
        total_amount=total_amount,
        deal_count=deal_count,
        created_at=min(keep.created_at, drop.created_at),
        notes=notes,
        owner=owner,
        expected_amount=expected_amount,
        stage_entered_at=stage_entered,
    )
    return merged, audit
