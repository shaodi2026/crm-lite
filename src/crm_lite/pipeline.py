"""Pipeline flow analytics and weighted revenue forecast.

Definitions (documented for reproducibility):

- A customer's *ever-reached index* is the highest pipeline index
  among: its current stage, every transition ``to_stage``, and every
  transition ``from_stage``. A lost customer with no recorded
  transitions has ever-reached index 0 (every lost customer entered as
  a lead). Customers imported directly at a later stage therefore
  count as having entered that stage and all earlier ones.
- ``entered[stage]`` = customers with ever-reached index >= the
  stage's index. ``historical_conversion[stage]`` =
  entered[stage] / entered[previous stage] (lead = 1.0 when total > 0).
  Unlike the snapshot funnel in :mod:`crm_lite.funnel`, this uses the
  recorded transition history, so a customer who reached negotiation
  and then regressed still counts as having entered negotiation.
- *Dwell*: a stage spell starts at ``created_at`` (initial stage =
  first transition's ``from_stage``, else current stage) or at a
  transition into the stage, and ends at the next transition.
  ``completed_avg_dwell`` averages finished spells;
  ``current_avg_dwell`` averages (today - entered) over current
  occupants, clamped at 0 for future entry dates.
- *Loss points*: transitions into ``lost`` grouped by ``from_stage``;
  lost customers without any transition count under ``unknown``.
- *Bottleneck*: the pipeline stage (excluding lead) with the lowest
  historical conversion; ties break toward the longest current dwell.

Forecast: ``weighted = sum(expected_amount * p[stage])`` over
pipeline customers, computed with ``Decimal`` and quantized to cents.
Default probabilities: lead 0.05, contact 0.15, opportunity 0.35,
negotiation 0.65. Won revenue (``total_amount`` of won customers) is
reported separately as realized; ``projected_total = weighted +
realized``. Customers in the pipeline with ``expected_amount == 0``
contribute 0 and are counted in ``missing_expected`` so the gap is
visible. The forecast is an estimate, not a promise.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from .models import PIPELINE, Customer, Stage, StageTransition

CENT = Decimal("0.01")

DEFAULT_PROBABILITIES: dict[Stage, Decimal] = {
    Stage.LEAD: Decimal("0.05"),
    Stage.CONTACT: Decimal("0.15"),
    Stage.OPPORTUNITY: Decimal("0.35"),
    Stage.NEGOTIATION: Decimal("0.65"),
    Stage.WON: Decimal("1"),
    Stage.LOST: Decimal("0"),
}


def _transitions_by_customer(transitions: list[StageTransition]) -> dict[str, list[StageTransition]]:
    by_customer: dict[str, list[StageTransition]] = {}
    for t in transitions:
        by_customer.setdefault(t.customer_id, []).append(t)
    for items in by_customer.values():
        items.sort(key=lambda t: (t.changed_at, t.id))
    return by_customer


def ever_reached_index(customer: Customer, transitions: list[StageTransition]) -> int:
    stages = {customer.stage}
    for t in transitions:
        if t.customer_id == customer.id:
            stages.add(t.from_stage)
            stages.add(t.to_stage)
    indices = [PIPELINE.index(s) for s in stages if s in PIPELINE]
    return max(indices) if indices else 0


def stage_entered_at(customer: Customer, transitions: list[StageTransition]) -> date:
    """When the customer entered its current stage, per history."""
    entries = [
        t.changed_at for t in transitions
        if t.customer_id == customer.id and t.to_stage == customer.stage
    ]
    if entries:
        return max(entries)
    return customer.stage_entered_at or customer.created_at


@dataclass
class StageFlow:
    stage: Stage
    current_count: int
    entered: int
    historical_conversion: float
    current_avg_dwell: float
    current_median_dwell: float
    completed_avg_dwell: float
    completed_spells: int
    lost_from: int


@dataclass
class PipelineReport:
    total: int
    stages: list[StageFlow]
    loss_points: dict[str, int]  # from_stage value or "unknown" -> count
    transition_matrix: dict[tuple[Stage, Stage], int]
    bottleneck: Stage | None

    def format_table(self) -> str:
        lines = ["stage        current  entered  hist_conv  dwell_now  dwell_done  lost_from"]
        for flow in self.stages:
            lines.append(
                f"{flow.stage.value:<12} {flow.current_count:>7}  {flow.entered:>7}  "
                f"{flow.historical_conversion:>9.2%}  {flow.current_avg_dwell:>9.1f}  "
                f"{flow.completed_avg_dwell:>10.1f}  {flow.lost_from:>9}"
            )
        lines.append(f"total={self.total}")
        losses = ", ".join(f"{k}={v}" for k, v in sorted(self.loss_points.items())) or "none"
        lines.append(f"loss_points: {losses}")
        lines.append(f"bottleneck: {self.bottleneck.value if self.bottleneck else 'none'}")
        return "\n".join(lines)


def pipeline_report(
    customers: list[Customer],
    transitions: list[StageTransition],
    today: date,
) -> PipelineReport:
    by_customer = _transitions_by_customer(transitions)
    total = len(customers)

    entered: dict[Stage, int] = {s: 0 for s in PIPELINE}
    for c in customers:
        idx = ever_reached_index(c, by_customer.get(c.id, []))
        for stage in PIPELINE[: idx + 1]:
            entered[stage] += 1

    conversion: dict[Stage, float] = {Stage.LEAD: 1.0 if total > 0 else 0.0}
    for i in range(1, len(PIPELINE)):
        prev, cur = PIPELINE[i - 1], PIPELINE[i]
        conversion[cur] = entered[cur] / entered[prev] if entered[prev] else 0.0

    current_dwells: dict[Stage, list[int]] = {s: [] for s in PIPELINE}
    completed_dwells: dict[Stage, list[int]] = {s: [] for s in PIPELINE}
    current_counts: dict[Stage, int] = {s: 0 for s in Stage}
    for c in customers:
        current_counts[c.stage] += 1
        history = by_customer.get(c.id, [])
        if c.stage in PIPELINE:
            entered_at = stage_entered_at(c, history)
            current_dwells[c.stage].append(max(0, (today - entered_at).days))
        # completed spells
        if history:
            spell_stage = history[0].from_stage
            spell_start = c.created_at
            for t in history:
                if spell_stage in PIPELINE:
                    completed_dwells[spell_stage].append(max(0, (t.changed_at - spell_start).days))
                spell_stage = t.to_stage
                spell_start = t.changed_at

    matrix: dict[tuple[Stage, Stage], int] = {}
    loss_points: dict[str, int] = {}
    for t in transitions:
        matrix[(t.from_stage, t.to_stage)] = matrix.get((t.from_stage, t.to_stage), 0) + 1
        if t.to_stage == Stage.LOST:
            loss_points[t.from_stage.value] = loss_points.get(t.from_stage.value, 0) + 1
    for c in customers:
        if c.stage == Stage.LOST and not any(
            t.to_stage == Stage.LOST for t in by_customer.get(c.id, [])
        ):
            loss_points["unknown"] = loss_points.get("unknown", 0) + 1

    flows: list[StageFlow] = []
    for stage in PIPELINE:
        now_dwells = current_dwells[stage]
        done_dwells = completed_dwells[stage]
        flows.append(StageFlow(
            stage=stage,
            current_count=current_counts[stage],
            entered=entered[stage],
            historical_conversion=conversion[stage],
            current_avg_dwell=sum(now_dwells) / len(now_dwells) if now_dwells else 0.0,
            current_median_dwell=float(statistics.median(now_dwells)) if now_dwells else 0.0,
            completed_avg_dwell=sum(done_dwells) / len(done_dwells) if done_dwells else 0.0,
            completed_spells=len(done_dwells),
            lost_from=loss_points.get(stage.value, 0),
        ))

    bottleneck: Stage | None = None
    if total > 0:
        candidates = flows[1:]  # exclude lead
        bottleneck = min(
            candidates,
            key=lambda f: (f.historical_conversion, -f.current_avg_dwell),
        ).stage
    return PipelineReport(
        total=total,
        stages=flows,
        loss_points=loss_points,
        transition_matrix=matrix,
        bottleneck=bottleneck,
    )


@dataclass
class StageForecast:
    stage: Stage
    count: int
    unweighted: Decimal
    weighted: Decimal


@dataclass
class Forecast:
    weighted_pipeline: Decimal
    unweighted_pipeline: Decimal
    realized_won: Decimal
    projected_total: Decimal
    missing_expected: int
    by_stage: list[StageForecast] = field(default_factory=list)

    def format_table(self) -> str:
        lines = ["stage        count  unweighted  weighted"]
        for row in self.by_stage:
            lines.append(f"{row.stage.value:<12} {row.count:>5}  {row.unweighted:>10}  {row.weighted:>8}")
        lines.append(f"weighted_pipeline={self.weighted_pipeline} unweighted_pipeline={self.unweighted_pipeline}")
        lines.append(f"realized_won={self.realized_won} projected_total={self.projected_total}")
        lines.append(f"missing_expected={self.missing_expected} (pipeline customers with no expected_amount; counted as 0)")
        lines.append("note: forecast is a probability-weighted estimate, not a guarantee")
        return "\n".join(lines)


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT)


def revenue_forecast(
    customers: list[Customer],
    probabilities: dict[Stage, Decimal] | None = None,
) -> Forecast:
    probs = dict(DEFAULT_PROBABILITIES)
    if probabilities is not None:
        for stage, p in probabilities.items():
            dec = p if isinstance(p, Decimal) else Decimal(str(p))
            if dec < 0 or dec > 1:
                raise ValueError(f"probability for {stage.value} must be within [0, 1], got {dec}")
            probs[stage] = dec
    by_stage: dict[Stage, StageForecast] = {
        s: StageForecast(stage=s, count=0, unweighted=Decimal("0"), weighted=Decimal("0"))
        for s in PIPELINE
    }
    realized = Decimal("0")
    missing = 0
    for c in customers:
        if c.stage == Stage.WON:
            realized += c.total_amount_decimal
            by_stage[Stage.WON].count += 1
            continue
        if c.stage == Stage.LOST:
            continue
        row = by_stage[c.stage]
        row.count += 1
        expected = c.expected_amount_decimal
        if expected == 0:
            missing += 1
        row.unweighted += expected
        row.weighted += expected * probs[c.stage]
    rows = []
    for stage in PIPELINE:
        row = by_stage[stage]
        rows.append(StageForecast(
            stage=stage,
            count=row.count,
            unweighted=_money(row.unweighted),
            weighted=_money(row.weighted),
        ))
    # Totals are quantized once from the exact sums; per-stage rows are
    # rounded to cents for display and may differ from the total by a
    # cent in aggregate.
    weighted_total = _money(sum(
        (by_stage[s].weighted for s in PIPELINE if s != Stage.WON), Decimal("0")))
    unweighted_total = _money(sum(
        (by_stage[s].unweighted for s in PIPELINE if s != Stage.WON), Decimal("0")))
    realized = _money(realized)
    return Forecast(
        weighted_pipeline=weighted_total,
        unweighted_pipeline=unweighted_total,
        realized_won=realized,
        projected_total=_money(weighted_total + realized),
        missing_expected=missing,
        by_stage=rows,
    )
