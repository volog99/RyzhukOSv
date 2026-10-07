"""Deterministic composite score for agent evaluations.

The score separates quality, reliability, latency and cost so a cheap but bad
agent cannot win merely by being cheap. Missing quality grades never become a
zero silently: the quality component is marked unavailable and the composite
is calculated from measured components only.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ScoreWeights:
    quality: float = 0.55
    reliability: float = 0.20
    latency: float = 0.10
    cost: float = 0.15

    def __post_init__(self) -> None:
        values = (self.quality, self.reliability, self.latency, self.cost)
        if any(value < 0 for value in values):
            raise ValueError("score weights cannot be negative")
        if sum(values) <= 0:
            raise ValueError("at least one score weight is required")


@dataclass(frozen=True)
class EvaluationScore:
    composite: float
    quality: float | None
    reliability: float
    latency: float
    cost_efficiency: float
    graded: int


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def calculate(
    rows: list[dict], *, weights: ScoreWeights = ScoreWeights()
) -> EvaluationScore:
    if not rows:
        return EvaluationScore(0.0, None, 0.0, 0.0, 0.0, 0)

    answered = [row for row in rows if row.get("answered")]
    graded = [row for row in answered if isinstance(row.get("score"), (int, float))]
    quality = (
        (sum(float(row["score"]) for row in graded) / (10.0 * len(graded)))
        if graded
        else None
    )
    reliability = len(answered) / len(rows)

    times = [max(0, int(row.get("ms") or 0)) for row in answered]
    if times:
        # 0 ms is best; 30 seconds is treated as the lower bound.
        latency = 1.0 - min(1.0, (sum(times) / len(times)) / 30000.0)
    else:
        latency = 0.0

    costs = [max(0.0, float(row.get("costUsd") or 0)) for row in rows]
    avg_cost = sum(costs) / len(costs)
    # <= $0.01/task is full score; $0.10/task or more is zero.
    cost_efficiency = 1.0 - min(1.0, avg_cost / 0.10)

    components = [
        (weights.quality, quality),
        (weights.reliability, reliability),
        (weights.latency, latency),
        (weights.cost, cost_efficiency),
    ]
    available_weight = sum(weight for weight, value in components if value is not None)
    composite = (
        sum(weight * value for weight, value in components if value is not None)
        / available_weight
    )
    return EvaluationScore(
        round(composite, 4),
        None if quality is None else round(quality, 4),
        round(reliability, 4),
        round(latency, 4),
        round(cost_efficiency, 4),
        len(graded),
    )
