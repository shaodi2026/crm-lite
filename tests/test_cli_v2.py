import tempfile
import unittest
from pathlib import Path

from crm_lite.cli import main


class TestCliV2(unittest.TestCase):
    def run_cli(self, db, *argv):
        return main(["--db", db, *argv])

    def test_stage_pipeline_forecast_health_flow(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            self.assertEqual(self.run_cli(db, "add-customer", "C1", "张伟", "--owner", "小王",
                                          "--expected", "20000", "--created", "2026-12-01"), 0)
            self.assertEqual(self.run_cli(db, "stage", "C1", "contact", "--date", "2026-12-05"), 0)
            self.assertEqual(self.run_cli(db, "stage", "C1", "negotiation", "--date", "2026-12-08"), 0)
            self.assertEqual(self.run_cli(db, "timeline", "C1"), 0)
            self.assertEqual(self.run_cli(db, "pipeline", "--today", "2026-12-09"), 0)
            self.assertEqual(self.run_cli(db, "forecast"), 0)
            self.assertEqual(self.run_cli(db, "health", "--today", "2026-12-09"), 0)

    def test_dedupe_and_merge_flow(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            self.run_cli(db, "add-customer", "C1", "张伟", "--email", "a@example.com")
            self.run_cli(db, "add-customer", "C2", "张伟", "--email", "a@example.com",
                         "--phone", "13900001111")
            self.assertEqual(self.run_cli(db, "dedupe"), 0)
            self.assertEqual(self.run_cli(db, "merge", "C1", "C2"), 0)
            self.assertEqual(self.run_cli(db, "list"), 0)

    def test_sequence_flow(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            self.run_cli(db, "add-customer", "C1", "张伟", "--owner", "小王")
            self.assertEqual(self.run_cli(
                db, "plan-add", "P1", "新客跟进",
                "--step", "0:wechat:你好{name}，我是{owner}",
                "--step", "3:phone:回访{name}"), 0)
            self.assertEqual(self.run_cli(db, "enroll", "C1", "P1", "--date", "2026-12-09"), 0)
            self.assertEqual(self.run_cli(db, "sequence-due", "--today", "2026-12-09"), 0)
            self.assertEqual(self.run_cli(db, "sequence-done", "E1", "--date", "2026-12-09"), 0)
            self.assertEqual(self.run_cli(db, "sequence-due", "--today", "2026-12-12"), 0)

    def test_reminders_by_owner_and_ics(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            ics = str(Path(td) / "reminders.ics")
            self.run_cli(db, "add-customer", "C1", "张伟", "--owner", "小王")
            self.run_cli(db, "add-followup", "F1", "C1", "回访", "--date", "2026-12-05",
                         "--next", "2026-12-09", "--channel", "phone")
            self.assertEqual(self.run_cli(db, "reminders", "--today", "2026-12-09",
                                          "--by-owner", "--ics", ics), 0)
            self.assertIn("BEGIN:VCALENDAR", Path(ics).read_text(encoding="utf-8"))

    def test_import_policy_and_segment_export(self):
        with tempfile.TemporaryDirectory() as td:
            db = str(Path(td) / "crm.json")
            csv_path = Path(td) / "in.csv"
            csv_path.write_text(
                "客户编号,姓名,标签,阶段\n"
                "C1,张伟,华东,lead\n"
                "C1,张伟,老客户,lead\n"
                "C2,李娜,华南,won\n",
                encoding="utf-8")
            self.assertEqual(self.run_cli(db, "import", str(csv_path), "--policy", "merge"), 0)
            out = str(Path(td) / "segment.csv")
            self.assertEqual(self.run_cli(db, "export-segment", out, "--tag", "老客户"), 0)
            self.assertIn("C1", Path(out).read_text(encoding="utf-8"))
            self.assertNotIn("C2", Path(out).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
