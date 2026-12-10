"""crm-lite demo: customers, tags, follow-ups, funnel, tiers, reminders,
CSV, stage history, pipeline analytics, forecast, health, dedupe,
sequences, and segment export.

Run: PYTHONPATH=src python3 examples/demo.py
"""
from datetime import date

from crm_lite import (
    CRMStore,
    Customer,
    FollowUp,
    SequencePlan,
    SequenceStep,
    Stage,
    export_csv,
    export_segment,
    find_duplicates,
    format_due_steps,
    format_reminders,
    funnel_stats,
    generate_reminders,
    health_report,
    import_csv,
    pipeline_report,
    reminders_to_ics,
    revenue_forecast,
    tier_stats,
)

TODAY = date(2026, 12, 9)


def build_store() -> CRMStore:
    store = CRMStore()
    rows = [
        ("C001", "张伟", "杭州云帆贸易", Stage.WON, 150000.0, 6, {"老客户", "华东"}, date(2026, 6, 1), "小王", 0.0),
        ("C002", "李娜", "上海明州科技", Stage.WON, 42000.0, 3, {"华东"}, date(2026, 7, 15), "小王", 0.0),
        ("C003", "王强", "深圳恒力电子", Stage.OPPORTUNITY, 8000.0, 1, {"华南", "重点跟进"}, date(2026, 11, 2), "小李", 60000.0),
        ("C004", "刘洋", "北京启明教育", Stage.OPPORTUNITY, 0.0, 0, {"华北"}, date(2026, 11, 20), "小李", 30000.0),
        ("C005", "陈静", "成都锦官食品", Stage.LEAD, 0.0, 0, {"西南"}, date(2026, 12, 1), "小王", 12000.0),
        ("C006", "赵磊", "武汉江城物流", Stage.LEAD, 0.0, 0, {"华中", "展会线索"}, date(2026, 12, 5), "小李", 0.0),
        ("C007", "周敏", "广州南粤服饰", Stage.LEAD, 0.0, 0, {"华南", "展会线索"}, date(2026, 12, 6), "", 8000.0),
        ("C008", "吴昊", "南京金陵医药", Stage.LOST, 0.0, 0, {"华东"}, date(2026, 9, 10), "小王", 0.0),
        ("C009", "郑爽", "西安长安软件", Stage.WON, 6500.0, 2, {"西北", "老客户"}, date(2026, 8, 3), "小李", 0.0),
        ("C010", "孙丽", "天津海河机械", Stage.CONTACT, 0.0, 0, {"华北", "重点跟进"}, date(2026, 10, 18), "小王", 45000.0),
    ]
    for cid, name, company, stage, amount, deals, tags, created, owner, expected in rows:
        store.add_customer(Customer(
            id=cid, name=name, company=company, stage=stage,
            total_amount=amount, deal_count=deals, tags=set(tags), created_at=created,
            owner=owner, expected_amount=expected,
        ))
    # Recorded stage history: final stages match the funnel below.
    store.change_stage("C003", Stage.NEGOTIATION, at=date(2026, 12, 4), note="客户在走内部审批")
    store.change_stage("C005", Stage.CONTACT, at=date(2026, 12, 3), note="电话已接通")
    store.add_followup(FollowUp("F001", "C003", date(2026, 12, 5), "已发报价单，客户在走内部审批", next_date=date(2026, 12, 9)))
    store.add_followup(FollowUp("F002", "C004", date(2026, 12, 2), "演示了产品，约定下周二回访", next_date=date(2026, 12, 8)))
    store.add_followup(FollowUp("F003", "C006", date(2026, 12, 6), "展会扫码加微信，已发公司介绍", next_date=date(2026, 12, 13)))
    store.add_followup(FollowUp("F004", "C001", date(2026, 11, 28), "回访确认续约意向", next_date=date(2026, 12, 20)))
    return store


def main() -> None:
    store = build_store()

    print("=== customers by tag ===")
    for c in store.filter_by_tags(["华东"]):
        print(f"{c.id} {c.name} {c.company} [{c.stage.value}]")
    print("tag counts:", store.tag_counts())

    print()
    print("=== funnel ===")
    print(funnel_stats(store.list_customers()).format_table())

    print()
    print("=== tiers ===")
    tiers = tier_stats(store.list_customers())
    print(tiers.format_table())
    print("A tier members:", tiers.members["A"])

    print()
    print("=== reminders (today=2026-12-09) ===")
    reminders = generate_reminders(store.list_customers(), store.list_followups(), TODAY)
    print(format_reminders(reminders))
    ics = reminders_to_ics(reminders)
    print(f"ICS export: {ics.count('BEGIN:VEVENT')} events, {len(ics.encode('utf-8'))} bytes")

    print()
    print("=== pipeline flow (stage history) ===")
    print(pipeline_report(store.list_customers(), store.list_transitions(), TODAY).format_table())

    print()
    print("=== revenue forecast (estimate) ===")
    print(revenue_forecast(store.list_customers()).format_table())

    print()
    print("=== customer health (most at-risk first) ===")
    health = health_report(store.list_customers(), store.list_followups(), TODAY)
    for score in health.scores[:3]:
        print(f"{score.customer_id} {score.customer_name} score={score.score:.1f} grade={score.grade} "
              f"days_since_contact={score.days_since_contact}")
    print("grade counts:", health.grade_counts)

    print()
    print("=== timeline: C003 ===")
    print(store.format_timeline("C003"))

    print()
    print("=== duplicate check ===")
    store.add_customer(Customer(id="C011", name="王强", company="深圳恒力电子", stage=Stage.LEAD,
                                created_at=date(2026, 12, 8), tags={"展会线索"}))
    for group in find_duplicates(store.list_customers()):
        print(f"likely duplicates: {group.customer_ids} (max score {group.max_score:.2f})")
    audit = store.merge_customers("C003", "C011", at=TODAY)
    print(f"merged C011 into C003: tags now {sorted(store.get_customer('C003').tags)}, "
          f"conflicts={len(audit.conflicts)}")

    print()
    print("=== follow-up sequence ===")
    store.add_plan(SequencePlan(id="P1", name="展会线索跟进", steps=[
        SequenceStep(0, "wechat", "你好{name}，我是{owner}，把{company}的资料发你了"),
        SequenceStep(3, "phone", "电话回访{name}，确认是否收到资料"),
        SequenceStep(7, "email", "邮件跟进{name}，附上报价单"),
    ]))
    store.enroll("C006", "P1", started_at=date(2026, 12, 6))
    print(format_due_steps(store.due_sequence_steps(TODAY)))

    print()
    print("=== segment export: 华东 + won ===")
    segment = export_segment(store.list_customers(), tags=["华东"], stages=[Stage.WON])
    for line in segment.splitlines():
        print(line)

    print()
    print("=== CSV export (first 3 lines) ===")
    csv_text = export_csv(store.list_customers())
    for line in csv_text.splitlines()[:3]:
        print(line)

    print()
    print("=== CSV import with a bad row ===")
    bad_csv = (
        "客户编号,姓名,公司,标签,阶段,成交金额,成交次数,创建日期\n"
        "C101,新客户甲,测试公司,新线索,lead,0,0,2026-12-09\n"
        "C102,坏行客户,测试公司,新线索,unknown_stage,abc,1,2026-12-09\n"
        "C103,新客户乙,测试公司,新线索,contact,1200,1,2026-12-09\n"
    )
    imported, errors = import_csv(bad_csv)
    print(f"imported: {[c.id for c in imported]}")
    for err in errors:
        print(f"error: {err}")


if __name__ == "__main__":
    main()
