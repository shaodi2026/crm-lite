"""Customer value tiering (A/B/C/D) with configurable rules.

A customer matches a tier when BOTH conditions hold:
``total_amount >= min_amount`` and ``deal_count >= min_deals``.
Tiers are evaluated in the order given (highest first); the first
match wins. The last tier should use 0/0 so every customer matches.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import Customer


@dataclass(frozen=True)
class TierRule:
    name: str
    min_amount: float
    min_deals: int


@dataclass
class TierConfig:
    rules: list[TierRule]

    def __post_init__(self) -> None:
        if not self.rules:
            raise ValueError("tier config needs at least one rule")
        names = [r.name for r in self.rules]
        if len(names) != len(set(names)):
            raise ValueError("tier names must be unique")

    @classmethod
    def default(cls) -> "TierConfig":
        return cls(rules=[
            TierRule("A", 100000.0, 5),
            TierRule("B", 30000.0, 3),
            TierRule("C", 5000.0, 1),
            TierRule("D", 0.0, 0),
        ])


def classify(customer: Customer, config: TierConfig | None = None) -> str:
    cfg = config or TierConfig.default()
    for rule in cfg.rules:
        if customer.total_amount >= rule.min_amount and customer.deal_count >= rule.min_deals:
            return rule.name
    # Fallback: last rule name (covers configs without a 0/0 rule).
    return cfg.rules[-1].name


def value_score(customer: Customer) -> float:
    """Simple score: amount weighted by deal frequency."""
    return customer.total_amount * (1.0 + 0.1 * customer.deal_count)


@dataclass
class TierResult:
    counts: dict[str, int]
    amounts: dict[str, float]
    members: dict[str, list[str]]
    total: int

    def format_table(self) -> str:
        lines = ["tier  count  total_amount  share"]
        for name in self.counts:
            share = self.counts[name] / self.total if self.total else 0.0
            lines.append(f"{name:<4}  {self.counts[name]:>5}  {self.amounts[name]:>12.2f}  {share:>5.1%}")
        return "\n".join(lines)


def tier_stats(customers: list[Customer], config: TierConfig | None = None) -> TierResult:
    cfg = config or TierConfig.default()
    counts = {r.name: 0 for r in cfg.rules}
    amounts = {r.name: 0.0 for r in cfg.rules}
    members: dict[str, list[str]] = {r.name: [] for r in cfg.rules}
    for c in customers:
        tier = classify(c, cfg)
        counts[tier] += 1
        amounts[tier] += c.total_amount
        members[tier].append(c.id)
    for name in members:
        members[name].sort()
    return TierResult(counts=counts, amounts=amounts, members=members, total=len(customers))
