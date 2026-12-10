"""Randomized oracle tests for the 2.0 features.

Reference implementations are independent brute-force versions written
from the documented formulas; the library must match them on randomly
generated data with fixed seeds.
"""
import random
import unittest
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher

from crm_lite import (
    CRMStore,
    Customer,
    FollowUp,
    SequencePlan,
    SequenceStep,
    Stage,
    StageTransition,
    find_duplicates,
    health_score,
    pair_score,
    pipeline_report,
    revenue_forecast,
)

TODAY = date(2026, 12, 9)
PIPELINE = [Stage.LEAD, Stage.CONTACT, Stage.OPPORTUNITY, Stage.NEGOTIATION, Stage.WON]
NAMES = ["张伟", "张伟强", "李娜", "王强", "刘洋", "陈静", "赵磊", "周敏", "吴昊", "郑爽"]
COMPANIES = ["云帆贸易", "明州科技", "恒力电子", "启明教育", ""]


def random_customers(rng, n, with_contact=True):
    customers = []
    for i in range(n):
        email = ""
        phone = ""
        if with_contact and rng.random() < 0.5:
            email = f"user{rng.randint(0, n // 3)}@example.com"
        if with_contact and rng.random() < 0.5:
            phone = f"139{rng.randint(0, 99999999):08d}"
        customers.append(Customer(
            id=f"R{i:04d}",
            name=rng.choice(NAMES),
            company=rng.choice(COMPANIES),
            email=email,
            phone=phone,
            stage=rng.choice(list(Stage)),
            total_amount=round(rng.uniform(0, 200000), 2),
            deal_count=rng.randint(0, 8),
            expected_amount=round(rng.uniform(0, 50000), 2) if rng.random() < 0.7 else 0.0,
            owner=rng.choice(["小王", "小李", ""]),
            created_at=date(2026, 1, 1) + timedelta(days=rng.randint(0, 300)),
        ))
    return customers


# --- naive dedupe reference: full O(n^2) scoring + union-find ---

def ref_groups(customers, threshold=0.8):
    parent = {c.id: c.id for c in customers}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i in range(len(customers)):
        for j in range(i + 1, len(customers)):
            s = pair_score(customers[i], customers[j])
            if s.score >= threshold:
                ra, rb = find(s.left_id), find(s.right_id)
                if ra != rb:
                    parent[rb] = ra
    groups = {}
    for cid in parent:
        groups.setdefault(find(cid), []).append(cid)
    return sorted(sorted(ids) for ids in groups.values() if len(ids) >= 2)


def ref_health(customer, followups, today):
    if customer.stage is Stage.LOST:
        return 0.0, "lost"
    mine = [f for f in followups if f.customer_id == customer.id]
    last = max([f.follow_date for f in mine] + [customer.created_at])
    days = max(0, (today - last).days)
    if days <= 7:
        recency = 40.0
    elif days <= 30:
        recency = 30.0
    elif days <= 60:
        recency = 20.0
    elif days <= 90:
        recency = 10.0
    else:
        recency = 0.0
    recent = sum(1 for f in mine if today - timedelta(days=90) <= f.follow_date <= today)
    frequency = min(recent, 6) / 6 * 30.0
    amount = customer.total_amount
    if amount >= 100000:
        value = 30.0
    elif amount >= 30000:
        value = 22.0
    elif amount >= 5000:
        value = 14.0
    elif amount > 0:
        value = 7.0
    else:
        value = 0.0
    score = round(recency + frequency + value, 2)
    if score >= 75:
        grade = "healthy"
    elif score >= 50:
        grade = "watch"
    elif score >= 25:
        grade = "at_risk"
    else:
        grade = "critical"
    return score, grade


def ref_forecast(customers):
    probs = {Stage.LEAD: Decimal("0.05"), Stage.CONTACT: Decimal("0.15"),
             Stage.OPPORTUNITY: Decimal("0.35"), Stage.NEGOTIATION: Decimal("0.65")}
    weighted = Decimal("0")
    realized = Decimal("0")
    missing = 0
    for c in customers:
        if c.stage is Stage.WON:
            realized += Decimal(str(c.total_amount))
        elif c.stage is Stage.LOST:
            continue
        else:
            if c.expected_amount == 0:
                missing += 1
            weighted += Decimal(str(c.expected_amount)) * probs[c.stage]
    return (weighted.quantize(Decimal("0.01")), realized.quantize(Decimal("0.01")), missing)


def ref_pipeline(customers, transitions, today):
    by_cust = {}
    for t in transitions:
        by_cust.setdefault(t.customer_id, []).append(t)
    entered = {s: 0 for s in PIPELINE}
    current_dwell = {s: [] for s in PIPELINE}
    loss = {}
    for c in customers:
        stages = {c.stage}
        for t in by_cust.get(c.id, []):
            stages.add(t.from_stage)
            stages.add(t.to_stage)
        idxs = [PIPELINE.index(s) for s in stages if s in PIPELINE]
        top = max(idxs) if idxs else 0
        for s in PIPELINE[: top + 1]:
            entered[s] += 1
        if c.stage in PIPELINE:
            entries = [t.changed_at for t in by_cust.get(c.id, []) if t.to_stage == c.stage]
            entered_at = max(entries) if entries else c.stage_entered_at
            current_dwell[c.stage].append(max(0, (today - entered_at).days))
        if c.stage is Stage.LOST and not any(t.to_stage is Stage.LOST for t in by_cust.get(c.id, [])):
            loss["unknown"] = loss.get("unknown", 0) + 1
    for t in transitions:
        if t.to_stage is Stage.LOST:
            loss[t.from_stage.value] = loss.get(t.from_stage.value, 0) + 1
    avg_dwell = {s: (sum(v) / len(v) if v else 0.0) for s, v in current_dwell.items()}
    return entered, avg_dwell, loss


class TestOracleV2(unittest.TestCase):
    def test_dedupe_matches_naive(self):
        for seed in (42, 7, 2026):
            rng = random.Random(seed)
            customers = random_customers(rng, 80)
            got = sorted(g.customer_ids for g in find_duplicates(customers))
            self.assertEqual(got, ref_groups(customers), f"seed={seed}")

    def test_health_matches_reference(self):
        for seed in (42, 99):
            rng = random.Random(seed)
            customers = random_customers(rng, 60)
            followups = []
            for i, c in enumerate(customers):
                for k in range(rng.randint(0, 4)):
                    followups.append(FollowUp(
                        id=f"F{i}-{k}", customer_id=c.id,
                        follow_date=TODAY - timedelta(days=rng.randint(-5, 150)),
                        content="跟进"))
            for c in customers:
                got = health_score(c, followups, TODAY)
                exp_score, exp_grade = ref_health(c, followups, TODAY)
                self.assertEqual(got.score, exp_score, f"seed={seed} cust={c.id}")
                self.assertEqual(got.grade, exp_grade, f"seed={seed} cust={c.id}")

    def test_forecast_matches_reference(self):
        for seed in (42, 5, 777):
            rng = random.Random(seed)
            customers = random_customers(rng, 120)
            got = revenue_forecast(customers)
            weighted, realized, missing = ref_forecast(customers)
            self.assertEqual(got.weighted_pipeline, weighted, f"seed={seed}")
            self.assertEqual(got.realized_won, realized, f"seed={seed}")
            self.assertEqual(got.missing_expected, missing, f"seed={seed}")
            self.assertEqual(got.projected_total, weighted + realized, f"seed={seed}")

    def test_pipeline_matches_reference(self):
        for seed in (42, 13):
            rng = random.Random(seed)
            store = CRMStore()
            customers = []
            for i in range(50):
                c = Customer(id=f"C{i:03d}", name=f"客户{i}", stage=Stage.LEAD,
                             created_at=date(2026, 10, 1) + timedelta(days=rng.randint(0, 20)))
                store.add_customer(c)
                customers.append(c)
                at = c.created_at
                for _ in range(rng.randint(0, 4)):
                    cur = store.get_customer(c.id).stage
                    if cur in (Stage.WON, Stage.LOST):
                        break
                    nxt = rng.choice(PIPELINE + [Stage.LOST])
                    if nxt == cur:
                        continue
                    at = at + timedelta(days=rng.randint(1, 10))
                    store.change_stage(c.id, nxt, at=at)
            transitions = store.list_transitions()
            got = pipeline_report(store.list_customers(), transitions, TODAY)
            entered, avg_dwell, loss = ref_pipeline(store.list_customers(), transitions, TODAY)
            for flow in got.stages:
                self.assertEqual(flow.entered, entered[flow.stage], f"seed={seed} stage={flow.stage}")
                self.assertAlmostEqual(flow.current_avg_dwell, avg_dwell[flow.stage], places=9)
            self.assertEqual(got.loss_points, loss, f"seed={seed}")
            # transition matrix totals equal the number of transitions
            self.assertEqual(sum(got.transition_matrix.values()), len(transitions))

    def test_sequence_due_queue_matches_naive(self):
        rng = random.Random(42)
        store = CRMStore()
        store.add_plan(SequencePlan(id="P1", name="跟进", steps=[
            SequenceStep(0, "wechat", "致电{name}"),
            SequenceStep(2, "phone", "回访{name}"),
            SequenceStep(5, "email", "邮件{name}"),
        ]))
        expected = []
        for i in range(30):
            c = Customer(id=f"C{i:02d}", name=f"客户{i}", created_at=date(2026, 12, 1))
            store.add_customer(c)
            start = date(2026, 12, 1) + timedelta(days=rng.randint(0, 6))
            e = store.enroll(c.id, "P1", started_at=start)
            done = rng.randint(0, 2)
            for k in range(done):
                store.complete_step(e.id, at=start + timedelta(days=[0, 2, 5][k]))
            offsets = [0, 2, 5]
            due = start + timedelta(days=offsets[done])
            if due <= TODAY:
                expected.append((due, c.id, done))
        got = [(d.due_date, d.customer_id, d.step_index) for d in store.due_sequence_steps(TODAY)]
        self.assertEqual(got, sorted(expected))

    def test_pair_score_symmetry_and_bounds(self):
        rng = random.Random(2026)
        customers = random_customers(rng, 40)
        for i in range(len(customers)):
            for j in range(i + 1, len(customers)):
                s1 = pair_score(customers[i], customers[j])
                s2 = pair_score(customers[j], customers[i])
                self.assertEqual(s1.score, s2.score)
                self.assertTrue(0.0 <= s1.score <= 1.0)
                self.assertLess(s1.left_id, s1.right_id)


if __name__ == "__main__":
    unittest.main()
