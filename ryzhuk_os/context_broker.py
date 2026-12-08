"""Minimal, local-first Context Broker for multi-agent work.

The broker resolves only targeted references and registered local sources. It
never sends an entire project/repository by default. Answers are capped,
traceable and emitted through AgentMessageBus.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Protocol

from .agent_message_bus import AgentMessage, AgentMessageBus
from .context_cache import ContextCompressor, SemanticContextCache
from .contract_store import ContractRepository
from .memory_index import MemoryIndex
from .repo_index import RepoIndex
from .work_orders import WorkOrder

DETAIL_LEVELS = ("focused", "standard", "broad")


@dataclass(frozen=True)
class ContextRequest:
    requester: str
    need: str
    project_id: str = ""
    task_id: str = ""
    allowed_sources: tuple[str, ...] = ()
    context_refs: tuple[str, ...] = ()
    max_answer_tokens: int = 1000
    detail_level: str = "focused"
    request_id: str = ""

    def __post_init__(self) -> None:
        if not self.requester.strip() or not self.need.strip():
            raise ValueError("requester and need are required")
        if not self.project_id and not self.task_id:
            raise ValueError("project_id or task_id is required")
        if self.max_answer_tokens < 1:
            raise ValueError("max_answer_tokens must be positive")
        if self.detail_level not in DETAIL_LEVELS:
            raise ValueError("unknown detail level: " + self.detail_level)


@dataclass(frozen=True)
class ContextItem:
    ref: str
    text: str
    source: str
    relevance: float = 1.0


@dataclass(frozen=True)
class ContextAnswer:
    request_id: str
    requester: str
    answer: str
    refs: tuple[str, ...]
    confidence: float
    missing_info: tuple[str, ...]
    estimated_tokens: int


class ContextSource(Protocol):
    name: str

    def search(self, request: ContextRequest) -> list[ContextItem]: ...


class ContextBroker:
    """Routes a small context slice instead of replaying a shared chat."""

    def __init__(
        self,
        repository: ContractRepository,
        bus: AgentMessageBus,
        repo_index: RepoIndex | None = None,
        memory_index: MemoryIndex | None = None,
        cache: SemanticContextCache | None = None,
    ):
        self.repository = repository
        self.bus = bus
        self.cache = cache or SemanticContextCache()
        self._sources: dict[str, ContextSource] = {}
        self.register_source(_WorkOrderSource(repository))
        if repo_index is not None:
            self.register_source(_RepoIndexSource(repo_index))
        if memory_index is not None:
            self.register_source(_MemoryIndexSource(memory_index))

    def register_source(self, source: ContextSource) -> None:
        if not source.name.strip():
            raise ValueError("context source name is required")
        self._sources[source.name] = source

    def request(self, request: ContextRequest) -> ContextAnswer:
        request_id = request.request_id or "ctx_" + uuid.uuid4().hex
        request = ContextRequest(
            requester=request.requester,
            need=request.need,
            project_id=request.project_id,
            task_id=request.task_id,
            allowed_sources=request.allowed_sources,
            context_refs=request.context_refs,
            max_answer_tokens=request.max_answer_tokens,
            detail_level=request.detail_level,
            request_id=request_id,
        )
        allowed = set(request.allowed_sources) if request.allowed_sources else set(self._sources)
        items: list[ContextItem] = []
        complete = True
        live_orders = self._sources.get(_WorkOrderSource.name)
        if isinstance(live_orders, _WorkOrderSource) and live_orders.name in allowed:
            # Assignment and status can change before the cache expires. Read
            # the live snapshot once, then use that same snapshot for the answer.
            allowed.remove(live_orders.name)
            try:
                items.extend(live_orders.search(request))
            except Exception:
                complete = False

        cache_key = self.cache.key(
            requester=request.requester,
            project_id=request.project_id,
            task_id=request.task_id,
            need=request.need,
            allowed_sources=request.allowed_sources,
            context_refs=request.context_refs,
            max_answer_tokens=request.max_answer_tokens,
            detail_level=request.detail_level,
            live_order_context=tuple((item.ref, item.text) for item in items),
        )
        cached = self.cache.get(cache_key) if complete else None
        if cached is not None:
            return ContextAnswer(
                request_id,
                request.requester,
                cached.answer,
                cached.refs,
                cached.confidence,
                (),
                cached.estimated_tokens,
            )

        for name in sorted(allowed):
            source = self._sources.get(name)
            if source is None:
                continue
            try:
                items.extend(source.search(request))
            except Exception:
                complete = False

        items = self._rank(items, request.need)
        selected: list[ContextItem] = []
        used = 0
        for item in items:
            cost = self._estimate_tokens(item.text)
            if selected and used + cost > request.max_answer_tokens:
                continue
            if not selected and cost > request.max_answer_tokens:
                text = item.text[: request.max_answer_tokens * 4]
                item = ContextItem(item.ref, text, item.source, item.relevance)
                cost = self._estimate_tokens(text)
            selected.append(item)
            used += cost
            if used >= request.max_answer_tokens:
                break

        answer = ContextCompressor.compress(
            "\n".join(item.text for item in selected), request.max_answer_tokens
        )
        refs = tuple(dict.fromkeys(item.ref for item in selected))
        confidence = min(1.0, 0.35 + 0.15 * len(selected)) if selected else 0.0
        missing = () if selected else ("No matching local context was found.",)
        estimated_tokens = self._estimate_tokens(answer)
        if complete and selected:
            self.cache.put(cache_key, answer, refs, estimated_tokens, confidence=confidence)
        result = ContextAnswer(
            request_id=request_id,
            requester=request.requester,
            answer=answer,
            refs=refs,
            confidence=confidence,
            missing_info=missing,
            estimated_tokens=estimated_tokens,
        )
        self.bus.publish(
            AgentMessage(
                type="context_answer",
                sender="context-broker",
                recipient=request.requester,
                summary=answer[:240] or "No context found",
                project_id=request.project_id,
                task_id=request.task_id,
                context_refs=refs,
                max_context_tokens=request.max_answer_tokens,
                correlation_id=request_id,
            )
        )
        return result

    def publish_request(self, request: ContextRequest) -> str:
        request_id = request.request_id or "ctx_" + uuid.uuid4().hex
        return self.bus.publish(
            AgentMessage(
                type="context_request",
                sender=request.requester,
                recipient="context-broker",
                summary=request.need[:240],
                project_id=request.project_id,
                task_id=request.task_id,
                context_refs=request.context_refs,
                requested_action=request.need,
                max_context_tokens=request.max_answer_tokens,
                correlation_id=request_id,
            )
        )

    @staticmethod
    def _estimate_tokens(text: str) -> int:
        return max(1, (len(text) + 3) // 4) if text else 0

    @staticmethod
    def _rank(items: list[ContextItem], need: str) -> list[ContextItem]:
        words = {w.lower() for w in need.split() if len(w) >= 4}
        scored = []
        for item in items:
            overlap = sum(1 for word in words if word in item.text.lower())
            scored.append((item.relevance + overlap * 0.05, item))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        seen, result = set(), []
        for _, item in scored:
            if item.ref in seen:
                continue
            seen.add(item.ref)
            result.append(item)
        return result


class _WorkOrderSource:
    name = "work_orders"

    def __init__(self, repository: ContractRepository):
        self.repository = repository

    def search(self, request: ContextRequest) -> list[ContextItem]:
        items: list[ContextItem] = []
        project_id = request.project_id
        if request.task_id:
            order = self.repository.get(WorkOrder.CONTRACT_TYPE, request.task_id)
            if order is not None:
                if project_id and order.project_id != project_id:
                    return []
                project_id = order.project_id
                items.append(
                    ContextItem(
                        ref="work-order://" + order.id,
                        source=self.name,
                        text=(
                            f"Task {order.id}: {order.title}. Objective: {order.objective}. "
                            f"State: {order.state}. Agent: {order.assigned_agent or 'unassigned'}. "
                            f"Acceptance: {', '.join(order.acceptance_criteria) or 'none'}."
                        ),
                    )
                )
        if not project_id:
            return items
        for ref in request.context_refs:
            if ref.startswith("work-order://"):
                order = self.repository.get(
                    WorkOrder.CONTRACT_TYPE, ref.removeprefix("work-order://")
                )
                if order is not None and order.project_id == project_id:
                    items.append(
                        ContextItem(
                            ref=ref,
                            source=self.name,
                            text=f"{order.title}: {order.objective} (state={order.state}).",
                        )
                    )
        return items


class _RepoIndexSource:
    name = "repository"

    def __init__(self, index: RepoIndex):
        self.index = index

    def search(self, request: ContextRequest) -> list[ContextItem]:
        return [
            ContextItem(
                ref=f"repo://{match.path}#L{match.line}",
                source=self.name,
                text=f"{match.path}:{match.line}: {match.text}",
                relevance=match.score,
            )
            for match in self.index.search(request.need, limit=20)
        ]


class _MemoryIndexSource:
    name = "memory"

    def __init__(self, index: MemoryIndex):
        self.index = index

    def search(self, request: ContextRequest) -> list[ContextItem]:
        return [
            ContextItem(
                ref=match.ref, source=self.name, text=match.text, relevance=match.score
            )
            for match in self.index.search(
                project_id=request.project_id, query=request.need, limit=20
            )
        ]
