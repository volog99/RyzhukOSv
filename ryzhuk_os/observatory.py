"""Il Cognitive Observatory: corsie, timeline e labelling dei fatti.

Ogni evento riceve un truth label (observed/declared/inferred/verified/
contradicted/unavailable) senza inventare reasoning protetto dal provider.
Le corsie raggruppano gli eventi per agente; il timeline è ordinato per tempo.
"""

from __future__ import annotations

from ryzhuk_os.contracts.cognitive import TRUTH_LABELS

_KIND_LABEL = {
    "thinking": "declared",
    "reasoning": "declared",
    "decision": "declared",
    "test": "verified",
    "verification": "verified",
    "result": "verified",
    "observation": "observed",
    "tool_call": "observed",
    "action": "observed",
    "file": "observed",
    "network": "observed",
    "inference": "inferred",
    "hypothesis": "inferred",
    "contradiction": "contradicted",
}


def label_event(event: dict) -> str:
    """Etichetta un evento; un label esplicito valido vince, altrimenti il kind."""
    label = event.get("label")
    if label in TRUTH_LABELS:
        return label
    return _KIND_LABEL.get(event.get("kind", ""), "unavailable")


def group_by_agent(events: list[dict]) -> dict:
    lanes: dict[str, list[dict]] = {}
    for event in events:
        agent = event.get("agent_id") or event.get("agent") or "?"
        lanes.setdefault(agent, []).append(event)
    return lanes


def sort_timeline(events: list[dict]) -> list[dict]:
    return sorted(events, key=lambda e: e.get("timestamp", ""))


def anomaly_only(events: list[dict]) -> list[dict]:
    return [e for e in events if e.get("anomaly")]
