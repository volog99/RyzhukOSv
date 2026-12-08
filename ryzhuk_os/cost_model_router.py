"""Cost-aware model routing for multi-agent work orders.

This module composes the existing Model Gateway, model_routing, pricing and
Cost Governor. It owns no model catalog and never calculates provider prices
itself. Its job is to turn a work request into an auditable model choice and,
when necessary, try cheaper/allowed fallbacks before execution.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from math import isfinite
from typing import Any

from . import pricing
from .agent_message_bus import AgentMessage, AgentMessageBus
from .contracts.work_order import DataClassification
from .cost_governor import GovernorRequest, estimate
from .model_gateway import Gateway
from .model_routing import CostMode, FreePolicy, RouteRequest, RoutingDecision, route


@dataclass(frozen=True)
class ModelRouteRequest:
    project_id: str
    task_id: str
    agent_id: str
    alias: str
    role: str
    estimated_tokens_in: int = 800
    estimated_tokens_out: int = 400
    budget_usd: Decimal | None = None
    max_price_per_1k: Decimal | None = None
    max_context_tokens: int = 0
    risk: Any = None
    free_policy: FreePolicy = FreePolicy.PREFER_FREE
    cost_mode: CostMode = CostMode.BUDGET_PROTETTO
    priority: str = "normal"
    mission_spent_usd: float = 0.0
    current_provider: str = ""
    current_model: str = ""
    reason: str = ""
    escalation_only: bool = False
    data_classification: DataClassification = DataClassification.INTERNAL

    def __post_init__(self) -> None:
        for name in ("project_id", "task_id", "agent_id", "alias", "role"):
            if not getattr(self, name).strip():
                raise ValueError(name + " is required")
        if self.estimated_tokens_in < 0 or self.estimated_tokens_out < 0:
            raise ValueError("estimated token counts cannot be negative")
        for name in ("budget_usd", "max_price_per_1k"):
            amount = getattr(self, name)
            if amount is not None and (not Decimal(str(amount)).is_finite() or amount < 0):
                raise ValueError(f"{name} must be finite and non-negative")
        if not isfinite(self.mission_spent_usd) or self.mission_spent_usd < 0:
            raise ValueError("mission_spent_usd must be finite and non-negative")
        if self.max_context_tokens < 0:
            raise ValueError("max_context_tokens cannot be negative")
        if self.priority not in {"low", "normal", "high", "urgent"}:
            raise ValueError("unknown priority: " + self.priority)


@dataclass(frozen=True)
class ModelRouteDecision:
    chosen: RoutingDecision
    estimated_cost_usd: Decimal
    governor_decision: str
    governor_reason: str
    fallbacks_considered: tuple[str, ...]
    warning_message_id: str = ""

    @property
    def allowed(self) -> bool:
        return self.governor_decision == "allow"


class CostModelRouter:
    """Routes one work request through the existing catalog and cost guard."""

    def __init__(self, gateway: Gateway, bus: AgentMessageBus | None = None):
        self.gateway = gateway
        self.bus = bus

    def choose(
        self,
        request: ModelRouteRequest,
        *,
        store: Any,
        ready: tuple[str, ...] | None = None,
    ) -> ModelRouteDecision:
        route_request = RouteRequest(
            alias=request.alias,
            role=request.role,
            risk=(
                request.risk
                if request.risk is not None
                else self._risk_for_priority(request.priority)
            ),
            free_policy=request.free_policy,
            max_price_per_1k=request.max_price_per_1k,
            data_classification=request.data_classification,
            context_required=max(
                request.max_context_tokens,
                request.estimated_tokens_in + request.estimated_tokens_out,
            ),
            cost_mode=CostMode.ZERO_BUDGET if request.budget_usd == 0 else request.cost_mode,
            purpose="",
        )
        initial = route(route_request, gateway=self.gateway, ready=ready)
        candidates = (initial.chosen_id,) + tuple(
            item for item in initial.alternatives if item != initial.chosen_id
        )
        if request.escalation_only:
            if not request.current_model or not request.current_provider:
                return ModelRouteDecision(
                    chosen=initial,
                    estimated_cost_usd=Decimal("0"),
                    governor_decision="deny",
                    governor_reason="escalation requires current provider/model",
                    fallbacks_considered=tuple(),
                )
            candidates = tuple(
                model_id
                for model_id in candidates
                if self._is_more_expensive_than_current(
                    request.current_provider,
                    request.current_model,
                    self._entry(model_id).provider,
                    self._entry(model_id).model_id,
                )
            )
            if not candidates:
                return ModelRouteDecision(
                    chosen=initial,
                    estimated_cost_usd=Decimal("0"),
                    governor_decision="deny",
                    governor_reason="no more expensive candidate available for escalation",
                    fallbacks_considered=tuple(),
                )

        considered: list[str] = []
        selected: RoutingDecision | None = None
        selected_cost = Decimal("0")
        governor_decision = "deny"
        governor_reason = "no candidate passed the cost governor"

        for model_id in candidates:
            entry = self._entry(model_id)
            considered.append(model_id)
            provider = entry.provider
            if not entry.free and pricing.rates(provider, entry.model_id) is None:
                provider = provider.lower()
                if pricing.rates(provider, entry.model_id) is None:
                    governor_reason = "no confirmed price for " + entry.model_id
                    continue
            governor_request = GovernorRequest(
                provider=provider,
                model=entry.model_id,
                estimated_tokens_in=request.estimated_tokens_in,
                estimated_tokens_out=request.estimated_tokens_out,
                escalated=(
                    bool(request.current_model)
                    and self._is_more_expensive_than_current(
                        request.current_provider,
                        request.current_model,
                        entry.provider,
                        entry.model_id,
                    )
                ),
                reason=request.reason,
                mission_spent_usd=request.mission_spent_usd,
            )
            result = estimate(store, governor_request)
            estimated_total = result.now_cost + Decimal(str(request.mission_spent_usd))
            if request.budget_usd is not None and estimated_total > request.budget_usd:
                governor_decision = "deny"
                governor_reason = "estimated cost exceeds the remaining work order budget"
                continue
            if result.decision == "allow":
                selected = RoutingDecision(
                    chosen_id=entry.model_id,
                    provider=entry.provider,
                    commercial_name=entry.commercial_name,
                    cost_tier=entry.cost_tier,
                    free=entry.free,
                    diverse_provider=initial.diverse_provider,
                    reason=initial.reason + "; cost governor: allow",
                    alternatives=tuple(x for x in candidates if x != entry.model_id),
                    warning=entry.warning,
                )
                selected_cost = result.now_cost
                governor_decision = result.decision
                governor_reason = result.reason
                break

            governor_decision = result.decision
            governor_reason = result.reason
            if result.decision == "ask":
                self._warn(
                    request,
                    entry,
                    result.now_cost,
                    result.reason,
                )
                # "ask" means human approval is required; do not silently
                # spend by moving to a more expensive model.
                return ModelRouteDecision(
                    chosen=initial,
                    estimated_cost_usd=result.now_cost,
                    governor_decision="ask",
                    governor_reason=result.reason,
                    fallbacks_considered=tuple(considered),
                    warning_message_id=self._last_warning_id,
                )

        if selected is None:
            entry = self._entry(initial.chosen_id)
            self._warn(
                request,
                entry,
                Decimal("0"),
                governor_reason,
            )
            return ModelRouteDecision(
                chosen=initial,
                estimated_cost_usd=Decimal("0"),
                governor_decision=governor_decision,
                governor_reason=governor_reason,
                fallbacks_considered=tuple(considered),
                warning_message_id=self._last_warning_id,
            )

        return ModelRouteDecision(
            chosen=selected,
            estimated_cost_usd=selected_cost,
            governor_decision=governor_decision,
            governor_reason=governor_reason,
            fallbacks_considered=tuple(considered),
        )

    def provider_for_model(self, model_id: str) -> str:
        """Return the catalog provider for a model without exposing private entries."""
        return self._entry(model_id).provider

    def _entry(self, model_id: str):
        matches = [entry for entry in self.gateway.entries() if entry.model_id == model_id]
        if len(matches) != 1:
            raise ValueError("model ID must identify exactly one catalog entry: " + model_id)
        return matches[0]

    def _is_more_expensive_than_current(
        self, old_provider: str, old_model: str, new_provider: str, new_model: str
    ) -> bool:
        if not old_provider or not old_model:
            return False
        from .cost_governor import is_more_costly

        return is_more_costly(old_provider, old_model, new_provider, new_model)

    @staticmethod
    def _risk_for_priority(priority: str):
        from .contracts.work_order import RiskLevel

        return {
            "low": RiskLevel.LOW,
            "normal": RiskLevel.LOW,
            "high": RiskLevel.HIGH,
            "urgent": RiskLevel.HIGH,
        }[priority]

    _last_warning_id = ""

    def _warn(self, request: ModelRouteRequest, entry, cost: Decimal, reason: str) -> None:
        self._last_warning_id = ""
        if self.bus is None:
            return
        message = AgentMessage(
            type="cost_warning",
            sender="ryzhuk-os/cost-model-router",
            recipient=request.agent_id,
            summary="Model routing requires cost attention",
            project_id=request.project_id,
            task_id=request.task_id,
            requested_action=(
                f"candidate={entry.provider}/{entry.model_id}; "
                f"estimated_usd={cost}; reason={reason}"
            ),
            priority="high" if request.priority in {"high", "urgent"} else "normal",
            correlation_id=request.task_id,
        )
        self._last_warning_id = self.bus.publish(message)
