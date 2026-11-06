"""Read safe metadata from an explicitly configured Claude-style JSONL log.

Inspired by the incremental scanner in microsoft/project-telescope (MIT).
No automatic log discovery, provider execution, network calls, or file writes.
Raw prompts, tool arguments and response bodies are never returned.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAX_LINE_BYTES = 1_048_576


def _metadata(record: dict[str, Any]) -> dict[str, Any]:
    """Project a provider event onto deliberately non-content metadata."""
    event: dict[str, Any] = {}
    for source, target in (
        ("type", "type"),
        ("timestamp", "timestamp"),
        ("sessionId", "session_id"),
        ("uuid", "event_id"),
        ("parentUuid", "parent_event_id"),
    ):
        value = record.get(source)
        if isinstance(value, str) and len(value) <= 160:
            event[target] = value

    message = record.get("message")
    if isinstance(message, dict):
        usage = message.get("usage")
        if isinstance(usage, dict):
            allowed = (
                "input_tokens",
                "output_tokens",
                "cache_creation_input_tokens",
                "cache_read_input_tokens",
            )
            event["usage"] = {
                k: v
                for k in allowed
                if isinstance((v := usage.get(k)), int)
                and not isinstance(v, bool)
                and v >= 0
            }
        content = message.get("content")
        if isinstance(content, list):
            tool_names = [
                block["name"]
                for block in content
                if isinstance(block, dict)
                and block.get("type") == "tool_use"
                and isinstance(block.get("name"), str)
                and len(block["name"]) <= 120
            ]
            if tool_names:
                event["tool_names"] = tool_names[:20]
    return event


def read_session_metadata(
    path: str | Path,
    *,
    offset: int = 0,
    max_events: int = 100,
    max_line_bytes: int = MAX_LINE_BYTES,
) -> tuple[list[dict[str, Any]], int]:
    """Return (safe events, next byte offset) without consuming partial lines.

    The caller owns the cursor and must persist it if restart-resume is wanted.
    A truncated file resets to offset zero; the caller should deduplicate
    events by their optional event_id across rotations/restarts.
    """
    if offset < 0 or max_events < 1 or max_line_bytes < 128:
        raise ValueError("invalid offset or limits")
    file_path = Path(path)
    if file_path.is_symlink():
        raise ValueError("symlinked session logs are not allowed")
    events: list[dict[str, Any]] = []
    with file_path.open("rb") as stream:
        stream.seek(0, 2)
        length = stream.tell()
        stream.seek(offset if offset <= length else 0)
        while len(events) < max_events:
            start = stream.tell()
            raw = stream.readline(max_line_bytes + 1)
            if not raw:
                break
            if not raw.endswith(b"\n"):
                if len(raw) <= max_line_bytes:
                    stream.seek(start)  # Partial line: revisit when appended.
                    break
                # Oversized event: skip safely without retaining its content.
                while raw and not raw.endswith(b"\n"):
                    raw = stream.readline(max_line_bytes + 1)
                continue
            if len(raw) > max_line_bytes:
                continue
            try:
                record = json.loads(raw)
            except (UnicodeDecodeError, ValueError):
                continue
            if isinstance(record, dict):
                events.append(_metadata(record))
        return events, stream.tell()
