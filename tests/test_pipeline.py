import unittest
from datetime import date
from decimal import Decimal

from crm_lite import (
    CRMStore,
    Customer,
    Stage,
    StageTransition,
    ever_reached_index,
    pipeline_report,
    revenue_forecast,
)

TODAY = date(2026, 12, 9)


def cust(cid, stage, created=date(2026, 11, 1), **kw):
    return Customer(id=cid, name=cid, stage=stage, created_at=created, **kw)


def trans(tid, cid, frm, to, at):
    return StageTransition(id=tid, customer_id=cid, from_stage=frm, to_stage=to, changed_at=at)


class TestPipelineReport(unittest.TestCase):
    def build(self):
        customers = [
            cust("C1", Stage.WON),
            cust("C2", Stage.NEGOTIATION),
            cust("C3", Stage.CONTACT),
            cust("C4", Stage.LOST),
            cust("C5", Stage.LEAD),
        ]
        transitions = [
            trans("T1", "C1", Stage.LEAD, Stage.CONTACT, date(2026, 11, 5)),
            trans("T2", "C1", Stage.CONTACT, Stage.OPPORTUNITY, date(2026, 11, 10)),
            trans("T3", "C1", Stage.OPPORTUNITY, Stage.NEGOTIATION, date(2026, 11, 15)),
            trans("T4", "C1", Stage.NEGOTIATION, Stage.WON, date(2026, 11, 20)),
            trans("T5", "C2", Stage.LEAD, Stage.CONTACT, date(2026, 11, 6)),
            trans("T6", "C2", Stage.CONTACT, Stage.OPPORTUNITY, date(2026, 11, 12)),
            trans("T7", "C2", Stage.OPPORTUNITY, Stage.NEGOTIATION, date(2026, 11, 25)),
            trans("T8", "C3", Stage.LEAD, Stage.CONTACT, date(2026, 12, 1)),
            trans("T9", "C4", Stage.LEAD, Stage.CONTACT, date(2026, 11, 8)),
            trans("T10", "C4", Stage.CONTACT, Stage.LOST, date(2026, 11, 18)),
        ]
        return customers, transitions

    def test_entered_and_conversion(self):
        customers, transitions = self.build()
        r = pipeline_report(customers, transitions, TODAY)
        entered = {f.stage: f.entered for f in r.stages}
        self.assertEqual(entered[Stage.LEAD], 5)
        self.assertEqual(entered[Stage.CONTACT], 4)
        self.assertEqual(entered[Stage.OPPORTUNITY], 2)
        self.assertEqual(entered[Stage.NEGOTIATION], 2)
        self.assertEqual(entered[Stage.WON], 1)
        conv = {f.stage: f.historical_conversion for f in r.stages}
        self.assertAlmostEqual(conv[Stage.CONTACT], 4 / 5)
        self.assertAlmostEqual(conv[Stage.OPPORTUNITY], 2 / 4)
        self.assertAlmostEqual(conv[Stage.WON], 1 / 2)

    def test_regression_still_counts_as_entered(self):
        customers = [cust("C1", Stage.CONTACT)]
        transitions = [
            trans("T1", "C1", Stage.LEAD, Stage.OPPORTUNITY, date(2026, 11, 5)),
            trans("T2", "C1", Stage.OPPORTUNITY, Stage.CONTACT, date(2026, 11, 20)),
        ]
        self.assertEqual(ever_reached_index(customers[0], transitions), 2)
        r = pipeline_report(customers, transitions, TODAY)
        entered = {f.stage: f.entered for f in r.stages}
        self.assertEqual(entered[Stage.OPPORTUNITY], 1)

    def test_dwell_current_and_completed(self):
        customers, transitions = self.build()
        r = pipeline_report(customers, transitions, TODAY)
        flows = {f.stage: f for f in r.stages}
        # C3 entered contact on 2026-12-01 -> 8 days by 2026-12-09
        self.assertEqual(flows[Stage.CONTACT].current_avg_dwell, 8.0)
        # completed lead spells: C1 4d, C2 5d, C3 30d, C4 7d -> avg 11.5
        self.assertEqual(flows[Stage.LEAD].completed_spells, 4)
        self.assertAlmostEqual(flows[Stage.LEAD].completed_avg_dwell, 11.5)

    def test_loss_points_and_matrix(self):
        customers, transitions = self.build()
        r = pipeline_report(customers, transitions, TODAY)
        self.assertEqual(r.loss_points, {"contact": 1})
        self.assertEqual(r.transition_matrix[(Stage.CONTACT, Stage.LOST)], 1)
        self.assertEqual(r.transition_matrix[(Stage.LEAD, Stage.CONTACT)], 4)

    def test_lost_without_transition_counts_unknown(self):
        r = pipeline_report([cust("C1", Stage.LOST)], [], TODAY)
        self.assertEqual(r.loss_points, {"unknown": 1})

    def test_bottleneck_is_lowest_conversion(self):
        # 3 customers go all the way to won, 4 stall at contact, 1 at lead:
        # conversions contact 7/8, opportunity 3/7, negotiation 1, won 1.
        customers = [cust(f"W{i}", Stage.WON) for i in range(3)]
        customers += [cust(f"C{i}", Stage.CONTACT) for i in range(4)]
        customers += [cust("L0", Stage.LEAD)]
        transitions = []
        tid = 0
        for i in range(3):
            for frm, to in [(Stage.LEAD, Stage.CONTACT), (Stage.CONTACT, Stage.OPPORTUNITY),
                            (Stage.OPPORTUNITY, Stage.NEGOTIATION), (Stage.NEGOTIATION, Stage.WON)]:
                tid += 1
                transitions.append(trans(f"T{tid}", f"W{i}", frm, to, date(2026, 11, 10)))
        for i in range(4):
            tid += 1
            transitions.append(trans(f"T{tid}", f"C{i}", Stage.LEAD, Stage.CONTACT, date(2026, 11, 10)))
        r = pipeline_report(customers, transitions, TODAY)
        self.assertEqual(r.bottleneck, Stage.OPPORTUNITY)

    def test_empty(self):
        r = pipeline_report([], [], TODAY)
        self.assertEqual(r.total, 0)
        self.assertIsNone(r.bottleneck)
        self.assertIn("total=0", r.format_table())

    def test_imported_at_stage_counts_earlier_stages(self):
        r = pipeline_report([cust("C1", Stage.WON)], [], TODAY)
        entered = {f.stage: f.entered for f in r.stages}
        self.assertEqual(entered[Stage.LEAD], 1)
        self.assertEqual(entered[Stage.WON], 1)


class TestForecast(unittest.TestCase):
    def build(self):
        return [
            cust("C1", Stage.LEAD, expected_amount=10000.0),
            cust("C2", Stage.NEGOTIATION, expected_amount=20000.0),
            cust("C3", Stage.CONTACT, expected_amount=0.0),
            cust("C4", Stage.WON, total_amount=50000.0, deal_count=1),
            cust("C5", Stage.LOST, expected_amount=99999.0),
        ]

    def test_weighted_forecast_decimal(self):
        f = revenue_forecast(self.build())
        # 10000*0.05 + 20000*0.65 = 500 + 13000
        self.assertEqual(f.weighted_pipeline, Decimal("13500.00"))
        self.assertEqual(f.unweighted_pipeline, Decimal("30000.00"))
        self.assertEqual(f.realized_won, Decimal("50000.00"))
        self.assertEqual(f.projected_total, Decimal("63500.00"))
        self.assertEqual(f.missing_expected, 1)

    def test_lost_excluded(self):
        f = revenue_forecast([cust("C5", Stage.LOST, expected_amount=99999.0)])
        self.assertEqual(f.weighted_pipeline, Decimal("0.00"))
        self.assertEqual(f.missing_expected, 0)

    def test_custom_probabilities(self):
        f = revenue_forecast(self.build(), probabilities={Stage.LEAD: Decimal("0.5")})
        self.assertEqual(f.weighted_pipeline, Decimal("18000.00"))

    def test_probability_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            revenue_forecast([], probabilities={Stage.LEAD: Decimal("1.5")})
        with self.assertRaises(ValueError):
            revenue_forecast([], probabilities={Stage.LEAD: Decimal("-0.1")})

    def test_empty_forecast(self):
        f = revenue_forecast([])
        self.assertEqual(f.projected_total, Decimal("0.00"))
        self.assertIn("estimate", f.format_table())

    def test_cent_quantization(self):
        f = revenue_forecast([cust("C1", Stage.LEAD, expected_amount=333.33)])
        self.assertEqual(f.weighted_pipeline, Decimal("16.67"))


class TestStoreStageFlow(unittest.TestCase):
    def test_change_stage_records_transition(self):
        s = CRMStore()
        s.add_customer(cust("C1", Stage.LEAD, created=date(2026, 12, 1)))
        t = s.change_stage("C1", Stage.CONTACT, at=date(2026, 12, 5), note="已电话沟通")
        self.assertEqual(s.get_customer("C1").stage, Stage.CONTACT)
        self.assertEqual(s.get_customer("C1").stage_entered_at, date(2026, 12, 5))
        self.assertEqual(t.from_stage, Stage.LEAD)
        self.assertEqual(len(s.list_transitions("C1")), 1)

    def test_illegal_transitions_rejected(self):
        s = CRMStore()
        s.add_customer(cust("C1", Stage.WON))
        with self.assertRaises(ValueError):
            s.change_stage("C1", Stage.LEAD)
        s.add_customer(cust("C2", Stage.LOST))
        with self.assertRaises(ValueError):
            s.change_stage("C2", Stage.CONTACT)
        s.change_stage("C2", Stage.LEAD)  # reopen is allowed
        self.assertEqual(s.get_customer("C2").stage, Stage.LEAD)

    def test_same_stage_rejected(self):
        s = CRMStore()
        s.add_customer(cust("C1", Stage.LEAD))
        with self.assertRaises(ValueError):
            s.change_stage("C1", Stage.LEAD)

    def test_stage_change_before_entry_rejected(self):
        s = CRMStore()
        s.add_customer(cust("C1", Stage.LEAD, created=date(2026, 12, 5)))
        with self.assertRaises(ValueError):
            s.change_stage("C1", Stage.CONTACT, at=date(2026, 12, 1))

    def test_update_customer_stage_is_validated(self):
        s = CRMStore()
        s.add_customer(cust("C1", Stage.WON))
        with self.assertRaises(ValueError):
            s.update_customer("C1", stage="lead")
        self.assertEqual(s.get_customer("C1").stage, Stage.WON)


if __name__ == "__main__":
    unittest.main()
