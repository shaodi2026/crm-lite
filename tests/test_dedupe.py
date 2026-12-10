import unittest
from datetime import date

from crm_lite import (
    Customer,
    Stage,
    find_duplicates,
    merge_pair,
    normalize_company,
    normalize_email,
    normalize_name,
    normalize_phone,
    pair_score,
)

D = date(2026, 1, 1)


def cust(cid, name="张伟", company="", email="", phone="", **kw):
    return Customer(id=cid, name=name, company=company, email=email, phone=phone,
                    created_at=kw.pop("created_at", D), **kw)


class TestNormalize(unittest.TestCase):
    def test_email(self):
        self.assertEqual(normalize_email("  Zhang@Example.COM "), "zhang@example.com")
        self.assertEqual(normalize_email(""), "")

    def test_phone_strips_country_code_and_separators(self):
        self.assertEqual(normalize_phone("+86 139-8982-6899"), "13989826899")
        self.assertEqual(normalize_phone("008613989826899"), "13989826899")
        self.assertEqual(normalize_phone("139 8982 6899"), "13989826899")
        self.assertEqual(normalize_phone(""), "")

    def test_name_removes_spaces_and_punct(self):
        self.assertEqual(normalize_name(" 张 伟 "), "张伟")
        self.assertEqual(normalize_name("John Smith"), "johnsmith")

    def test_company_suffix_stripped(self):
        self.assertEqual(normalize_company("杭州云帆贸易有限公司"), "杭州云帆贸易")
        self.assertEqual(normalize_company("Acme Inc"), "acme")


class TestPairScore(unittest.TestCase):
    def test_same_email_scores_1(self):
        a = cust("A", email="x@example.com")
        b = cust("B", name="李四", email="X@example.com")
        s = pair_score(a, b)
        self.assertEqual(s.score, 1.0)
        self.assertEqual(s.reasons, ["email"])
        self.assertEqual((s.left_id, s.right_id), ("A", "B"))

    def test_same_phone_scores_095(self):
        a = cust("A", phone="13989826899")
        b = cust("B", name="王五", phone="+86 139-8982-6899")
        s = pair_score(a, b)
        self.assertEqual(s.score, 0.95)
        self.assertEqual(s.reasons, ["phone"])

    def test_short_phone_not_matched(self):
        a = cust("A", phone="12345")
        b = cust("B", name="王五", phone="12345")
        self.assertLess(pair_score(a, b).score, 0.8)

    def test_same_name_and_company(self):
        a = cust("A", company="杭州云帆贸易有限公司")
        b = cust("B", company="杭州云帆贸易")
        s = pair_score(a, b)
        self.assertEqual(s.score, 0.90)
        self.assertEqual(s.reasons, ["name", "company"])

    def test_same_name_only(self):
        a = cust("A")
        b = cust("B")
        self.assertEqual(pair_score(a, b).score, 0.80)

    def test_different_people_low_score(self):
        a = cust("A", name="张伟", company="甲公司")
        b = cust("B", name="李娜", company="乙公司")
        self.assertLess(pair_score(a, b).score, 0.8)


class TestFindDuplicates(unittest.TestCase):
    def test_groups_transitive(self):
        customers = [
            cust("A", email="x@example.com"),
            cust("B", name="李四", email="x@example.com", phone="13900001111"),
            cust("C", name="王五", phone="13900001111"),
            cust("D", name="赵六"),
        ]
        groups = find_duplicates(customers)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].customer_ids, ["A", "B", "C"])
        self.assertEqual(groups[0].max_score, 1.0)

    def test_no_duplicates(self):
        customers = [cust("A", name="张伟"), cust("B", name="李娜"), cust("C", name="王强")]
        self.assertEqual(find_duplicates(customers), [])

    def test_empty_input(self):
        self.assertEqual(find_duplicates([]), [])

    def test_threshold_validation(self):
        with self.assertRaises(ValueError):
            find_duplicates([], threshold=0)
        with self.assertRaises(ValueError):
            find_duplicates([], threshold=1.5)

    def test_duplicate_ids_rejected(self):
        with self.assertRaises(ValueError):
            find_duplicates([cust("A"), cust("A", name="李四")])

    def test_high_threshold_filters_name_only(self):
        customers = [cust("A"), cust("B")]
        self.assertEqual(find_duplicates(customers, threshold=0.9), [])
        self.assertEqual(len(find_duplicates(customers, threshold=0.8)), 1)


class TestMergePair(unittest.TestCase):
    def test_fill_empty_and_conflicts(self):
        keep = cust("A", company="甲公司", email="a@example.com", tags={"华东"})
        drop = cust("B", company="乙公司", phone="13900001111", tags={"老客户"}, owner="小王")
        merged, audit = merge_pair(keep, drop, at=D)
        self.assertEqual(merged.id, "A")
        self.assertEqual(merged.company, "甲公司")
        self.assertEqual(merged.phone, "13900001111")
        self.assertEqual(merged.owner, "小王")
        self.assertEqual(merged.tags, {"华东", "老客户"})
        self.assertIn("phone", audit.fields_from_drop)
        self.assertTrue(any(c.startswith("company:") for c in audit.conflicts))

    def test_stage_further_along_wins(self):
        keep = cust("A", stage=Stage.LEAD)
        drop = cust("B", stage=Stage.NEGOTIATION)
        merged, audit = merge_pair(keep, drop, at=D)
        self.assertEqual(merged.stage, Stage.NEGOTIATION)
        self.assertIn("stage", audit.fields_from_drop)

    def test_active_stage_beats_lost(self):
        keep = cust("A", stage=Stage.LOST)
        drop = cust("B", stage=Stage.CONTACT)
        merged, _ = merge_pair(keep, drop, at=D)
        self.assertEqual(merged.stage, Stage.CONTACT)

    def test_amount_policies(self):
        keep = cust("A", total_amount=100.0, deal_count=2)
        drop = cust("B", total_amount=150.0, deal_count=1)
        merged_max, _ = merge_pair(keep, drop, amount_policy="max", at=D)
        self.assertEqual(merged_max.total_amount, 150.0)
        self.assertEqual(merged_max.deal_count, 2)
        merged_sum, _ = merge_pair(keep, drop, amount_policy="sum", at=D)
        self.assertEqual(merged_sum.total_amount, 250.0)
        self.assertEqual(merged_sum.deal_count, 3)

    def test_created_at_earliest_and_notes_joined(self):
        keep = cust("A", created_at=date(2026, 3, 1), notes="甲备注")
        drop = cust("B", created_at=date(2026, 1, 15), notes="乙备注")
        merged, _ = merge_pair(keep, drop, at=D)
        self.assertEqual(merged.created_at, date(2026, 1, 15))
        self.assertIn("甲备注", merged.notes)
        self.assertIn("乙备注", merged.notes)

    def test_merge_self_rejected(self):
        c = cust("A")
        with self.assertRaises(ValueError):
            merge_pair(c, c)

    def test_merge_same_id_distinct_records_allowed(self):
        # duplicate CSV rows share an id but are distinct records
        merged, _ = merge_pair(cust("A", tags={"华东"}), cust("A", tags={"老客户"}), at=D)
        self.assertEqual(merged.tags, {"华东", "老客户"})

    def test_bad_policy_rejected(self):
        with self.assertRaises(ValueError):
            merge_pair(cust("A"), cust("B"), amount_policy="avg")


if __name__ == "__main__":
    unittest.main()
