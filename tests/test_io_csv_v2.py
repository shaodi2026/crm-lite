import unittest
from datetime import date

from crm_lite import Customer, Stage, export_segment, import_csv, import_csv_report

D = date(2026, 1, 1)


class TestAliases(unittest.TestCase):
    def test_chinese_headers(self):
        text = ("客户编号,姓名,公司,邮箱,手机号,标签,阶段,成交金额,成交次数,创建日期,负责人,预计金额,备注\n"
                "C1,张伟,云帆贸易,a@example.com,13900001111,华东;老客户,成交,\"150,000\",6,2026/6/1,小王,20000,重点客户\n")
        report = import_csv_report(text)
        self.assertEqual(report.errors, [])
        c = report.customers[0]
        self.assertEqual(c.name, "张伟")
        self.assertEqual(c.stage, Stage.WON)
        self.assertEqual(c.total_amount, 150000.0)
        self.assertEqual(c.created_at, date(2026, 6, 1))
        self.assertEqual(c.owner, "小王")
        self.assertEqual(c.expected_amount, 20000.0)
        self.assertEqual(report.field_map["客户编号"], "id")

    def test_english_aliases(self):
        text = "customer_id,full_name,mobile,status,amount,deals\nC1,Ann,13900001111,contact,1200.5,2\n"
        customers, errors = import_csv(text)
        self.assertEqual(errors, [])
        self.assertEqual(customers[0].phone, "13900001111")
        self.assertEqual(customers[0].stage, Stage.CONTACT)

    def test_explicit_field_map_overrides(self):
        text = "编号X,名字X\nC1,张伟\n"
        report = import_csv_report(text, field_map={"编号X": "id", "名字X": "name"})
        self.assertEqual(report.errors, [])
        self.assertEqual(report.customers[0].id, "C1")

    def test_field_map_unknown_target_is_error(self):
        report = import_csv_report("id,name\nC1,张伟\n", field_map={"id": "bogus"})
        self.assertTrue(any("not a known field" in e.message for e in report.errors))

    def test_unknown_column_warns_not_fails(self):
        report = import_csv_report("id,name,神秘列\nC1,张伟,x\n")
        self.assertEqual(report.errors, [])
        self.assertEqual(len(report.customers), 1)
        self.assertTrue(any("神秘列" in w.message for w in report.warnings))

    def test_missing_required_after_aliasing(self):
        report = import_csv_report("公司,邮箱\n甲公司,a@example.com\n")
        self.assertEqual(report.customers, [])
        self.assertIn("missing required column", report.errors[0].message)


class TestParsing(unittest.TestCase):
    def test_money_formats(self):
        text = ("id,name,total_amount\n"
                "C1,甲,\"¥1,234.50\"\n"
                "C2,乙,$99.9\n"
                "C3,丙,100\n")
        customers, errors = import_csv(text)
        self.assertEqual(errors, [])
        self.assertEqual([c.total_amount for c in customers], [1234.50, 99.9, 100.0])

    def test_money_rejects_nan_inf_negative(self):
        text = ("id,name,total_amount\n"
                "C1,甲,NaN\n"
                "C2,乙,Infinity\n"
                "C3,丙,-5\n"
                "C4,丁,10\n")
        customers, errors = import_csv(text)
        self.assertEqual([c.id for c in customers], ["C4"])
        self.assertEqual([e.line for e in errors], [2, 3, 4])

    def test_date_formats(self):
        text = ("id,name,created_at\n"
                "C1,甲,2026/3/5\n"
                "C2,乙,2026.4.6\n"
                "C3,丙,2026-05-07 10:30:00\n")
        customers, errors = import_csv(text)
        self.assertEqual(errors, [])
        self.assertEqual([c.created_at for c in customers],
                         [date(2026, 3, 5), date(2026, 4, 6), date(2026, 5, 7)])

    def test_deal_count_integral_float_accepted(self):
        customers, errors = import_csv("id,name,deal_count\nC1,甲,3.0\nC2,乙,2.5\n")
        self.assertEqual([c.id for c in customers], ["C1"])
        self.assertEqual(customers[0].deal_count, 3)
        self.assertEqual(errors[0].line, 3)

    def test_tag_separators(self):
        customers, errors = import_csv("id,name,tags\nC1,甲,\"华东、老客户|重点;展会\"\n")
        self.assertEqual(errors, [])
        self.assertEqual(customers[0].tags, {"华东", "老客户", "重点", "展会"})

    def test_bad_email_and_phone_reported(self):
        text = ("id,name,email,phone\n"
                "C1,甲,not-an-email,13900001111\n"
                "C2,乙,b@example.com,abc123\n"
                "C3,丙,c@example.com,13900002222\n")
        customers, errors = import_csv(text)
        self.assertEqual([c.id for c in customers], ["C3"])
        self.assertEqual([e.line for e in errors], [2, 3])

    def test_too_many_columns_reported(self):
        text = "id,name\nC1,甲,多余列\nC2,乙\n"
        customers, errors = import_csv(text)
        self.assertEqual([c.id for c in customers], ["C2"])
        self.assertEqual(errors[0].line, 2)
        self.assertIn("too many columns", errors[0].message)

    def test_blank_lines_skipped(self):
        customers, errors = import_csv("id,name\nC1,甲\n\nC2,乙\n")
        self.assertEqual(errors, [])
        self.assertEqual([c.id for c in customers], ["C1", "C2"])


class TestDuplicatePolicies(unittest.TestCase):
    TEXT = ("id,name,tags,total_amount\n"
            "C1,张伟,华东,100\n"
            "C1,张伟,老客户,150\n")

    def test_error_policy_default(self):
        report = import_csv_report(self.TEXT)
        self.assertEqual(len(report.customers), 1)
        self.assertEqual([e.line for e in report.errors], [3])

    def test_skip_policy(self):
        report = import_csv_report(self.TEXT, duplicate_policy="skip")
        self.assertEqual(report.errors, [])
        self.assertEqual([s.line for s in report.skipped], [3])
        self.assertEqual(report.customers[0].total_amount, 100.0)

    def test_merge_policy(self):
        report = import_csv_report(self.TEXT, duplicate_policy="merge")
        self.assertEqual(report.errors, [])
        self.assertEqual([m.line for m in report.merged], [3])
        self.assertEqual(len(report.customers), 1)
        self.assertEqual(report.customers[0].tags, {"华东", "老客户"})
        self.assertEqual(report.customers[0].total_amount, 150.0)

    def test_bad_policy_rejected(self):
        with self.assertRaises(ValueError):
            import_csv_report(self.TEXT, duplicate_policy="overwrite")


class TestSegmentExport(unittest.TestCase):
    def setUp(self):
        self.customers = [
            Customer(id="C1", name="甲", tags={"华东", "老客户"}, stage=Stage.WON,
                     total_amount=150000.0, deal_count=6, owner="小王", created_at=D),
            Customer(id="C2", name="乙", tags={"华东"}, stage=Stage.LEAD, owner="小李", created_at=D),
            Customer(id="C3", name="丙", tags={"华南"}, stage=Stage.WON,
                     total_amount=40000.0, deal_count=3, owner="小王", created_at=D),
        ]

    def ids_in(self, text):
        customers, errors = import_csv(text)
        self.assertEqual(errors, [])
        return [c.id for c in customers]

    def test_by_tag_any_and_all(self):
        self.assertEqual(self.ids_in(export_segment(self.customers, tags=["华东"])), ["C1", "C2"])
        self.assertEqual(self.ids_in(export_segment(self.customers, tags=["华东", "老客户"], tag_mode="all")), ["C1"])

    def test_by_stage_and_tier(self):
        self.assertEqual(self.ids_in(export_segment(self.customers, stages=[Stage.WON])), ["C1", "C3"])
        self.assertEqual(self.ids_in(export_segment(self.customers, tiers=["A"])), ["C1"])

    def test_by_owner_and_amount(self):
        self.assertEqual(self.ids_in(export_segment(self.customers, owner="小王", min_amount=100000.0)), ["C1"])

    def test_empty_segment_exports_header_only(self):
        text = export_segment(self.customers, owner="不存在")
        self.assertEqual(len(text.splitlines()), 1)

    def test_bad_tag_mode_rejected(self):
        with self.assertRaises(ValueError):
            export_segment(self.customers, tags=["华东"], tag_mode="some")


if __name__ == "__main__":
    unittest.main()
