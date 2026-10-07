"""Il Data & Learning Center: un solo punto JSON per capture, lineage, feedback,

qualità, revoca e raccomandazione (D11). Ogni funzione backend ha quindi un
percorso frontend/vocale.
"""

from __future__ import annotations

from ryzhuk_os.contamination import GoldenEvaluationSet
from ryzhuk_os.feedback import Feedback, FeedbackStore
from ryzhuk_os.improvement_recommender import recommend
from ryzhuk_os.lineage import LineageGraph
from ryzhuk_os.quality import score_record
from ryzhuk_os.revocation import RevocationTracker
from ryzhuk_os.vault import EventVault


class DataCenter:
    def __init__(self) -> None:
        self.vault = EventVault()
        self.lineage = LineageGraph()
        self.feedback = FeedbackStore()
        self.revocation = RevocationTracker()
        self.golden = GoldenEvaluationSet([])

    def state(self) -> dict:
        return {
            "vaultSize": self.vault.size(),
            "vaultIntegrity": self.vault.verify(),
            "lineageNodes": self.lineage.node_count(),
            "feedbackCount": len(self.feedback.active()),
            "revokedCount": self.revocation.revoked_count(),
        }

    def capture(self, event: dict) -> dict:
        event_id = self.vault.append(event)
        return {"eventId": event_id, "integrity": self.vault.verify()}

    def link(self, child: str, parent: str, kind: str) -> dict:
        self.lineage.link(child, parent, kind)
        return {"child": child, "parent": parent}

    def add_feedback(
        self, feedback_id: str, label: str, target_ref: str, preferred: str = ""
    ) -> dict:
        item = Feedback(
            id=feedback_id, label=label, target_ref=target_ref, preferred=preferred
        )
        self.feedback.add(item)
        return {"id": item.id, "label": item.label}

    def revoke(self, source_id: str) -> dict:
        self.revocation.revoke(source_id)
        return {"revoked": source_id}

    def score(self, factors: dict) -> dict:
        return {"score": score_record(factors)}

    def recommend(self, problem: str, possible_fixes: list[str]) -> dict:
        return {"recommendation": recommend(problem, tuple(possible_fixes))}


SERVICE = DataCenter()
