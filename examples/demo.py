"""crm-lite demo: customers, tags, follow-ups, funnel, tiers, reminders, CSV.

Run: PYTHONPATH=src python3 examples/demo.py
"""
from datetime import date

from crm_lite import (
    CRMStore,
    Customer,
    FollowUp,
    Stage,
    export_csv,
    format_reminders,
    funnel_stats,
    generate_reminders,
    import_csv,
    tier_stats,
)

TODAY = date(2026, 12, 9)


def build_store() -> CRMStore:
    store = CRMStore()
    rows = [
        ("C001", "张伟", "杭州云帆贸易", Stage.WON, 150000.0, 6, {"老客户", "华东"}, date(2026, 6, 1)),
        ("C002", "李娜", "上海明州科技", Stage.WON, 42000.0, 3, {"华东"}, date(2026, 7, 15)),
        ("C003", "王强", "深圳恒力电子", Stage.NEGOTIATION, 8000.0, 1, {"华南", "重点跟进"}, date(2026, 11, 2)),
        ("C004", "刘洋", "北京启明教育", Stage.OPPORTUNITY, 0.0, 0, {"华北"}, date(2026, 11, 20)),
        ("C005", "陈静", "成都锦官食品", Stage.CONTACT, 0.0, 0, {"西南"}, date(2026, 12, 1)),
        ("C006", "赵磊", "武汉江城物流", Stage.LEAD, 0.0, 0, {"华中", "展会线索"}, date(2026, 12, 5)),
        ("C007", "周敏", "广州南粤服饰", Stage.LEAD, 0.0, 0, {"华南", "展会线索"}, date(2026, 12, 6)),
        ("C008", "吴昊", "南京金陵医药", Stage.LOST, 0.0, 0, {"华东"}, date(2026, 9, 10)),
        ("C009", "郑爽", "西安长安软件", Stage.WON, 6500.0, 2, {"西北", "老客户"}, date(2026, 8, 3)),
        ("C010", "孙丽", "天津海河机械", Stage.CONTACT, 0.0, 0, {"华北", "重点跟进"}, date(2026, 10, 18)),
    ]
    for cid, name, company, stage, amount, deals, tags, created in rows:
        store.add_customer(Customer(
            id=cid, name=name, company=company, stage=stage,
            total_amount=amount, deal_count=deals, tags=set(tags), created_at=created,
        ))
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

    print()
    print("=== CSV export (first 3 lines) ===")
    csv_text = export_csv(store.list_customers())
    for line in csv_text.splitlines()[:3]:
        print(line)

    print()
    print("=== CSV import with a bad row ===")
    bad_csv = (
        "id,name,company,email,phone,tags,stage,total_amount,deal_count,created_at,notes\n"
        "C101,新客户甲,测试公司,,,新线索,lead,0,0,2026-12-09,\n"
        "C102,坏行客户,测试公司,,,新线索,unknown_stage,abc,1,2026-12-09,\n"
        "C103,新客户乙,测试公司,,,新线索,contact,1200,1,2026-12-09,\n"
    )
    imported, errors = import_csv(bad_csv)
    print(f"imported: {[c.id for c in imported]}")
    for err in errors:
        print(f"error: {err}")


if __name__ == "__main__":
    main()
