import unittest
from datetime import date

from crm_lite import Customer, TierConfig, TierRule, classify, tier_stats, value_score


def cust(cid, amount, deals):
    return Customer(id=cid, name=cid, total_amount=amount, deal_count=deals, created_at=date(2026, 1, 1))


class TestTiers(unittest.TestCase):
    def test_default_boundaries(self):
        self.assertEqual(classify(cust("a", 100000.0, 5)), "A")
        self.assertEqual(classify(cust("b", 100000.0, 4)), "B")
        self.assertEqual(classify(cust("c", 30000.0, 3)), "B")
        self.assertEqual(classify(cust("d", 5000.0, 1)), "C")
        self.assertEqual(classify(cust("e", 4999.0, 9)), "D")
        self.assertEqual(classify(cust("f", 0.0, 0)), "D")

    def test_custom_config(self):
        cfg = TierConfig(rules=[TierRule("VIP", 1000.0, 2), TierRule("STD", 0.0, 0)])
        self.assertEqual(classify(cust("a", 1500.0, 2), cfg), "VIP")
        self.assertEqual(classify(cust("b", 1500.0, 1), cfg), "STD")

    def test_config_validation(self):
        with self.assertRaises(ValueError):
            TierConfig(rules=[])
        with self.assertRaises(ValueError):
            TierConfig(rules=[TierRule("A", 0, 0), TierRule("A", 0, 0)])

    def test_tier_stats(self):
        customers = [cust("1", 200000.0, 6), cust("2", 40000.0, 3), cust("3", 0.0, 0), cust("4", 6000.0, 1)]
        r = tier_stats(customers)
        self.assertEqual(r.counts, {"A": 1, "B": 1, "C": 1, "D": 1})
        self.assertEqual(r.amounts["A"], 200000.0)
        self.assertEqual(r.members["B"], ["2"])
        self.assertEqual(r.total, 4)

    def test_value_score(self):
        self.assertAlmostEqual(value_score(cust("a", 1000.0, 0)), 1000.0)
        self.assertAlmostEqual(value_score(cust("b", 1000.0, 10)), 2000.0)


if __name__ == "__main__":
    unittest.main()
