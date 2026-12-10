import unittest
from datetime import date, timedelta

from crm_lite import Customer, FollowUp, Stage, grade_for, health_report, health_score

TODAY = date(2026, 12, 9)


def cust(cid, created=date(2026, 1, 1), amount=0.0, stage=Stage.CONTACT):
    return Customer(id=cid, name=cid, stage=stage, total_amount=amount,
                    deal_count=1 if amount else 0, created_at=created)


def fu(fid, cid, at):
    return FollowUp(fid, cid, at, "跟进")


class TestHealthScore(unittest.TestCase):
    def test_perfect_score(self):
        c = cust("C1", amount=150000.0)
        followups = [fu(f"F{i}", "C1", TODAY - timedelta(days=i)) for i in range(6)]
        h = health_score(c, followups, TODAY)
        self.assertEqual(h.score, 100.0)
        self.assertEqual(h.grade, "healthy")
        self.assertEqual(h.recency_points, 40.0)
        self.assertEqual(h.frequency_points, 30.0)
        self.assertEqual(h.value_points, 30.0)

    def test_no_contact_no_value_is_critical(self):
        c = cust("C1", created=date(2026, 1, 1))
        h = health_score(c, [], TODAY)
        self.assertEqual(h.score, 0.0)
        self.assertEqual(h.grade, "critical")
        self.assertEqual(h.days_since_contact, (TODAY - date(2026, 1, 1)).days)

    def test_recency_bands(self):
        c = cust("C1")
        for days, points in [(7, 40.0), (8, 30.0), (30, 30.0), (31, 20.0), (60, 20.0), (61, 10.0), (90, 10.0), (91, 0.0)]:
            h = health_score(c, [fu("F", "C1", TODAY - timedelta(days=days))], TODAY)
            self.assertEqual(h.recency_points, points, f"days={days}")

    def test_frequency_cap_and_window(self):
        c = cust("C1")
        many = [fu(f"F{i}", "C1", TODAY - timedelta(days=1)) for i in range(20)]
        h = health_score(c, many, TODAY)
        self.assertEqual(h.followups_90d, 20)
        self.assertEqual(h.frequency_points, 30.0)
        old = [fu("F1", "C1", TODAY - timedelta(days=120))]
        h2 = health_score(c, old, TODAY)
        self.assertEqual(h2.followups_90d, 0)
        self.assertEqual(h2.frequency_points, 0.0)

    def test_value_bands(self):
        for amount, points in [(100000.0, 30.0), (30000.0, 22.0), (5000.0, 14.0), (1.0, 7.0), (0.0, 0.0)]:
            h = health_score(cust("C1", amount=amount), [], TODAY)
            self.assertEqual(h.value_points, points, f"amount={amount}")

    def test_lost_scores_zero(self):
        c = cust("C1", amount=150000.0, stage=Stage.LOST)
        h = health_score(c, [fu("F", "C1", TODAY)], TODAY)
        self.assertEqual(h.score, 0.0)
        self.assertEqual(h.grade, "lost")

    def test_future_followup_clamped(self):
        c = cust("C1")
        h = health_score(c, [fu("F", "C1", TODAY + timedelta(days=5))], TODAY)
        self.assertEqual(h.days_since_contact, 0)
        self.assertEqual(h.recency_points, 40.0)
        self.assertEqual(h.followups_90d, 0)

    def test_other_customers_followups_ignored(self):
        c = cust("C1", created=TODAY)
        h = health_score(c, [fu("F", "OTHER", TODAY)], TODAY)
        self.assertEqual(h.followups_90d, 0)

    def test_grade_boundaries(self):
        self.assertEqual(grade_for(75), "healthy")
        self.assertEqual(grade_for(74.9), "watch")
        self.assertEqual(grade_for(50), "watch")
        self.assertEqual(grade_for(25), "at_risk")
        self.assertEqual(grade_for(24.9), "critical")


class TestHealthReport(unittest.TestCase):
    def test_sorted_at_risk_first_lost_last(self):
        customers = [
            cust("C1", amount=150000.0),
            cust("C2", created=date(2026, 1, 1)),
            cust("C3", stage=Stage.LOST),
        ]
        followups = [fu(f"F{i}", "C1", TODAY - timedelta(days=i)) for i in range(6)]
        report = health_report(customers, followups, TODAY)
        self.assertEqual([s.customer_id for s in report.scores], ["C2", "C1", "C3"])
        self.assertEqual(report.grade_counts["healthy"], 1)
        self.assertEqual(report.grade_counts["critical"], 1)
        self.assertEqual(report.grade_counts["lost"], 1)
        self.assertIn("grades:", report.format_table())

    def test_empty_report(self):
        report = health_report([], [], TODAY)
        self.assertEqual(report.scores, [])
        self.assertEqual(report.grade_counts, {})


if __name__ == "__main__":
    unittest.main()
