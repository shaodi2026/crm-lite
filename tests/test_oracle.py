"""Randomized oracle tests.

The reference implementations below are written independently
(brute-force loops over plain dicts) and compared against the
library on randomly generated data with fixed seeds.
"""
import random
import unittest
from datetime import date, timedelta

from crm_lite import Customer, FollowUp, Stage, classify, funnel_stats, generate_reminders, tier_stats

STAGES = list(Stage)


def random_customers(rng, n):
    customers = []
    for i in range(n):
        customers.append(Customer(
            id=f"R{i:04d}",
            name=f"随机客户{i}",
            stage=rng.choice(STAGES),
            total_amount=round(rng.uniform(0, 300000), 2),
            deal_count=rng.randint(0, 12),
            tags=set(rng.sample(["华东", "华南", "老客户", "重点"], rng.randint(0, 2))),
            created_at=date(2026, 1, 1) + timedelta(days=rng.randint(0, 300)),
        ))
    return customers


# --- independent brute-force references ---

def ref_funnel(customers):
    total = len(customers)
    counts = {}
    for s in STAGES:
        counts[s] = sum(1 for c in customers if c.stage is s)
    pipeline = [Stage.LEAD, Stage.CONTACT, Stage.OPPORTUNITY, Stage.NEGOTIATION, Stage.WON]
    reached = {}
    for s in pipeline:
        if s is Stage.LEAD:
            reached[s] = total
        else:
            idx = pipeline.index(s)
            later = pipeline[idx:]
            reached[s] = sum(1 for c in customers if c.stage in later)
    conversion = {Stage.LEAD: 1.0 if total else 0.0}
    for i in range(1, len(pipeline)):
        prev, cur = pipeline[i - 1], pipeline[i]
        conversion[cur] = reached[cur] / reached[prev] if reached[prev] else 0.0
    return counts, reached, conversion


def ref_tier(amount, deals):
    # default rules re-derived as nested ifs
    if amount >= 100000 and deals >= 5:
        return "A"
    if amount >= 30000 and deals >= 3:
        return "B"
    if amount >= 5000 and deals >= 1:
        return "C"
    return "D"


def ref_reminders(customers, followups, today, upcoming=7, stale=30):
    out = []
    names = {c.id: c.name for c in customers}
    for f in followups:
        if f.done or f.next_date is None or f.customer_id not in names:
            continue
        d = (f.next_date - today).days
        if d < 0:
            out.append(("overdue", f.customer_id))
        elif d == 0:
            out.append(("due", f.customer_id))
        elif d <= upcoming:
            out.append(("upcoming", f.customer_id))
    reminded = {cid for _, cid in out}
    for c in customers:
        if c.id in reminded:
            continue
        if c.stage is Stage.LOST:
            continue
        dates = [f.follow_date for f in followups if f.customer_id == c.id]
        ref = max(dates) if dates else c.created_at
        if (today - ref).days > stale:
            out.append(("stale", c.id))
    return sorted(out)


class TestOracle(unittest.TestCase):
    def test_funnel_matches_reference(self):
        for seed in (42, 7, 2026):
            rng = random.Random(seed)
            customers = random_customers(rng, 200)
            result = funnel_stats(customers)
            counts, reached, conversion = ref_funnel(customers)
            self.assertEqual(result.counts, counts, f"seed={seed}")
            self.assertEqual(result.reached, reached, f"seed={seed}")
            for stage in conversion:
                self.assertAlmostEqual(result.conversion[stage], conversion[stage], places=12, msg=f"seed={seed} stage={stage}")
            self.assertAlmostEqual(result.won_rate, counts[Stage.WON] / 200)
            self.assertAlmostEqual(result.lost_rate, counts[Stage.LOST] / 200)

    def test_tiers_match_reference(self):
        for seed in (42, 99, 1234):
            rng = random.Random(seed)
            customers = random_customers(rng, 300)
            for c in customers:
                self.assertEqual(classify(c), ref_tier(c.total_amount, c.deal_count))
            stats = tier_stats(customers)
            ref_counts = {"A": 0, "B": 0, "C": 0, "D": 0}
            ref_amounts = {"A": 0.0, "B": 0.0, "C": 0.0, "D": 0.0}
            for c in customers:
                t = ref_tier(c.total_amount, c.deal_count)
                ref_counts[t] += 1
                ref_amounts[t] += c.total_amount
            self.assertEqual(stats.counts, ref_counts, f"seed={seed}")
            for t in ref_amounts:
                self.assertAlmostEqual(stats.amounts[t], ref_amounts[t], places=6)

    def test_reminders_match_reference(self):
        today = date(2026, 12, 9)
        for seed in (42, 5, 777):
            rng = random.Random(seed)
            customers = random_customers(rng, 60)
            followups = []
            for i, c in enumerate(customers):
                if rng.random() < 0.6:
                    followups.append(FollowUp(
                        id=f"F{i}",
                        customer_id=c.id,
                        follow_date=today - timedelta(days=rng.randint(0, 60)),
                        content="跟进",
                        next_date=today + timedelta(days=rng.randint(-15, 20)) if rng.random() < 0.8 else None,
                        done=rng.random() < 0.2,
                    ))
            got = sorted((r.kind, r.customer_id) for r in generate_reminders(customers, followups, today))
            expected = ref_reminders(customers, followups, today)
            self.assertEqual(got, expected, f"seed={seed}")

    def test_empty_and_single(self):
        rng = random.Random(42)
        self.assertEqual(funnel_stats([]).total, 0)
        one = random_customers(rng, 1)
        counts, _, _ = ref_funnel(one)
        self.assertEqual(funnel_stats(one).counts, counts)


if __name__ == "__main__":
    unittest.main()
