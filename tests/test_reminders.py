import unittest
from datetime import date

from crm_lite import Customer, FollowUp, format_reminders, generate_reminders

TODAY = date(2026, 12, 9)


def cust(cid, created=date(2026, 12, 1)):
    return Customer(id=cid, name=f"客户{cid}", created_at=created)


class TestReminders(unittest.TestCase):
    def test_due_overdue_upcoming(self):
        customers = [cust("C1"), cust("C2"), cust("C3"), cust("C4")]
        followups = [
            FollowUp("F1", "C1", date(2026, 12, 5), "逾期事项", next_date=date(2026, 12, 8)),
            FollowUp("F2", "C2", date(2026, 12, 5), "今日事项", next_date=date(2026, 12, 9)),
            FollowUp("F3", "C3", date(2026, 12, 5), "即将事项", next_date=date(2026, 12, 13)),
            FollowUp("F4", "C4", date(2026, 12, 5), "远期事项", next_date=date(2027, 1, 20)),
        ]
        rems = generate_reminders(customers, followups, TODAY)
        kinds = {r.customer_id: r.kind for r in rems}
        self.assertEqual(kinds, {"C1": "overdue", "C2": "due", "C3": "upcoming"})
        overdue = [r for r in rems if r.kind == "overdue"][0]
        self.assertEqual(overdue.days_delta, -1)

    def test_done_and_no_next_date_skipped(self):
        customers = [cust("C1"), cust("C2")]
        followups = [
            FollowUp("F1", "C1", date(2026, 12, 5), "已完成", next_date=date(2026, 12, 8), done=True),
            FollowUp("F2", "C2", date(2026, 12, 5), "无下次日期"),
        ]
        self.assertEqual(generate_reminders(customers, followups, TODAY), [])

    def test_stale_customer(self):
        customers = [cust("C1", created=date(2026, 10, 1)), cust("C2", created=date(2026, 12, 8))]
        rems = generate_reminders(customers, [], TODAY, stale_days=30)
        self.assertEqual(len(rems), 1)
        self.assertEqual(rems[0].kind, "stale")
        self.assertEqual(rems[0].customer_id, "C1")

    def test_stale_uses_last_followup(self):
        customers = [cust("C1", created=date(2026, 1, 1))]
        followups = [FollowUp("F1", "C1", date(2026, 12, 8), "刚跟进过")]
        self.assertEqual(generate_reminders(customers, followups, TODAY), [])

    def test_format(self):
        self.assertEqual(format_reminders([]), "no reminders")
        customers = [cust("C1")]
        followups = [FollowUp("F1", "C1", date(2026, 12, 5), "回访", next_date=date(2026, 12, 9))]
        text = format_reminders(generate_reminders(customers, followups, TODAY))
        self.assertIn("[due]", text)
        self.assertIn("due today", text)


if __name__ == "__main__":
    unittest.main()
