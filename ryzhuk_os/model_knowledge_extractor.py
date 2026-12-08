"""Model-backed local knowledge extraction with strict structured validation."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol

from .agent_orchestrator import PromptPackage
from .knowledge_extraction import ExtractionInput, ExtractionResult
from .knowledge_memory import KnowledgeEntity, KnowledgeRelation
from .model_gateway import Gateway
from .model_routing import CostMode, FreePolicy, RouteRequest, RoutingDecision, route
from .structured_output import validate


class KnowledgeModelExecutor(Protocol):
    def execute(self, *, prompt: PromptPackage, routing: RoutingDecision) -> Any: ...


SCHEMA = {
    "type": "object",
    "required": ["entities", "relations", "facts"],
    "additionalProperties": False,
    "properties": {
        "entities": {
            "type": "array",
            "maxItems": 200,
            "items": {
                "type": "object",
                "required": ["id", "name", "type"],
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string", "minLength": 1, "maxLength": 128},
                    "name": {"type": "string", "minLength": 1, "maxLength": 512},
                    "type": {"type": "string", "minLength": 1, "maxLength": 128},
                    "summary": {"type": "string", "maxLength": 4000},
                    "properties": {"type": "object", "maxProperties": 32},
                },
            },
        },
        "relations": {
            "type": "array",
            "maxItems": 400,
            "items": {
                "type": "object",
                "required": ["id", "source", "target", "type"],
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string", "minLength": 1, "maxLength": 128},
                    "source": {"type": "string", "minLength": 1, "maxLength": 128},
                    "target": {"type": "string", "minLength": 1, "maxLength": 128},
                    "type": {"type": "string", "minLength": 1, "maxLength": 128},
                    "fact": {"type": "string", "maxLength": 4000},
                    "properties": {"type": "object", "maxProperties": 32},
                },
            },
        },
        "facts": {
            "type": "array",
            "maxItems": 400,
            "items": {"type": "string", "minLength": 1, "maxLength": 2000},
        },
    },
}


class ModelKnowledgeExtractor:
    """Calls the existing gateway; the model receives only a bounded source slice."""

    def __init__(
        self,
        *,
        gateway: Gateway,
        executor: KnowledgeModelExecutor,
        alias: str = "balanced-general",
        token_budget: int = 1200,
        max_source_chars: int = 24000,
        free_policy: FreePolicy = FreePolicy.PREFER_FREE,
        cost_mode: CostMode = CostMode.BUDGET_PROTETTO,
        budget_usd: Any = None,
    ) -> None:
        if token_budget < 256:
            raise ValueError("token_budget must be at least 256")
        if max_source_chars < 1000:
            raise ValueError("max_source_chars must be at least 1000")
        self.gateway, self.executor, self.alias = gateway, executor, alias
        self.token_budget, self.max_source_chars = token_budget, max_source_chars
        self.free_policy, self.cost_mode, self.budget_usd = free_policy, cost_mode, budget_usd

    def extract(self, source: ExtractionInput) -> ExtractionResult:
        source_hash = hashlib.sha256(source.content.encode("utf-8")).hexdigest()
        content = source.content[: self.max_source_chars]
        routing = route(
            RouteRequest(
                alias=self.alias,
                role="Knowledge Extractor",
                free_policy=self.free_policy,
                cost_mode=self.cost_mode,
                budget_usd=self.budget_usd,
                purpose="knowledge_extraction",
            ),
            gateway=self.gateway,
        )
        system = "You are Ryzhuk OS Knowledge Extractor. Use only SOURCE. Never invent. Return JSON only. Relations must reference declared entity ids. No tools or unrelated context."
        task = (
            "SOURCE_REF: "
            + source.source_ref
            + "\nSOURCE_SHA256: "
            + source_hash
            + "\nSOURCE:\n"
            + content
            + "\n\nSCHEMA:\n"
            + json.dumps(SCHEMA, ensure_ascii=False)
        )
        prompt = PromptPackage(
            "knowledge-extraction",
            "knowledge-extractor",
            source.episode_id,
            system,
            task,
            (source.source_ref,),
            ("Source-only extraction.", "No tools.", "JSON only."),
            ("Valid entities, relations and facts.",),
            self.token_budget,
            max(1, (len(system) + len(task)) // 4),
            hashlib.sha256((source.source_ref + ":" + source_hash).encode()).hexdigest(),
        )
        response = self.executor.execute(prompt=prompt, routing=routing)
        raw = getattr(response, "summary", "").strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[1] if "\n" in raw else raw
            if raw.endswith("```"):
                raw = raw[:-3].rstrip()
        try:
            value = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("knowledge extractor must return JSON") from exc
        checked = validate(value, SCHEMA, max_bytes=750_000)
        if not checked.valid:
            raise ValueError("knowledge extraction output rejected: " + "; ".join(checked.errors))
        entities = tuple(
            KnowledgeEntity(
                x["id"], x["name"], x["type"], x.get("summary", ""), x.get("properties", {})
            )
            for x in value["entities"]
        )
        ids = {x.entity_id for x in entities}
        relations = []
        for x in value["relations"]:
            if x["source"] not in ids or x["target"] not in ids:
                raise ValueError("relation references an undeclared entity")
            relations.append(
                KnowledgeRelation(
                    x["id"],
                    x["source"],
                    x["target"],
                    x["type"],
                    x.get("fact", ""),
                    x.get("properties", {}),
                )
            )
        return ExtractionResult(entities, tuple(relations), tuple(value["facts"]), source_hash)


__all__ = ["ModelKnowledgeExtractor", "KnowledgeModelExecutor", "SCHEMA"]
