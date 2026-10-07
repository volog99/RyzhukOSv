"""Least-context policy for agent communication.

Agents receive explicit references and budgets, never the full conversation.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ContextGrant:
    agent_id: str
    project_id: str
    task_id: str
    context_refs: tuple[str, ...]
    artifact_refs: tuple[str, ...]
    max_tokens: int
    include_transcript: bool = False


class ContextPolicy:
    def __init__(self, default_max_tokens: int = 4000, max_refs: int = 24) -> None:
        if default_max_tokens < 1 or max_refs < 1:
            raise ValueError("context limits must be positive")
        self.default_max_tokens = default_max_tokens
        self.max_refs = max_refs

    def grant(
        self,
        *,
        agent_id: str,
        project_id: str,
        task_id: str,
        context_refs=(),
        artifact_refs=(),
        max_tokens: int | None = None,
        allow_transcript: bool = False,
    ) -> ContextGrant:
        if not agent_id.strip() or not project_id.strip() or not task_id.strip():
            raise ValueError("agent_id, project_id and task_id are required")
        if allow_transcript:
            raise PermissionError(
                "full conversation transcripts are forbidden by policy"
            )
        refs = tuple(dict.fromkeys(str(x) for x in context_refs if str(x).strip()))[
            : self.max_refs
        ]
        artifacts = tuple(
            dict.fromkeys(str(x) for x in artifact_refs if str(x).strip())
        )[: self.max_refs]
        budget = self.default_max_tokens if max_tokens is None else int(max_tokens)
        if budget < 1:
            raise ValueError("max_tokens must be positive")
        return ContextGrant(
            agent_id, project_id, task_id, refs, artifacts, budget, False
        )
