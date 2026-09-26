"""Il Feedback Studio: etichette rapide, A/B, catena di revisioni immutabile.

Il feedback del proprietario è esplicito e prevale sui segnali impliciti. Le
revisioni formano una catena immutabile via parent_id; il ritiro non cancella,
marca solo come ritirato.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ryzhuk_os.contracts.common import ContractValidationError, require_text, utc_now

QUICK_LABELS = (
    "correct",
    "wrong",
    "almost",
    "too_long",
    "too_short",
    "not_understood",
    "useless_question",
    "permission_correct",
    "permission_wrong",
    "edit_improved",
    "edit_worsened",
    "ab_choice",
)


@dataclass(frozen=True)
class Feedback:
    id: str
    label: str
    target_ref: str
    preferred: str = ""
    span: str = ""
    explanation: str = ""
    author: str = "owner"  # "owner" = esplicito; altro = implicito
    parent_id: str = ""
    withdrawn: bool = False
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("target_ref", self.target_ref)
        if self.label not in QUICK_LABELS:
            raise ContractValidationError("unknown feedback label: " + self.label)


class FeedbackStore:
    def __init__(self) -> None:
        self._items: dict[str, Feedback] = {}

    def add(self, feedback: Feedback) -> Feedback:
        self._items[feedback.id] = feedback
        return feedback

    def withdraw(self, feedback_id: str) -> Feedback:
        item = self._items[feedback_id]
        return self._set(feedback_id, replace(item, withdrawn=True))

    def chain(self, feedback_id: str) -> tuple[Feedback, ...]:
        """La catena di revisioni, dal feedback dato fino alla radice."""
        chain = []
        current = self._items.get(feedback_id)
        seen = set()
        while current is not None and current.id not in seen:
            seen.add(current.id)
            chain.append(current)
            current = self._items.get(current.parent_id) if current.parent_id else None
        return tuple(chain)

    def active(self) -> tuple[Feedback, ...]:
        return tuple(f for f in self._items.values() if not f.withdrawn)

    def _set(self, feedback_id: str, feedback: Feedback) -> Feedback:
        self._items[feedback_id] = feedback
        return feedback
