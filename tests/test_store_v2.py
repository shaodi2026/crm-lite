import tempfile
import unittest
from datetime import date
from pathlib import Path

from crm_lite import CRMStore, Customer, FollowUp, SequencePlan, SequenceStep, Stage

D = date(2026, 12, 1)


def make(cid, name="客户", **kw):
    kw.setdefault("created_at", D)
    return Customer(id=cid, name=name, **kw)


class TestValidationV2(unittest.TestCase):
    def test_nan_and_inf_amounts_rejected(self):
        with self.assertRaises(ValueError):
            make("C1", total_amount=float("nan"))
        with self.assertRaises(ValueError):
            make("C1", total_amount=float("inf"))
        with self.assertRaises(ValueError):
            make("C1", expected_amount=-1)

    def test_bad_email_rejected(self):
        with self.assertRaises(ValueError):
            make("C1", email="not-an-email")
        with self.assertRaises(ValueError):
            make("C1", email="a@b")
        make("C1", email="a@b.com")  # valid

    def test_bad_phone_rejected(self):
        with self.assertRaises(ValueError):
            make("C1", phone="call-me")
        make("C1", phone="+86 139-0000-1111")

    def test_stage_string_coerced(self):
        self.assertEqual(make("C1", stage="won").stage, Stage.WON)
        with self.assertRaises(ValueError):
            make("C1", stage="bogus")

    def test_decimal_views(self):
        c = make("C1", total_amount=123.45, expected_amount=67.89)
        self.assertEqual(str(c.total_amount_decimal), "123.45")
        self.assertEqual(str(c.expected_amount_decimal), "67.89")

    def test_stage_entered_defaults_to_created(self):
        c = make("C1", created_at=date(2026, 5, 1))
        self.assertEqual(c.stage_entered_at, date(2026, 5, 1))

    def test_failed_update_changes_nothing(self):
        s = CRMStore()
        s.add_customer(make("C1", "甲", total_amount=100.0))
        with self.assertRaises(ValueError):
            s.update_customer("C1", name="", total_amount=999.0)
        c = s.get_customer("C1")
        self.assertEqual(c.name, "甲")
        self.assertEqual(c.total_amount, 100.0)

    def test_update_new_fields(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        s.update_customer("C1", owner="小王", expected_amount=5000.0)
        self.assertEqual(s.get_customer("C1").owner, "小王")
        self.assertEqual(s.get_customer("C1").expected_amount, 5000.0)


class TestSegmentAndOwners(unittest.TestCase):
    def setUp(self):
        self.s = CRMStore()
        self.s.add_customer(make("C1", tags={"华东", "老客户"}, stage=Stage.WON,
                                 total_amount=150000.0, deal_count=6, owner="小王"))
        self.s.add_customer(make("C2", tags={"华东"}, stage=Stage.LEAD, owner="小李"))
        self.s.add_customer(make("C3", tags={"华南"}, stage=Stage.WON,
                                 total_amount=40000.0, deal_count=3, owner="小王"))

    def test_owners_list(self):
        self.assertEqual(self.s.owners(), ["小李", "小王"])
        self.assertEqual([c.id for c in self.s.list_customers(owner="小王")], ["C1", "C3"])

    def test_segment_combinations(self):
        self.assertEqual([c.id for c in self.s.segment(tiers=["A"])], ["C1"])
        self.assertEqual([c.id for c in self.s.segment(stages=[Stage.WON], owner="小王")], ["C1", "C3"])
        self.assertEqual([c.id for c in self.s.segment(tags=["华东", "老客户"], tag_mode="all")], ["C1"])
        self.assertEqual([c.id for c in self.s.segment(min_amount=100000.0)], ["C1"])
        self.assertEqual(len(self.s.segment()), 3)


class TestTimelineAndActivities(unittest.TestCase):
    def test_timeline_order_and_content(self):
        s = CRMStore()
        s.add_customer(make("C1", "张伟", created_at=date(2026, 12, 1)))
        s.add_followup(FollowUp("F1", "C1", date(2026, 12, 3), "电话沟通",
                                next_date=date(2026, 12, 6), channel="phone", outcome="有意向"))
        s.change_stage("C1", Stage.CONTACT, at=date(2026, 12, 4))
        s.add_activity("C1", "note", date(2026, 12, 5), "客户在出差")
        events = s.timeline("C1")
        self.assertEqual([e.kind for e in events], ["created", "followup", "stage_changed", "note"])
        text = s.format_timeline("C1")
        self.assertIn("stage lead -> contact", text)
        self.assertIn("电话沟通", text)

    def test_timeline_unknown_customer(self):
        with self.assertRaises(KeyError):
            CRMStore().timeline("ghost")

    def test_activity_log_filters(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        s.add_activity("C1", "call", D, "打了电话")
        self.assertEqual(len(s.list_activities("C1", kind="call")), 1)
        self.assertEqual(len(s.list_activities("C1", kind="created")), 1)
        with self.assertRaises(KeyError):
            s.add_activity("ghost", "call", D)


class TestMergeInStore(unittest.TestCase):
    def test_merge_moves_followups_and_audits(self):
        s = CRMStore()
        s.add_customer(make("C1", "张伟", email="a@example.com"))
        s.add_customer(make("C2", "张伟", phone="13900001111"))
        s.add_followup(FollowUp("F1", "C2", D, "跟进记录"))
        s.change_stage("C2", Stage.CONTACT, at=date(2026, 12, 2))
        audit = s.merge_customers("C1", "C2", at=date(2026, 12, 3))
        self.assertEqual(len(s), 1)
        merged = s.get_customer("C1")
        self.assertEqual(merged.phone, "13900001111")
        self.assertEqual(merged.stage, Stage.CONTACT)
        self.assertEqual([f.customer_id for f in s.list_followups()], ["C1"])
        self.assertEqual(audit.followups_moved, 1)
        self.assertEqual(audit.transitions_moved, 1)
        self.assertEqual(len(s.merge_audits()), 1)
        with self.assertRaises(KeyError):
            s.get_customer("C2")

    def test_merge_unknown_rejected(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        with self.assertRaises(KeyError):
            s.merge_customers("C1", "ghost")


class TestPersistenceV2(unittest.TestCase):
    def test_roundtrip_all_collections(self):
        s = CRMStore()
        s.add_customer(make("C1", "张伟", stage=Stage.LEAD, owner="小王", expected_amount=8000.0))
        s.change_stage("C1", Stage.CONTACT, at=date(2026, 12, 2))
        s.add_followup(FollowUp("F1", "C1", date(2026, 12, 2), "电话", channel="phone"))
        s.add_plan(SequencePlan(id="P1", name="跟进", steps=[SequenceStep(0, "phone", "致电{name}")]))
        e = s.enroll("C1", "P1", started_at=date(2026, 12, 2))
        s.complete_step(e.id, at=date(2026, 12, 2))
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "crm.json"
            s.save_json(p)
            loaded = CRMStore.load_json(p)
        self.assertEqual(loaded.get_customer("C1").stage, Stage.CONTACT)
        self.assertEqual(loaded.get_customer("C1").owner, "小王")
        self.assertEqual(len(loaded.list_transitions("C1")), 1)
        self.assertEqual(len(loaded.list_followups("C1")), 2)
        self.assertEqual(loaded.get_enrollment(e.id).status, "completed")
        # activity log is not duplicated by the round-trip
        self.assertEqual(len(loaded.list_activities("C1")), len(s.list_activities("C1")))

    def test_legacy_v01_json_loads(self):
        legacy = {
            "customers": [{
                "id": "C1", "name": "旧客户", "company": "", "email": "", "phone": "",
                "tags": ["华东"], "stage": "won", "total_amount": 100.0, "deal_count": 1,
                "created_at": "2026-01-01", "notes": "",
            }],
            "followups": [{
                "id": "F1", "customer_id": "C1", "follow_date": "2026-01-02",
                "content": "回访", "next_date": None, "done": False,
            }],
        }
        s = CRMStore.from_dict(legacy)
        c = s.get_customer("C1")
        self.assertEqual(c.stage, Stage.WON)
        self.assertEqual(c.owner, "")
        self.assertEqual(c.stage_entered_at, date(2026, 1, 1))
        self.assertEqual(len(s.list_followups()), 1)
        self.assertEqual(s.list_transitions(), [])

    def test_delete_customer_cascades_new_collections(self):
        s = CRMStore()
        s.add_customer(make("C1"))
        s.change_stage("C1", Stage.CONTACT, at=date(2026, 12, 2))
        s.add_plan(SequencePlan(id="P1", name="x", steps=[SequenceStep(0, "phone", "致电{name}")]))
        s.enroll("C1", "P1", started_at=D)
        self.assertTrue(s.delete_customer("C1"))
        self.assertEqual(s.list_transitions(), [])
        self.assertEqual(s.list_enrollments(), [])
        self.assertEqual(s.list_activities(), [])


if __name__ == "__main__":
    unittest.main()
