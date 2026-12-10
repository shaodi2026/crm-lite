import unittest
from datetime import date, datetime, timezone

from crm_lite import (
    Customer,
    FollowUp,
    format_reminders,
    format_reminders_by_owner,
    generate_reminders,
    owner_summaries,
    reminders_by_owner,
    reminders_to_ics,
)

TODAY = date(2026, 12, 9)


def cust(cid, owner="", created=date(2026, 12, 1)):
    return Customer(id=cid, name=f"客户{cid}", owner=owner, created_at=created)


def fu(fid, cid, next_date):
    return FollowUp(fid, cid, date(2026, 12, 1), "跟进事项", next_date=next_date)


class TestEscalation(unittest.TestCase):
    def test_overdue_levels(self):
        customers = [cust("C1"), cust("C2"), cust("C3"), cust("C4")]
        followups = [
            fu("F1", "C1", date(2026, 12, 8)),   # 1d overdue -> L1
            fu("F2", "C2", date(2026, 12, 5)),   # 4d -> L2
            fu("F3", "C3", date(2026, 12, 1)),   # 8d -> L3
            fu("F4", "C4", date(2026, 12, 9)),   # due -> L0
        ]
        levels = {r.customer_id: r.escalation for r in generate_reminders(customers, followups, TODAY)}
        self.assertEqual(levels, {"C1": 1, "C2": 2, "C3": 3, "C4": 0})

    def test_stale_escalates(self):
        customers = [cust("C1", created=date(2026, 10, 1))]
        rems = generate_reminders(customers, [], TODAY, stale_days=30)
        # due 2026-10-31, 39 days past -> L3
        self.assertEqual(rems[0].escalation, 3)
        self.assertIn("[L3]", format_reminders(rems))

    def test_custom_thresholds(self):
        customers = [cust("C1")]
        rems = generate_reminders(customers, [fu("F1", "C1", date(2026, 12, 7))], TODAY,
                                  escalate_level2_days=2, escalate_level3_days=3)
        self.assertEqual(rems[0].escalation, 2)

    def test_bad_thresholds_rejected(self):
        with self.assertRaises(ValueError):
            generate_reminders([], [], TODAY, escalate_level2_days=9, escalate_level3_days=3)
        with self.assertRaises(ValueError):
            generate_reminders([], [], TODAY, upcoming_days=-1)

    def test_level1_not_marked_in_format(self):
        customers = [cust("C1")]
        rems = generate_reminders(customers, [fu("F1", "C1", date(2026, 12, 8))], TODAY)
        self.assertNotIn("[L1]", format_reminders(rems))


class TestByOwner(unittest.TestCase):
    def build(self):
        customers = [cust("C1", owner="小王"), cust("C2", owner="小王"), cust("C3", owner="小李"), cust("C4")]
        followups = [
            fu("F1", "C1", date(2026, 12, 1)),
            fu("F2", "C2", date(2026, 12, 9)),
            fu("F3", "C3", date(2026, 12, 13)),
            fu("F4", "C4", date(2026, 12, 9)),
        ]
        return generate_reminders(customers, followups, TODAY)

    def test_grouping(self):
        grouped = reminders_by_owner(self.build())
        self.assertEqual(sorted(grouped), ["(unassigned)", "小李", "小王"])
        self.assertEqual(len(grouped["小王"]), 2)

    def test_summaries(self):
        summaries = {s.owner: s for s in owner_summaries(self.build())}
        self.assertEqual(summaries["小王"].overdue, 1)
        self.assertEqual(summaries["小王"].due, 1)
        self.assertEqual(summaries["小王"].escalated, 1)
        self.assertEqual(summaries["小李"].upcoming, 1)

    def test_format_by_owner(self):
        text = format_reminders_by_owner(self.build())
        self.assertIn("== 小王:", text)
        self.assertEqual(format_reminders_by_owner([]), "no reminders")


class TestIcs(unittest.TestCase):
    STAMP = datetime(2026, 12, 9, 8, 0, 0, tzinfo=timezone.utc)

    def build(self):
        customers = [cust("C1", owner="小王")]
        followups = [FollowUp("F1", "C1", date(2026, 12, 1), "回访,确认;续约\n意向",
                              next_date=date(2026, 12, 9))]
        return generate_reminders(customers, followups, TODAY)

    def test_ics_structure(self):
        ics = reminders_to_ics(self.build(), dtstamp=self.STAMP)
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(ics.endswith("END:VCALENDAR\r\n"))
        self.assertIn("DTSTAMP:20261209T080000Z", ics)
        self.assertIn("DTSTART;VALUE=DATE:20261209", ics)
        self.assertIn("DTEND;VALUE=DATE:20261210", ics)
        self.assertIn("UID:C1-due-20261209@crm-lite", ics)
        self.assertEqual(ics.count("BEGIN:VEVENT"), 1)

    def test_ics_escapes_text(self):
        ics = reminders_to_ics(self.build(), dtstamp=self.STAMP)
        self.assertIn("回访\\,确认\\;续约\\n意向", ics)
        self.assertIn("owner: 小王", ics)

    def test_ics_line_folding(self):
        customers = [cust("C1")]
        long_text = "跟进" * 60
        followups = [FollowUp("F1", "C1", date(2026, 12, 1), long_text, next_date=date(2026, 12, 9))]
        ics = reminders_to_ics(generate_reminders(customers, followups, TODAY), dtstamp=self.STAMP)
        for line in ics.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)

    def test_ics_empty(self):
        ics = reminders_to_ics([], dtstamp=self.STAMP)
        self.assertNotIn("VEVENT", ics)
        self.assertIn("BEGIN:VCALENDAR", ics)

    def test_naive_dtstamp_rejected(self):
        with self.assertRaises(ValueError):
            reminders_to_ics([], dtstamp=datetime(2026, 12, 9))


if __name__ == "__main__":
    unittest.main()
