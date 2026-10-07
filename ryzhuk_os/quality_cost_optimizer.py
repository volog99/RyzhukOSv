"""Quality-first model selection with explicit cost awareness."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ModelCandidate:
    model_id: str
    provider: str
    quality: float
    cost_per_1k: float
    latency: float = 0.0
    available: bool = True


@dataclass(frozen=True)
class OptimizationRequest:
    minimum_quality: float = 0.8
    max_cost_per_1k: float | None = None
    preferred_provider: str = ""
    require_diverse_provider: str = ""


class QualityCostOptimizer:
    def choose(
        self, request: OptimizationRequest, candidates: list[ModelCandidate]
    ) -> ModelCandidate:
        eligible = [
            candidate
            for candidate in candidates
            if candidate.available and candidate.quality >= request.minimum_quality
        ]
        if request.max_cost_per_1k is not None:
            eligible = [
                candidate
                for candidate in eligible
                if candidate.cost_per_1k <= request.max_cost_per_1k
            ]
        if request.require_diverse_provider:
            eligible = [
                candidate
                for candidate in eligible
                if candidate.provider != request.require_diverse_provider
            ]
        if not eligible:
            raise ValueError("no model meets the required quality/policy")
        return min(
            eligible,
            key=lambda candidate: (
                candidate.cost_per_1k,
                candidate.latency,
                -candidate.quality,
            ),
        )

    @staticmethod
    def needs_escalation(actual_quality: float, required_quality: float) -> bool:
        return actual_quality < required_quality
