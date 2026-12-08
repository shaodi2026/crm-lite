import unittest
from datetime import date

from crm_lite import CRMStore, Customer, FollowUp, Stage


def make(cid, name="客户", tags=None, stage=Stage.LEAD, amount=0.0, deals=0):
    return Customer(id=cid, name=name, tags=set(tags or []), stage=stage, total_amount=amount, deal_count=deals, created_at=date(2026, 1, 1))


class TestStoreCRUD(unittest.TestCase):
    def test_add_get_list(self):
        s = CRMStore()
        s.add_customer(make("C2", "乙"))
        s.add_customer(make("C1", "甲"))
        self.assertEqual([c.id for c in s.list_customers()], ["C1", "C2"])
        self.assertEqual(s.get_customer("C1").name, "甲")
        self.assertEqual(len(s), 2)

    def test_duplicate_id_rejected(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        with self.assertRaises(ValueError):
            s.add_customer(make("C1"))

    def test_get_missing_raises(self):
        with self.assertRaises(KeyError):
            CRMStore().get_customer("nope")

    def test_update_and_delete(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        s.update_customer("C1", stage="won", total_amount=900.0, deal_count=2)
        c = s.get_customer("C1")
        self.assertEqual(c.stage, Stage.WON)
        self.assertEqual(c.total_amount, 900.0)
        self.assertTrue(s.delete_customer("C1"))
        self.assertFalse(s.delete_customer("C1"))

    def test_update_unknown_field(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        with self.assertRaises(ValueError):
            s.update_customer("C1", bogus=1)

    def test_validation(self):
        with self.assertRaises(ValueError):
            make("", "x")
        with self.assertRaises(ValueError):
            make("C1", "")
        with self.assertRaises(ValueError):
            make("C1", "x", amount=-1)
        with self.assertRaises(ValueError):
            make("C1", "x", deals=-1)


class TestTags(unittest.TestCase):
    def setUp(self):
        self.s = CRMStore()
        self.s.add_customer(make("C1", tags=["华东", "老客户"]))
        self.s.add_customer(make("C2", tags=["华东"]))
        self.s.add_customer(make("C3", tags=["华南", "老客户"]))

    def test_filter_any_all(self):
        self.assertEqual([c.id for c in self.s.filter_by_tags(["华东"])], ["C1", "C2"])
        self.assertEqual([c.id for c in self.s.filter_by_tags(["华东", "老客户"], mode="all")], ["C1"])
        self.assertEqual([c.id for c in self.s.filter_by_tags(["华东", "华南"], mode="any")], ["C1", "C2", "C3"])

    def test_tag_counts_and_all_tags(self):
        self.assertEqual(self.s.tag_counts(), {"华东": 2, "华南": 1, "老客户": 2})
        self.assertEqual(self.s.all_tags(), ["华东", "华南", "老客户"])

    def test_rename_tag(self):
        self.assertEqual(self.s.rename_tag("华东", "东部"), 2)
        self.assertEqual([c.id for c in self.s.filter_by_tags(["东部"])], ["C1", "C2"])
        self.assertEqual(self.s.rename_tag("不存在", "x"), 0)

    def test_search(self):
        self.s.add_customer(Customer(id="C9", name="云帆贸易", company="杭州云帆", created_at=date(2026, 1, 1)))
        self.assertEqual([c.id for c in self.s.search("云帆")], ["C9"])
        self.assertEqual(len(self.s.search("")), 4)


class TestFollowUps(unittest.TestCase):
    def test_add_list_done_cascade(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        s.add_followup(FollowUp("F1", "C1", date(2026, 12, 1), "电话沟通", next_date=date(2026, 12, 5)))
        s.add_followup(FollowUp("F2", "C1", date(2026, 12, 3), "发资料"))
        self.assertEqual([f.id for f in s.list_followups("C1")], ["F1", "F2"])
        s.mark_followup_done("F1")
        self.assertTrue(s.get_followup("F1").done)
        s.delete_customer("C1")
        self.assertEqual(s.list_followups(), [])

    def test_followup_unknown_customer(self):
        s = CRMStore()
        with self.assertRaises(KeyError):
            s.add_followup(FollowUp("F1", "ghost", date(2026, 1, 1), "x"))


class TestPersistence(unittest.TestCase):
    def test_json_roundtrip(self):
        import tempfile
        from pathlib import Path
        s = CRMStore()
        s.add_customer(make("C1", "甲", tags=["a"], stage=Stage.WON, amount=100.0, deals=1))
        s.add_followup(FollowUp("F1", "C1", date(2026, 12, 1), "回访"))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "crm.json"
            s.save_json(p)
            loaded = CRMStore.load_json(p)
        self.assertEqual(loaded.get_customer("C1").stage, Stage.WON)
        self.assertEqual(loaded.get_customer("C1").tags, {"a"})
        self.assertEqual(len(loaded.list_followups()), 1)


if __name__ == "__main__":
    unittest.main()
