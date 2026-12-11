"""Ryzhuk OS unified external-engine contracts.

The five OSS projects and the four external CLIs (S16a) are *optional backends*, never competing mission owners.
No external SDK is imported, launched, installed or granted capabilities here.
The host must validate permissions and secrets before calling execute; the
budget is reserved here through the cost gate (S02) before the engine starts.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Mapping, Protocol

from . import cost_governor


class EngineKind(str, Enum):
    OPENHANDS = "openhands"
    MICROSOFT_AGENT_FRAMEWORK = "microsoft-agent-framework"
    CREWAI = "crewai"
    AGENT_ZERO = "agent-zero"
    LANGGRAPH = "langgraph"
    # agenti esterni a riga di comando (S16a): contratto in `contracts/external_agent.py`,
    # avvio solo dal driver `external_agent_driver.py` (S16b)
    CLAUDE_CODE = "claude-code"
    CODEX = "codex"
    GEMINI_CLI = "gemini-cli"
    COPILOT_CLI = "copilot-cli"


@dataclass(frozen=True)
class EngineRequest:
    work_order_id: str
    mission_id: str
    objective: str
    capability: str
    approved_operations: tuple[str, ...] = ()
    context_refs: tuple[str, ...] = ()
    max_cost_eur: float = 0.0

    def __post_init__(self) -> None:
        if not all(
            (
                self.work_order_id.strip(),
                self.mission_id.strip(),
                self.objective.strip(),
                self.capability.strip(),
            )
        ):
            raise ValueError("work order, mission, objective and capability are required")
        if self.max_cost_eur < 0:
            raise ValueError("budget cannot be negative")
        if any(not op.strip() for op in self.approved_operations):
            raise ValueError("approved operations cannot contain blanks")


@dataclass(frozen=True)
class EngineResult:
    work_order_id: str
    engine: EngineKind
    status: str
    summary: str
    evidence_refs: tuple[str, ...] = ()
    # None: il motore non ha dichiarato il costo (si paga il budget, S02);
    # 0.0: ha dichiarato di non aver speso nulla.
    cost_eur: float | None = None

    def __post_init__(self) -> None:
        if self.status not in ("completed", "failed", "blocked"):
            raise ValueError("invalid engine status")
        if self.cost_eur is not None and self.cost_eur < 0:
            raise ValueError("cost cannot be negative")


class EngineAdapter(Protocol):
    @property
    def kind(self) -> EngineKind: ...

    @property
    def capabilities(self) -> frozenset[str]: ...

    def execute(self, request: EngineRequest) -> EngineResult: ...


@dataclass
class EngineRegistry:
    """Fail-closed registry: no implicit engine selection or execution."""

    adapters: dict[EngineKind, EngineAdapter] = field(default_factory=dict)

    def register(self, adapter: EngineAdapter) -> None:
        if adapter.kind in self.adapters:
            raise ValueError("engine already registered: " + adapter.kind.value)
        self.adapters[adapter.kind] = adapter

    def candidates(self, capability: str) -> tuple[EngineKind, ...]:
        return tuple(
            kind for kind, adapter in self.adapters.items() if capability in adapter.capabilities
        )

    def execute_approved(
        self,
        kind: EngineKind,
        request: EngineRequest,
        *,
        authorize: Callable[[EngineKind, EngineRequest], bool],
        store,
    ) -> EngineResult:
        """Host-provided authorization must explicitly approve every invocation.

        S02: after authorization the whole budget (`max_cost_eur`) is reserved
        through the cost gate before the engine starts; a denial stops it. The
        reservation is always settled, never released: at the declared cost
        (zero included), or at the whole budget when the engine fails or
        declares nothing (`cost_eur` None).
        """
        adapter = self.adapters.get(kind)
        if adapter is None or request.capability not in adapter.capabilities:
            raise PermissionError("engine or capability not available")
        if not authorize(kind, request):
            raise PermissionError("engine execution not authorized")
        fx = cost_governor.usd_per_eur(store)
        gate = cost_governor.GovernorRequest(
            provider="motore:" + kind.value,
            model=kind.value,
            budget_usd=request.max_cost_eur * fx,
        )
        try:
            with cost_governor.Metered(store, gate, purpose="motore esterno") as meter:
                result = adapter.execute(request)
                if result.cost_eur is not None:
                    meter.usage = {"costUsd": result.cost_eur * fx, "costDeclared": True}
        except cost_governor.CostDenied as denied:
            raise PermissionError(str(denied)) from denied
        if result.engine != kind or result.work_order_id != request.work_order_id:
            raise RuntimeError("engine returned mismatched identity")
        if (result.cost_eur or 0.0) > request.max_cost_eur:
            raise RuntimeError("engine exceeded approved budget")
        return result


_CLI_CAPABILITIES = frozenset({"code-edit", "code-test", "workspace", "external-cli"})

ENGINE_CAPABILITIES: Mapping[EngineKind, frozenset[str]] = {
    EngineKind.OPENHANDS: frozenset({"code-edit", "code-test", "workspace"}),
    EngineKind.MICROSOFT_AGENT_FRAMEWORK: frozenset({"agent-handoff", "agent-workflow"}),
    EngineKind.CREWAI: frozenset({"team-delegation", "team-roles"}),
    EngineKind.AGENT_ZERO: frozenset({"interactive-terminal", "interactive-browser"}),
    EngineKind.LANGGRAPH: frozenset({"durable-workflow", "checkpoint"}),
    EngineKind.CLAUDE_CODE: _CLI_CAPABILITIES,
    EngineKind.CODEX: _CLI_CAPABILITIES,
    EngineKind.GEMINI_CLI: _CLI_CAPABILITIES,
    EngineKind.COPILOT_CLI: _CLI_CAPABILITIES,
}
