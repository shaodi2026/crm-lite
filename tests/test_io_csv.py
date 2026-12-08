import unittest
from datetime import date

from crm_lite import Customer, Stage, export_csv, import_csv

HEADER = "id,name,company,email,phone,tags,stage,total_amount,deal_count,created_at,notes\n"


class TestCsv(unittest.TestCase):
    def test_roundtrip(self):
        customers = [
            Customer(id="C1", name="甲", company="公司甲", tags={"华东", "老客户"}, stage=Stage.WON, total_amount=12345.6, deal_count=2, created_at=date(2026, 5, 1), notes="备注"),
            Customer(id="C2", name="乙", stage=Stage.LEAD, created_at=date(2026, 6, 1)),
        ]
        text = export_csv(customers)
        loaded, errors = import_csv(text)
        self.assertEqual(errors, [])
        self.assertEqual(len(loaded), 2)
        c1 = loaded[0]
        self.assertEqual(c1.tags, {"华东", "老客户"})
        self.assertEqual(c1.stage, Stage.WON)
        self.assertAlmostEqual(c1.total_amount, 12345.6)

    def test_bad_rows_report_line_numbers(self):
        text = HEADER + (
            "C1,甲,,,,,lead,0,0,2026-01-01,\n"
            "C2,乙,,,,,bogus,0,0,2026-01-01,\n"
            "C3,丙,,,,,lead,not-a-number,0,2026-01-01,\n"
            ",丁,,,,,lead,0,0,2026-01-01,\n"
            "C1,重复,,,,,lead,0,0,2026-01-01,\n"
            "C4,戊,,,,,won,100,1,2026-01-01,\n"
        )
        loaded, errors = import_csv(text)
        self.assertEqual([c.id for c in loaded], ["C1", "C4"])
        self.assertEqual([e.line for e in errors], [3, 4, 5, 6])

    def test_missing_header_columns(self):
        loaded, errors = import_csv("foo,bar\n1,2\n")
        self.assertEqual(loaded, [])
        self.assertEqual(errors[0].line, 1)

    def test_empty_csv(self):
        loaded, errors = import_csv("")
        self.assertEqual(loaded, [])
        self.assertEqual(len(errors), 1)

    def test_chinese_stage_label_accepted(self):
        text = HEADER + "C1,甲,,,,,成交,100,1,2026-01-01,\n"
        loaded, errors = import_csv(text)
        self.assertEqual(errors, [])
        self.assertEqual(loaded[0].stage, Stage.WON)

    def test_bad_date_reported(self):
        text = HEADER + "C1,甲,,,,,lead,0,0,2026-13-40,\n"
        loaded, errors = import_csv(text)
        self.assertEqual(loaded, [])
        self.assertEqual(errors[0].line, 2)


if __name__ == "__main__":
    unittest.main()
