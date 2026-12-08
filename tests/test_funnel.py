import unittest
from datetime import date

from crm_lite import Customer, Stage, funnel_stats


def cust(cid, stage):
    return Customer(id=cid, name=cid, stage=stage, created_at=date(2026, 1, 1))


class TestFunnel(unittest.TestCase):
    def test_empty(self):
        r = funnel_stats([])
        self.assertEqual(r.total, 0)
        self.assertEqual(r.won_rate, 0.0)
        self.assertEqual(r.conversion[Stage.LEAD], 0.0)
        self.assertTrue(all(v == 0 for v in r.counts.values()))

    def test_known_counts(self):
        customers = [
            cust("1", Stage.LEAD), cust("2", Stage.LEAD),
            cust("3", Stage.CONTACT),
            cust("4", Stage.OPPORTUNITY),
            cust("5", Stage.NEGOTIATION),
            cust("6", Stage.WON), cust("7", Stage.WON),
            cust("8", Stage.LOST),
        ]
        r = funnel_stats(customers)
        self.assertEqual(r.total, 8)
        self.assertEqual(r.counts[Stage.LEAD], 2)
        self.assertEqual(r.counts[Stage.WON], 2)
        self.assertEqual(r.reached[Stage.LEAD], 8)
        self.assertEqual(r.reached[Stage.CONTACT], 5)
        self.assertEqual(r.reached[Stage.OPPORTUNITY], 4)
        self.assertEqual(r.reached[Stage.NEGOTIATION], 3)
        self.assertEqual(r.reached[Stage.WON], 2)
        self.assertAlmostEqual(r.conversion[Stage.CONTACT], 5 / 8)
        self.assertAlmostEqual(r.conversion[Stage.WON], 2 / 3)
        self.assertAlmostEqual(r.won_rate, 2 / 8)
        self.assertAlmostEqual(r.lost_rate, 1 / 8)
        self.assertAlmostEqual(r.share[Stage.LEAD], 2 / 8)

    def test_all_won(self):
        r = funnel_stats([cust("1", Stage.WON), cust("2", Stage.WON)])
        self.assertEqual(r.conversion[Stage.CONTACT], 1.0)
        self.assertEqual(r.won_rate, 1.0)

    def test_format_table_contains_total(self):
        r = funnel_stats([cust("1", Stage.LEAD)])
        self.assertIn("total=1", r.format_table())


if __name__ == "__main__":
    unittest.main()
