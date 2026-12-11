"""Canonical end-to-end governed runtime for RyzhukOS agent work.

This module composes existing durable work orders, context, cost-aware model
routing, execution, evaluation, memory and observability without introducing a
second policy engine or a second source of truth.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from .adaptive_router import AdaptiveRouter
from .agent_execution import AgentCycle, AgentExecutionLoop
from .agent_message_bus import AgentMessageBus
from .context_broker import ContextBroker, ContextRequest
from .contracts.common import ContractValidationError
from .contracts.work_order import DataClassification
from .cost_model_router import CostModelRouter, ModelRouteDecision, ModelRouteRequest
from .durable_execution import DurableExecutionCoordinator, resume_decision
from .evaluation_score import EvaluationScore, calculate
from .execution_plane import ExecutionPlane
from .memory_fabric import MemoryFabric, MemoryRecord
from .model_escalation import ModelEscalationController, RecoveryPlan
from .model_gateway import CatalogEntry
from .no_progress_guard import NoProgressGuard
from .observability_fabric import ObservabilityFabric, TraceEvent
from .output_budget_guard import OutputBudgetGuard
from .recovery_controller import RecoveryController
from .recovery_metrics import RecoveryMetrics
from .token_budget import TokenBudgeter
from .work_order_execution_bridge import WorkOrderExecutionBridge
from .work_orders import (
    WorkOrder,
    WorkOrderClaimError,
    WorkOrderEngine,
    WorkOrderError,
    WorkOrderSubmission,
)

# Who creates a continuation: the recovery loop, never a person (creation receipt).
_RECOVERY_OPERATOR = "ryzhukos-recovery"


@dataclass(frozen=True)
class PreparedWork:
    work_order_id: str
    agent_id: str
    context: dict[str, Any]
    model_id: str = ""
    route_allowed: bool = True
    route_reason: str = ""
    route_decision: str = ""
    estimated_cost_usd: str | None = None


class GovernedAgentRuntime:
    """One governed path from a durable Work Order to reusable evidence.

    Execution still requires an explicit adapter supplied by the caller. This
    facade never discovers or executes arbitrary code by itself.
    """

    def __init__(
        self,
        repository: Any,
        *,
        authorize=None,
        gateway=None,
        cost_store=None,
        observability: ObservabilityFabric | None = None,
        memory: MemoryFabric | None = None,
        workflow_store: Any | None = None,
        ledger: Any | None = None,
    ) -> None:
        self.repository = repository
        self.ledger = ledger
        self.token_budgeter = TokenBudgeter()
        self.adaptive_router = AdaptiveRouter()
        self.output_budget_guard = OutputBudgetGuard()
        self.recovery_controller = ModelEscalationController()
        self.recovery_metrics: dict[str, RecoveryMetrics] = {}
        self.recovery_loop = RecoveryController(self)
        self.bus = AgentMessageBus(repository)
        self.work_orders = WorkOrderEngine(repository, self.bus)
        self.context_broker = ContextBroker(repository, self.bus)
        self.observability = observability or ObservabilityFabric()
        self.memory = memory or MemoryFabric(audit=self._audit)
        self.cost_store = cost_store
        self.model_router = CostModelRouter(gateway, self.bus) if gateway is not None else None
        self.execution = ExecutionPlane(authorize=authorize, audit=self._audit)
        self.agent_loop = AgentExecutionLoop(
            self.execution,
            context_provider=lambda proposal: proposal.context,
            evaluator=self._evaluate_cycle,
            memory_writer=self._remember_cycle,
            audit=self._audit,
        )
        self.bridge = WorkOrderExecutionBridge(
            self.work_orders,
            self.agent_loop,
            context_provider=self._context_for_order,
        )
        self.durable = (
            DurableExecutionCoordinator(
                workflow_store, self.bridge, audit=self._audit, ledger=self.ledger
            )
            if workflow_store is not None
            else None
        )

    def prepare(
        self,
        work_order_id: str,
        *,
        model_alias: str = "",
        role: str = "",
        include_context: bool = True,
        preview_models: tuple[CatalogEntry, ...] = (),
    ) -> PreparedWork:
        order = self.work_orders.get(work_order_id)
        if not order.assigned_agent:
            raise ValueError("work order must be assigned before preparation")
        model_id = ""
        route_allowed = True
        route_reason = ""
        route_decision = ""
        estimated_cost_usd = None
        if model_alias or not include_context:
            try:
                decision = self.route_model(
                    order,
                    alias=model_alias,
                    role=role or "worker",
                    preview_only=not include_context,
                    preview_models=preview_models,
                )
            except ContractValidationError as error:
                route_allowed = False
                route_decision = "deny"
                route_reason = str(error)
            else:
                route_allowed = decision.allowed
                route_reason = decision.governor_reason
                route_decision = decision.governor_decision
                if route_allowed or route_decision == "ask":
                    estimated_cost_usd = str(decision.estimated_cost_usd)
                if route_allowed:
                    model_id = decision.chosen.chosen_id
        if include_context:
            self._trace(
                order,
                "prepare",
                "ok" if route_allowed else "blocked",
                {
                    "agentId": order.assigned_agent,
                    "modelId": model_id,
                    "routeReason": route_reason,
                },
            )
        return PreparedWork(
            work_order_id=order.id,
            agent_id=order.assigned_agent,
            context=self._context_for_order(order) if include_context and route_allowed else {},
            model_id=model_id,
            route_allowed=route_allowed,
            route_reason=route_reason,
            route_decision=route_decision,
            estimated_cost_usd=estimated_cost_usd,
        )

    def execute(self, work_order_id: str, adapter: Any) -> AgentCycle:
        order = self.work_orders.get(work_order_id)
        if order.data_classification in {
            DataClassification.CONFIDENTIAL,
            DataClassification.RESTRICTED,
        }:
            # Previewing a catalog entry cannot attest the injected adapter.
            raise WorkOrderError("private execution requires an isolated, bound adapter")
        self._trace(order, "execute.requested", "ok", {"agentId": order.assigned_agent})
        try:
            cycle = (
                self.durable.execute(work_order_id, adapter, expected=order)
                if self.durable
                else self.bridge.execute(work_order_id, adapter)
            )
        except WorkOrderClaimError:
            raise
        except Exception as exc:
            current = self.work_orders.get(work_order_id)
            if current.state in {"assigned", "in_progress", "blocked"}:
                try:
                    self.work_orders.fail(work_order_id)
                except Exception:
                    pass
            self._trace(order, "execute.exception", "failed", {"error": type(exc).__name__})
            raise
        self._trace(
            order,
            "execute.finished",
            cycle.status,
            {
                "cycleId": cycle.cycle_id,
                "executionId": cycle.execution_id,
                "score": cycle.score,
            },
        )
        return cycle

    def retry_unconfirmed(
        self,
        work_order_id: str,
        *,
        expected_position: int,
        operator_id: str,
        reason: str,
    ) -> WorkOrder:
        """Explicit operator act after an unconfirmed outcome: record it, then reopen.

        Without this act every new attempt stays ``replay_blocked``. The signed
        ledger row is written first, so an unblock never happens unrecorded.
        """
        if self.durable is None:
            raise WorkOrderClaimError("Serve l'archivio dei passi per sbloccare l'incarico.")
        if self.ledger is None:
            raise WorkOrderClaimError("Serve il registro firmato per sbloccare l'incarico.")
        if not operator_id.strip() or not reason.strip():
            raise WorkOrderClaimError("Servono chi sblocca e il motivo.")
        detail = f"{work_order_id} posizione {expected_position} ({operator_id}): {reason}"
        self.ledger.write(
            "incarico: riprova dopo esito non confermato",
            "richiesta",
            actor="operatore",
            detail=detail,
            why="sblocco esplicito: il tentativo precedente può aver già agito",
        )
        try:
            self.durable.acknowledge_unconfirmed(
                work_order_id,
                expected_position,
                operator_id=operator_id,
                reason=reason,
            )
        except WorkOrderClaimError:
            self.ledger.write(
                "incarico: riprova dopo esito non confermato",
                "rifiutata",
                actor="operatore",
                detail=detail,
            )
            raise
        self.ledger.write(
            "incarico: riprova dopo esito non confermato",
            "eseguita",
            actor="operatore",
            detail=detail,
        )
        order = self.work_orders.retry(work_order_id)
        self._trace(order, "execute.unconfirmed_acknowledged", "ok", {"operatorId": operator_id})
        return order

    def plan_recovery(
        self,
        work_order_id: str,
        cycle: AgentCycle,
        *,
        escalation_count: int = 0,
        failure_class: str = "quality",
        governor_decision: str = "deny",
        budget_remaining_usd: Decimal | None = None,
    ) -> RecoveryPlan:
        """Choose reuse-before-escalation without executing a model."""
        order = self.work_orders.get(work_order_id)
        plan = self.recovery_controller.decide(
            objective=order.objective,
            result=cycle.result,
            score=cycle.score,
            escalation_count=escalation_count,
            budget_remaining_usd=budget_remaining_usd,
            governor_decision=governor_decision,
            failure_class=failure_class,
        )
        self._trace(
            order,
            "recovery.plan",
            plan.action,
            {
                "cycleId": cycle.cycle_id,
                "score": cycle.score,
                "savedInputTokens": plan.estimated_saved_input_tokens,
                "escalationAllowed": plan.escalation_allowed,
                "reason": plan.reason,
            },
        )
        return plan

    def create_continuation_work_order(
        self,
        work_order_id: str,
        cycle: AgentCycle,
        plan: RecoveryPlan,
        *,
        budget_remaining_usd: Decimal | None = None,
    ) -> WorkOrder:
        """Create a durable child attempt that reuses the prior result."""
        if plan.action != "reuse":
            raise ValueError("continuation requires a reuse recovery plan")
        order = self.work_orders.get(work_order_id)
        # The child gets only what is left of the parent's budget on the whole chain.
        residual = order.budget_usd - self._chain_spend(order)
        budget = min(
            residual,
            float(budget_remaining_usd) if budget_remaining_usd is not None else residual,
        )
        # One continuation per parent attempt, with an id derived from both: two resumes
        # racing on the same attempt (threads or processes) get the same order, created
        # once in one transaction; another attempt of the parent gets its own child.
        attempt = str(getattr(cycle, "cycle_id", "") or "")
        key = hashlib.sha256(f"continuation:{order.id}:{attempt}".encode()).hexdigest()
        child = self.work_orders.create(
            submission=WorkOrderSubmission(
                order_id="wo_" + key[:32],
                operator_id=_RECOVERY_OPERATOR,
                fingerprint=key,
            ),
            project_id=order.project_id,
            title=f"Continuation: {order.title}",
            objective=plan.objective,
            parent_id=order.id,
            acceptance_criteria=order.acceptance_criteria,
            priority=order.priority,
            max_context_tokens=order.max_context_tokens,
            budget_usd=min(order.budget_usd, max(0.0, budget)),
            data_classification=order.data_classification,
            assigned_agent=order.assigned_agent,
        )
        self._trace(
            order,
            "recovery.continuation",
            "created",
            {
                "childWorkOrderId": child.id,
                "parentWorkOrderId": order.id,
                "cycleId": cycle.cycle_id,
                "savedInputTokens": plan.estimated_saved_input_tokens,
                "budgetRemainingUsd": str(budget),
            },
        )
        return child

    def route_model(
        self,
        order: WorkOrder,
        *,
        alias: str = "",
        role: str = "worker",
        preview_only: bool = False,
        preview_models: tuple[CatalogEntry, ...] = (),
    ) -> ModelRouteDecision:
        if self.model_router is None or self.cost_store is None:
            raise RuntimeError("model routing requires gateway and cost_store")
        budget = self.token_budgeter.plan(
            max_context_tokens=max(1, order.max_context_tokens or 1000),
            priority=order.priority,
            objective=order.objective,
        )
        plan = self.adaptive_router.plan(
            objective=order.objective,
            priority=order.priority,
            context_tokens=budget.context_tokens,
            role=role,
            preferred_alias=alias,
        )
        request = ModelRouteRequest(
            project_id=order.project_id,
            task_id=order.id,
            agent_id=order.assigned_agent,
            alias=plan.alias,
            role=role,
            estimated_tokens_in=budget.context_tokens,
            estimated_tokens_out=self.output_budget_guard.constrain(
                budget, remaining_work_fraction=1.0
            ).allowed_tokens,
            budget_usd=Decimal(str(order.budget_usd)),
            data_classification=order.data_classification,
            max_context_tokens=budget.context_tokens,
            priority=order.priority,
            mission_spent_usd=self._chain_spend(order),
            reason=order.objective + "; adaptive: " + plan.reason,
        )
        router = self.model_router
        if preview_only:
            gateway = router.gateway
            if preview_models and order.data_classification in {
                DataClassification.PUBLIC,
                DataClassification.INTERNAL,
            }:
                gateway = gateway.with_preview_models(preview_models)
            # An estimate must not populate the agent inbox.
            router = CostModelRouter(gateway)
        decision = router.choose(request, store=self.cost_store)
        if preview_only:
            return decision
        self._trace(
            order,
            "model.route",
            "ok" if decision.allowed else "blocked",
            {
                "modelId": decision.chosen.chosen_id,
                "requestedAlias": plan.alias,
                "adaptiveReason": plan.reason,
                "estimatedInputTokens": budget.context_tokens,
                "estimatedOutputTokens": request.estimated_tokens_out,
                "estimatedCostUsd": str(decision.estimated_cost_usd),
                "governorDecision": decision.governor_decision,
                "reason": decision.governor_reason,
            },
        )
        return decision

    def execute_with_recovery(
        self,
        work_order_id: str,
        adapter_factory,
        *,
        budget_remaining_usd: Decimal | None = None,
        governor_decision: str = "deny",
        failure_class: str = "quality",
        escalation_count: int = 0,
        progress_guard: NoProgressGuard | None = None,
    ):
        """Execute once, then enter the durable reuse/escalation loop if quality is insufficient."""
        cycle = self.execute(work_order_id, adapter_factory(work_order_id, None))
        if cycle.score is not None and cycle.score >= self.recovery_loop.threshold:
            return cycle
        return self.recover(
            work_order_id,
            cycle,
            adapter_factory,
            budget_remaining_usd=budget_remaining_usd,
            governor_decision=governor_decision,
            failure_class=failure_class,
            escalation_count=escalation_count,
            progress_guard=progress_guard,
        )

    def recover(
        self,
        work_order_id: str,
        cycle: AgentCycle,
        adapter_factory,
        *,
        budget_remaining_usd: Decimal | None = None,
        governor_decision: str = "deny",
        failure_class: str = "quality",
        escalation_count: int = 0,
        progress_guard: NoProgressGuard | None = None,
    ):
        """Run the complete reuse/continuation/escalation recovery loop.

        ``progress_guard``: the guard restored from the last checkpoint (S20); the
        outcome carries its new snapshot in ``progress``.
        """
        return self.recovery_loop.recover(
            work_order_id,
            cycle,
            adapter_factory,
            budget_remaining_usd=budget_remaining_usd,
            governor_decision=governor_decision,
            failure_class=failure_class,
            escalation_count=escalation_count,
            progress_guard=progress_guard,
        )

    def paid_continuation(self, work_order_id: str) -> tuple[WorkOrder | None, str]:
        """The continuation already created for an order, and what a resume may do with it (S20).

        ``fresh``: never started, it can run; ``finish``/``done``: ``execute`` returns the
        saved result without calling the provider again; ``verify``: the attempt was paid
        or its outcome is unknown, so it is never re-run automatically.
        """
        if not work_order_id:
            return None, "fresh"
        order = self.work_orders.get(work_order_id)
        title = f"Continuation: {order.title}"
        children = [
            item
            for item in self.work_orders.list(project_id=order.project_id)
            if item.parent_id == order.id and item.title == title
        ]
        if not children:
            return None, "fresh"
        # With several continuations a recorded result wins (no new call), then one
        # to verify stops the resume, and only then an untouched one may run.
        rank = {"done": 0, "finish": 0, "verify": 1, "fresh": 2}
        found = [(self._continuation_decision(item), item) for item in children]
        decision, child = min(found, key=lambda pair: rank.get(pair[0], 0))
        return child, decision

    def _continuation_decision(self, child: WorkOrder) -> str:
        if self.durable is not None:
            workflow_store = self.durable.workflow_store
            decision, _position = resume_decision(workflow_store, child.id)
            execution = workflow_store.work_execution_status(child.id) or {}
            if (
                decision == "verify"
                and execution.get("status") == "execution_failed"
                and child.state in {"ready", "assigned"}
            ):
                # Reopened by an explicit act (``retry_unconfirmed``): it may run again;
                # its ledger spend is already counted in the chain budget.
                return "fresh"
        else:
            started = child.state not in {"draft", "ready", "assigned"}
            decision = "verify" if started else "fresh"
        if decision == "fresh" and self._ledger_spend(child.id) > 0:
            decision = "verify"
        return decision

    def _ledger_spend(self, work_order_id: str) -> float:
        read = getattr(self.ledger, "spent_on_task", None)
        return float(read(work_order_id) or 0.0) if callable(read) else 0.0

    def recovery_metric(self, work_order_id: str) -> RecoveryMetrics:
        return self.recovery_metrics.get(work_order_id, RecoveryMetrics())

    def record_reuse_attempt(
        self,
        work_order_id: str,
        plan: RecoveryPlan,
        *,
        base_metrics: RecoveryMetrics | None = None,
    ) -> RecoveryMetrics:
        current = base_metrics if base_metrics is not None else self.recovery_metric(work_order_id)
        updated = current.after_reuse(plan.estimated_saved_input_tokens)
        self.recovery_metrics[work_order_id] = updated
        order = self.work_orders.get(work_order_id)
        self._trace(
            order,
            "recovery.metrics",
            "reuse",
            {
                "attempts": updated.attempts,
                "reuseAttempts": updated.reuse_attempts,
                "escalationAttempts": updated.escalation_attempts,
                "savedInputTokens": updated.estimated_saved_input_tokens,
            },
        )
        return updated

    def record_escalation_attempt(
        self,
        work_order_id: str,
        estimated_cost_usd: Decimal,
        *,
        base_metrics: RecoveryMetrics | None = None,
    ) -> RecoveryMetrics:
        current = base_metrics if base_metrics is not None else self.recovery_metric(work_order_id)
        updated = current.after_escalation(float(estimated_cost_usd))
        self.recovery_metrics[work_order_id] = updated
        order = self.work_orders.get(work_order_id)
        self._trace(
            order,
            "recovery.metrics",
            "escalation",
            {
                "attempts": updated.attempts,
                "reuseAttempts": updated.reuse_attempts,
                "escalationAttempts": updated.escalation_attempts,
                "actualCostUsd": updated.actual_cost_usd,
            },
        )
        return updated

    def provider_for_model(self, model_id: str) -> str:
        """Resolve the provider from the governed model catalog."""
        if self.model_router is None:
            return ""
        return self.model_router.provider_for_model(model_id)

    def route_escalation(
        self,
        order: WorkOrder,
        *,
        current_provider: str,
        current_model: str,
        role: str = "worker",
        mission_spent_usd: float = 0.0,
    ) -> ModelRouteDecision:
        """Request only models more costly than the current model, still governed."""
        if self.model_router is None or self.cost_store is None:
            raise RuntimeError("model routing requires gateway and cost_store")
        budget = self.token_budgeter.plan(
            max_context_tokens=max(1, order.max_context_tokens or 1000),
            priority=order.priority,
            objective=order.objective,
        )
        plan = self.adaptive_router.plan(
            objective=order.objective,
            priority=order.priority,
            context_tokens=budget.context_tokens,
            role=role,
        )
        request = ModelRouteRequest(
            project_id=order.project_id,
            task_id=order.id,
            agent_id=order.assigned_agent,
            alias=plan.alias,
            role=role,
            estimated_tokens_in=budget.context_tokens,
            estimated_tokens_out=self.output_budget_guard.constrain(
                budget, remaining_work_fraction=1.0
            ).allowed_tokens,
            budget_usd=Decimal(str(order.budget_usd)),
            data_classification=order.data_classification,
            max_context_tokens=budget.context_tokens,
            priority=order.priority,
            mission_spent_usd=max(mission_spent_usd, self._chain_spend(order)),
            current_provider=current_provider,
            current_model=current_model,
            escalation_only=True,
            reason="quality recovery escalation: " + order.objective,
        )
        decision = self.model_router.choose(request, store=self.cost_store)
        self._trace(
            order,
            "model.escalation",
            "ok" if decision.allowed else "blocked",
            {
                "currentModel": current_model,
                "currentProvider": current_provider,
                "selectedModel": decision.chosen.chosen_id,
                "estimatedCostUsd": str(decision.estimated_cost_usd),
                "governorDecision": decision.governor_decision,
                "reason": decision.governor_reason,
            },
        )
        return decision

    def _chain_spend(self, order: WorkOrder) -> float:
        """Spend to charge against ``order.budget_usd`` so every ancestor's cap holds.

        An order's budget covers its own spend and that of all its descendants
        (continuations, corrections, sub-orders linked by ``parent_id``). The
        result is the smallest headroom over the order and its ancestors,
        expressed as spend on this order's budget for the Governor.
        """
        table_spend = getattr(self.cost_store, "mission_spent", None)
        if not callable(table_spend) and not callable(getattr(self.ledger, "spent_on_task", None)):
            return 0.0

        def read_spend(work_order_id: str) -> float:
            # The signed ledger is the cost register (S20): it also holds unconfirmed
            # outcomes the cost table never sees. The larger figure never double-counts.
            table = float(table_spend(work_order_id)) if callable(table_spend) else 0.0
            return max(table, self._ledger_spend(work_order_id))

        chain = [order]
        while chain[-1].parent_id and len(chain) <= 64:
            try:
                chain.append(self.work_orders.get(chain[-1].parent_id))
            except WorkOrderError:
                break
            if chain[-1].id in {item.id for item in chain[:-1]}:
                chain.pop()
                break
        children: dict[str, list[str]] = {}
        for item in self.work_orders.list(project_id=chain[-1].project_id):
            if item.parent_id:
                children.setdefault(item.parent_id, []).append(item.id)
        own: dict[str, Decimal] = {}

        def subtree_spend(root_id: str) -> Decimal:
            total, seen, pending = Decimal(0), set(), [root_id]
            while pending:
                current = pending.pop()
                if current in seen:
                    continue
                seen.add(current)
                if current not in own:
                    own[current] = Decimal(str(float(read_spend(current))))
                total += own[current]
                pending.extend(children.get(current, ()))
            return total

        headroom = min(Decimal(str(item.budget_usd)) - subtree_spend(item.id) for item in chain)
        return float(Decimal(str(order.budget_usd)) - headroom)

    def _context_for_order(self, order: WorkOrder) -> dict[str, Any]:
        budget = self.token_budgeter.plan(
            max_context_tokens=max(1, order.max_context_tokens or 1000),
            priority=order.priority,
            objective=order.objective,
        )
        answer = self.context_broker.request(
            ContextRequest(
                requester=order.assigned_agent,
                need=order.objective,
                project_id=order.project_id,
                task_id=order.id,
                max_answer_tokens=budget.context_tokens,
            )
        )
        remembered = self.memory.search(
            order.objective,
            scope_id=order.project_id,
            levels=("project", "long_term"),
            limit=8,
        )
        self._trace(
            order,
            "context",
            "ok",
            {
                "refs": list(answer.refs),
                "confidence": answer.confidence,
                "memoryRefs": [item.memory_id for item in remembered],
                "tokenBudget": budget.__dict__,
            },
        )
        return {
            "answer": answer.answer,
            "refs": list(answer.refs),
            "confidence": answer.confidence,
            "missingInfo": list(answer.missing_info),
            "memory": [item.to_dict() for item in remembered],
        }

    def _evaluate_cycle(self, cycle: AgentCycle) -> float:
        result = cycle.result or {}
        quality = result.get("score")
        if not isinstance(quality, (int, float)):
            quality = None
        row = {
            "answered": cycle.status == "succeeded",
            "score": quality,
            "ms": int(result.get("ms") or 0),
            "costUsd": float(result.get("costUsd") or 0.0),
        }
        score: EvaluationScore = calculate([row])
        self.observability.emit(
            TraceEvent(
                kind="agent",
                correlation_id=cycle.execution_id or cycle.cycle_id,
                component="evaluation",
                action="score",
                status="completed",
                metadata=asdict(score),
            )
        )
        return score.composite

    def _remember_cycle(self, cycle: AgentCycle) -> None:
        proposal = cycle.proposal
        summary = str(cycle.result)
        record = MemoryRecord(
            memory_id="cycle:" + cycle.cycle_id,
            level="task",
            scope_id=proposal.work_order_id,
            content=f"{proposal.objective} -> {summary}",
            source="agent-execution",
            provenance=(cycle.execution_id,) if cycle.execution_id else (),
            confidence=max(0.0, min(1.0, float(cycle.score or 0.0))),
            owner=proposal.agent_id,
            tags=("execution", cycle.status),
            metadata={"score": cycle.score, "stages": list(cycle.stages)},
        )
        self.memory.put(record)
        self.observability.emit(
            TraceEvent(
                kind="memory",
                correlation_id=cycle.execution_id or cycle.cycle_id,
                component="memory-fabric",
                action="write",
                status="completed",
                metadata={"memoryId": record.memory_id},
            )
        )

    def _trace(self, order: WorkOrder, action: str, status: str, metadata: dict[str, Any]) -> None:
        self.observability.emit(
            TraceEvent(
                kind="work_order",
                correlation_id=order.correlation_id or order.id,
                component="governed-runtime",
                action=action,
                status=status,
                metadata=metadata,
            )
        )

    def _audit(self, event: dict[str, Any]) -> None:
        correlation_id = str(
            event.get("correlation_id")
            or event.get("executionId")
            or event.get("memoryId")
            or "runtime"
        )
        self.observability.emit(
            TraceEvent(
                kind=("error" if "error" in str(event.get("event", "")).lower() else "agent"),
                correlation_id=correlation_id,
                component="governed-runtime",
                action=str(event.get("event") or "event"),
                metadata=event,
            )
        )
