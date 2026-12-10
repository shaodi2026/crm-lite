import unittest
from datetime import date, timedelta

from crm_lite import (
    CRMStore,
    Customer,
    Enrollment,
    SequencePlan,
    SequenceStep,
    Stage,
    due_steps,
    format_due_steps,
    render_template,
)

START = date(2026, 12, 1)


def make_plan():
    return SequencePlan(id="P1", name="新客跟进", steps=[
        SequenceStep(0, "wechat", "你好{name}，我是{owner}，发你一份{company}的资料"),
        SequenceStep(3, "phone", "电话回访{name}"),
        SequenceStep(7, "email", "邮件跟进{name}"),
    ])


def make_store():
    s = CRMStore()
    s.add_customer(Customer(id="C1", name="张伟", company="云帆贸易", owner="小王", created_at=START))
    s.add_customer(Customer(id="C2", name="李娜", created_at=START))
    s.add_plan(make_plan())
    return s


class TestPlanValidation(unittest.TestCase):
    def test_offsets_must_increase(self):
        with self.assertRaises(ValueError):
            SequencePlan(id="P", name="x", steps=[
                SequenceStep(3, "phone", "a"), SequenceStep(3, "phone", "b")])
        with self.assertRaises(ValueError):
            SequencePlan(id="P", name="x", steps=[
                SequenceStep(5, "phone", "a"), SequenceStep(1, "phone", "b")])

    def test_empty_plan_rejected(self):
        with self.assertRaises(ValueError):
            SequencePlan(id="P", name="x", steps=[])

    def test_negative_offset_rejected(self):
        with self.assertRaises(ValueError):
            SequenceStep(-1, "phone", "a")

    def test_unknown_placeholder_rejected(self):
        with self.assertRaises(ValueError):
            SequenceStep(0, "phone", "你好{customer_name}")

    def test_empty_template_rejected(self):
        with self.assertRaises(ValueError):
            SequenceStep(0, "phone", "  ")

    def test_render_template(self):
        c = Customer(id="C1", name="张伟", company="云帆", owner="小王", created_at=START)
        self.assertEqual(render_template("你好{name}，{owner}问候{company}", c), "你好张伟，小王问候云帆")
        c2 = Customer(id="C2", name="李娜", created_at=START)
        self.assertEqual(render_template("{owner}致电{name}", c2), "我致电李娜")


class TestEnrollmentFlow(unittest.TestCase):
    def test_enroll_and_due_queue(self):
        s = make_store()
        e = s.enroll("C1", "P1", started_at=START)
        due = s.due_sequence_steps(START)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0].step_index, 0)
        self.assertEqual(due[0].overdue_days, 0)
        self.assertIn("张伟", due[0].text)
        # step 2 not due yet without horizon
        self.assertEqual(len(s.due_sequence_steps(START + timedelta(days=2))), 1)
        self.assertEqual(s.due_sequence_steps(START + timedelta(days=2))[0].overdue_days, 2)

    def test_complete_step_records_followup_and_advances(self):
        s = make_store()
        e = s.enroll("C1", "P1", started_at=START)
        f = s.complete_step(e.id, at=START)
        self.assertEqual(f.channel, "wechat")
        self.assertEqual(f.next_date, START + timedelta(days=3))
        self.assertEqual(s.list_followups("C1")[0].id, f.id)
        due = s.due_sequence_steps(START + timedelta(days=3))
        self.assertEqual(due[0].step_index, 1)
        s.complete_step(e.id, at=START + timedelta(days=3))
        last = s.complete_step(e.id, at=START + timedelta(days=7))
        self.assertIsNone(last.next_date)
        self.assertEqual(s.get_enrollment(e.id).status, "completed")
        self.assertEqual(s.due_sequence_steps(START + timedelta(days=30)), [])

    def test_complete_finished_enrollment_rejected(self):
        s = make_store()
        e = s.enroll("C1", "P1", started_at=START)
        for i in range(3):
            s.complete_step(e.id, at=START + timedelta(days=i * 3))
        with self.assertRaises(ValueError):
            s.complete_step(e.id, at=START + timedelta(days=9))

    def test_duplicate_active_enrollment_rejected(self):
        s = make_store()
        s.enroll("C1", "P1", started_at=START)
        with self.assertRaises(ValueError):
            s.enroll("C1", "P1", started_at=START)
        s.enroll("C2", "P1", started_at=START)  # different customer is fine

    def test_enroll_lost_customer_rejected(self):
        s = make_store()
        s.add_customer(Customer(id="C9", name="流失客", stage=Stage.LOST, created_at=START))
        with self.assertRaises(ValueError):
            s.enroll("C9", "P1", started_at=START)

    def test_enroll_unknown_customer_or_plan(self):
        s = make_store()
        with self.assertRaises(KeyError):
            s.enroll("ghost", "P1")
        with self.assertRaises(KeyError):
            s.enroll("C1", "ghost")

    def test_cancel_enrollment(self):
        s = make_store()
        e = s.enroll("C1", "P1", started_at=START)
        s.cancel_enrollment(e.id)
        self.assertEqual(s.due_sequence_steps(START), [])
        with self.assertRaises(ValueError):
            s.cancel_enrollment(e.id)
        # re-enroll after cancel is allowed
        s.enroll("C1", "P1", started_at=START)

    def test_complete_before_start_rejected(self):
        s = make_store()
        e = s.enroll("C1", "P1", started_at=START)
        with self.assertRaises(ValueError):
            s.complete_step(e.id, at=START - timedelta(days=1))

    def test_horizon_includes_future_steps(self):
        s = make_store()
        s.enroll("C1", "P1", started_at=START)
        s.complete_step(s.list_enrollments()[0].id, at=START)
        due = s.due_sequence_steps(START, horizon_days=5)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0].overdue_days, -3)

    def test_format_due_steps(self):
        self.assertEqual(format_due_steps([]), "no sequence steps due")
        s = make_store()
        s.enroll("C1", "P1", started_at=START)
        text = format_due_steps(s.due_sequence_steps(START))
        self.assertIn("[wechat]", text)
        self.assertIn("due today", text)


class TestDueStepsFunction(unittest.TestCase):
    def test_missing_plan_raises(self):
        e = Enrollment(id="E1", customer_id="C1", plan_id="ghost", started_at=START)
        c = Customer(id="C1", name="张伟", created_at=START)
        with self.assertRaises(KeyError):
            due_steps([e], {}, {"C1": c}, START)

    def test_enrollment_completed_steps_must_be_prefix(self):
        with self.assertRaises(ValueError):
            Enrollment(id="E1", customer_id="C1", plan_id="P1", started_at=START,
                       completed_steps=[1])


if __name__ == "__main__":
    unittest.main()
