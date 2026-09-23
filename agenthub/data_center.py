"""Il Data & Learning Center: un solo punto JSON per capture, lineage, feedback (D11)."""

from __future__ import annotations

from agenthub.feedback import FeedbackStore
from agenthub.lineage import LineageGraph
from agenthub.vault import EventVault


class DataCenter:
    def __init__(self) -> None:
        self.vault = EventVault()
        self.lineage = LineageGraph()
        self.feedback = FeedbackStore()

    def state(self) -> dict:
        return {
            "vaultSize": self.vault.size(),
            "vaultIntegrity": self.vault.verify(),
            "lineageNodes": self.lineage.node_count(),
            "feedbackCount": len(self.feedback.active()),
        }

    def capture(self, event: dict) -> dict:
        event_id = self.vault.append(event)
        return {"eventId": event_id, "integrity": self.vault.verify()}

    def link(self, child: str, parent: str, kind: str) -> dict:
        self.lineage.link(child, parent, kind)
        return {"child": child, "parent": parent}


SERVICE = DataCenter()
