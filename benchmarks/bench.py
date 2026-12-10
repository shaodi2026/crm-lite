"""crm-lite benchmarks on synthetic data.

Run: PYTHONPATH=src python3 benchmarks/bench.py

Each measurement is the best of 3 runs with time.perf_counter on the
local machine. Data is generated with a fixed seed, so reruns measure
the same workload; absolute numbers vary by machine.
"""
from __future__ import annotations

import random
import time
from datetime import date, timedelta

from crm_lite import (
    CRMStore,
    Customer,
    FollowUp,
    Stage,
    find_duplicates,
    generate_reminders,
    health_report,
    import_csv,
    pipeline_report,
    reminders_to_ics,
    revenue_forecast,
)

TODAY = date(2026, 12, 9)
STAGES = list(Stage)


def best_of_3(fn):
    best = None
    for _ in range(3):
        start = time.perf_counter()
        result = fn()
        elapsed = time.perf_counter() - start
        best = elapsed if best is None else min(best, elapsed)
    return best, result


def synthetic_customers(rng: random.Random, n: int) -> list[Customer]:
    customers = []
    for i in range(n):
        customers.append(Customer(
            id=f"C{i:05d}",
            name=f"客户{i % 997}",
            company=f"公司{i % 331}",
            email=f"user{i % (n // 2)}@example.com" if i % 3 else "",
            phone=f"139{i:08d}" if i % 4 else "",
            tags={f"标签{i % 17}"},
            stage=rng.choice(STAGES),
            total_amount=round(rng.uniform(0, 200000), 2),
            deal_count=rng.randint(0, 8),
            expected_amount=round(rng.uniform(0, 50000), 2),
            owner=f"销售{i % 9}",
            created_at=date(2026, 1, 1) + timedelta(days=rng.randint(0, 300)),
        ))
    return customers


def main() -> None:
    rng = random.Random(42)
    print("crm-lite benchmarks (synthetic data, best of 3, local machine)")
    print(f"{'workload':<46} {'time':>10}  result")

    # CSV import of 5,000 rows
    customers5k = synthetic_customers(rng, 5000)
    from crm_lite import export_csv

    csv_text = export_csv(customers5k)
    elapsed, (imported, errors) = best_of_3(lambda: import_csv(csv_text))
    print(f"{'import_csv: 5,000 rows':<46} {elapsed * 1000:>8.1f}ms  imported={len(imported)} errors={len(errors)}")

    # dedupe on 2,000 customers
    customers2k = customers5k[:2000]
    elapsed, groups = best_of_3(lambda: find_duplicates(customers2k))
    print(f"{'find_duplicates: 2,000 customers':<46} {elapsed * 1000:>8.1f}ms  groups={len(groups)}")

    # store with stage history for pipeline analytics
    store = CRMStore()
    for c in customers5k:
        store.add_customer(Customer(
            id=c.id, name=c.name, stage=Stage.LEAD, created_at=c.created_at,
            total_amount=c.total_amount, deal_count=c.deal_count,
            expected_amount=c.expected_amount, owner=c.owner))
    for c in customers5k:
        at = c.created_at
        for target in (Stage.CONTACT, Stage.OPPORTUNITY):
            if rng.random() < 0.6:
                at = at + timedelta(days=rng.randint(1, 9))
                store.change_stage(c.id, target, at=at)
    transitions = store.list_transitions()
    elapsed, report = best_of_3(
        lambda: pipeline_report(store.list_customers(), transitions, TODAY))
    print(f"{'pipeline_report: 5,000 customers + history':<46} {elapsed * 1000:>8.1f}ms  transitions={len(transitions)} bottleneck={report.bottleneck.value if report.bottleneck else 'none'}")

    elapsed, forecast = best_of_3(lambda: revenue_forecast(store.list_customers()))
    print(f"{'revenue_forecast: 5,000 customers':<46} {elapsed * 1000:>8.1f}ms  weighted={forecast.weighted_pipeline}")

    followups = []
    for i, c in enumerate(customers5k):
        for k in range(rng.randint(0, 3)):
            followups.append(FollowUp(
                id=f"F{i}-{k}", customer_id=c.id,
                follow_date=TODAY - timedelta(days=rng.randint(0, 90)),
                content="跟进", next_date=TODAY + timedelta(days=rng.randint(-10, 10))))
    elapsed, health = best_of_3(lambda: health_report(customers5k, followups, TODAY))
    print(f"{'health_report: 5,000 customers':<46} {elapsed * 1000:>8.1f}ms  grades={health.grade_counts}")

    elapsed, reminders = best_of_3(lambda: generate_reminders(customers5k, followups, TODAY))
    print(f"{'generate_reminders: 5,000 customers':<46} {elapsed * 1000:>8.1f}ms  reminders={len(reminders)}")

    elapsed, ics = best_of_3(lambda: reminders_to_ics(reminders))
    print(f"{'reminders_to_ics: all reminders':<46} {elapsed * 1000:>8.1f}ms  bytes={len(ics.encode('utf-8'))}")


if __name__ == "__main__":
    main()
