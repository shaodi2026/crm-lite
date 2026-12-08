import tempfile
import unittest
from pathlib import Path

from crm_lite.cli import main


class TestCli(unittest.TestCase):
    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            self.assertEqual(main(["--db", db, "add-customer", "C1", "甲公司客户", "--stage", "won", "--amount", "120000", "--deals", "6", "--tags", "华东;老客户"]), 0)
            self.assertEqual(main(["--db", db, "add-customer", "C2", "乙客户"]), 0)
            self.assertEqual(main(["--db", db, "add-followup", "F1", "C2", "电话沟通", "--date", "2026-12-08", "--next", "2026-12-09"]), 0)
            self.assertEqual(main(["--db", db, "list"]), 0)
            self.assertEqual(main(["--db", db, "list", "--tag", "华东"]), 0)
            self.assertEqual(main(["--db", db, "funnel"]), 0)
            self.assertEqual(main(["--db", db, "tiers"]), 0)
            self.assertEqual(main(["--db", db, "reminders", "--today", "2026-12-09"]), 0)
            out = str(Path(td) / "out.csv")
            self.assertEqual(main(["--db", db, "export", out]), 0)
            self.assertIn("C1", Path(out).read_text(encoding="utf-8"))

    def test_import_with_bad_row_returns_1(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            csv_path = Path(td) / "in.csv"
            csv_path.write_text(
                "id,name,stage,total_amount,deal_count,created_at\n"
                "C1,甲,lead,0,0,2026-01-01\n"
                "C2,乙,bogus,0,0,2026-01-01\n",
                encoding="utf-8",
            )
            self.assertEqual(main(["--db", db, "import", str(csv_path)]), 1)


if __name__ == "__main__":
    unittest.main()
