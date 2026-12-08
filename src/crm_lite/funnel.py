"""Sales funnel statistics.

Definition (documented for reproducibility):
- Pipeline order: lead -> contact -> opportunity -> negotiation -> won.
  ``lost`` is a terminal side state, counted separately.
- ``counts[stage]`` = customers currently in that stage.
- ``reached[stage]`` = customers currently in that stage or any later
  pipeline stage. ``reached[lead]`` = total customers (including lost,
  because every lost customer entered as a lead).
  ``reached[contact]`` excludes lost (their exit stage is unknown).
- ``conversion[stage]`` = reached[stage] / reached[previous stage],
  with conversion[lead] = 1.0 when total > 0, else 0.0.
- ``share[stage]`` = counts[stage] / total.
- ``won_rate`` = counts[won] / total; ``lost_rate`` = counts[lost] / total.
All rates are 0.0 when total is 0.
"""
from __future__ import annotations

from dataclasses import dataclass

from .models import PIPELINE, Customer, Stage


@dataclass
class FunnelResult:
    total: int
    counts: dict[Stage, int]
    reached: dict[Stage, int]
    conversion: dict[Stage, float]
    share: dict[Stage, float]
    won_rate: float
    lost_rate: float

    def format_table(self) -> str:
        lines = ["stage        count  reached  conversion  share"]
        for stage in PIPELINE:
            lines.append(
                f"{stage.value:<12} {self.counts[stage]:>5}  {self.reached[stage]:>7}  "
                f"{self.conversion[stage]:>10.2%}  {self.share[stage]:>5.1%}"
            )
        lines.append(
            f"{'lost':<12} {self.counts[Stage.LOST]:>5}  {'-':>7}  {'-':>10}  {self.share[Stage.LOST]:>5.1%}"
        )
        lines.append(f"total={self.total} won_rate={self.won_rate:.2%} lost_rate={self.lost_rate:.2%}")
        return "\n".join(lines)


def funnel_stats(customers: list[Customer]) -> FunnelResult:
    total = len(customers)
    counts: dict[Stage, int] = {s: 0 for s in Stage}
    for c in customers:
        counts[c.stage] += 1

    reached: dict[Stage, int] = {}
    # reached[lead] = total; for later stages sum pipeline tail
    reached[Stage.LEAD] = total
    for idx, stage in enumerate(PIPELINE):
        if stage == Stage.LEAD:
            continue
        reached[stage] = sum(counts[s] for s in PIPELINE[idx:])

    conversion: dict[Stage, float] = {}
    conversion[Stage.LEAD] = 1.0 if total > 0 else 0.0
    for idx, stage in enumerate(PIPELINE):
        if idx == 0:
            continue
        prev = PIPELINE[idx - 1]
        denom = reached[prev]
        conversion[stage] = (reached[stage] / denom) if denom > 0 else 0.0

    share: dict[Stage, float] = {
        s: (counts[s] / total if total > 0 else 0.0) for s in Stage
    }
    won_rate = counts[Stage.WON] / total if total > 0 else 0.0
    lost_rate = counts[Stage.LOST] / total if total > 0 else 0.0
    return FunnelResult(
        total=total,
        counts=counts,
        reached=reached,
        conversion=conversion,
        share=share,
        won_rate=won_rate,
        lost_rate=lost_rate,
    )
