"""Unified governed execution plane.

This module is the integration boundary between plans and concrete execution.
It deliberately does not invent work: callers provide an explicit proposal,
authorization context, budget and execution target. Provider-specific work is
delegated to an injected executor.
"""

from __future__ import annotations

import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from time import time
from typing import Any, Callable, Protocol


class ExecutionPlaneError(ValueError):
    pass


class ExecutionState(str, Enum):
    PROPOSED = "proposed"
    AUTHORIZED = "authorized"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class ExecutionRequest:
    work_order_id: str
    agent_id: str
    objective: str
    action: str
    model_id: str = ""
    connector_id: str = ""
    target: str = "local"
    budget_usd: float = 0.0
    risk_level: str = "low"
    expected_result: str = ""
    correlation_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> None:
        for n, v in (
            ("work_order_id", self.work_order_id),
            ("agent_id", self.agent_id),
            ("objective", self.objective),
            ("action", self.action),
        ):
            if not v.strip():
                raise ExecutionPlaneError(n + " is required")
        if self.budget_usd < 0:
            raise ExecutionPlaneError("budget_usd cannot be negative")
        if self.risk_level not in {"low", "medium", "high", "critical"}:
            raise ExecutionPlaneError("invalid risk_level")
        if self.target not in {"local", "staging", "production", "cloud", "remote"}:
            raise ExecutionPlaneError("invalid target")


@dataclass
class ExecutionRecord:
    execution_id: str
    request: ExecutionRequest
    state: ExecutionState = ExecutionState.PROPOSED
    started_at: float = 0.0
    finished_at: float = 0.0
    result: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value
        return d


class ExecutionAdapter(Protocol):
    def execute(self, request: ExecutionRequest) -> dict[str, Any]: ...


class ExecutionPlane:
    def __init__(
        self,
        *,
        authorize: Callable[[ExecutionRequest], bool] | None = None,
        audit: Callable[[dict[str, Any]], None] | None = None,
    ):
        self._authorize = authorize or (lambda _: True)
        self._audit = audit
        self._records: dict[str, ExecutionRecord] = {}

    def submit(self, request: ExecutionRequest) -> ExecutionRecord:
        request.validate()
        if request.correlation_id == "":
            request = ExecutionRequest(
                **{**asdict(request), "correlation_id": request.work_order_id}
            )
        rec = ExecutionRecord("exec_" + uuid.uuid4().hex, request)
        if not self._authorize(request):
            rec.state = ExecutionState.BLOCKED
            rec.error = "authorization denied"
            self._records[rec.execution_id] = rec
            self._emit(rec, "blocked")
            return rec
        rec.state = ExecutionState.AUTHORIZED
        self._records[rec.execution_id] = rec
        self._emit(rec, "authorized")
        return rec

    def run(self, execution_id: str, adapter: ExecutionAdapter) -> ExecutionRecord:
        rec = self._records.get(execution_id)
        if rec is None:
            raise ExecutionPlaneError("unknown execution")
        if rec.state is not ExecutionState.AUTHORIZED:
            raise ExecutionPlaneError("execution is not authorized")
        rec.state = ExecutionState.RUNNING
        rec.started_at = time()
        self._emit(rec, "started")
        try:
            rec.result = dict(adapter.execute(rec.request))
            rec.state = ExecutionState.SUCCEEDED
        except Exception as exc:
            rec.state = ExecutionState.FAILED
            rec.error = str(exc)
        rec.finished_at = time()
        self._emit(rec, "finished")
        return rec

    def get(self, execution_id: str) -> ExecutionRecord:
        try:
            return self._records[execution_id]
        except KeyError as exc:
            raise ExecutionPlaneError("unknown execution") from exc

    def list(self) -> tuple[ExecutionRecord, ...]:
        return tuple(self._records.values())

    def _emit(self, rec: ExecutionRecord, event: str) -> None:
        if self._audit:
            self._audit(
                {"event": "execution_plane." + event, "execution": rec.to_dict()}
            )
