"""L'Owner Inbox: una coda unica di autorizzazioni con scadenza e binding.

Ogni voce lega l'approvazione all'hash esatto della risorsa; una voce scaduta o
con hash cambiato non è approvabile. Le azioni (approve/deny/postpone) non
perdono lo stato della missione: la voce resta tracciata.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from ryzhuk_os.contracts.common import ContractValidationError, require_text, utc_now

INBOX_KINDS = ("approval", "cost", "promotion", "anomaly", "review")
INBOX_STATES = ("pending", "approved", "denied", "postponed")
ACTIONS = ("approve", "deny", "postpone")


@dataclass(frozen=True)
class InboxItem:
    id: str
    kind: str
    resource_ref: str
    resource_hash: str = ""
    detail: str = ""
    expires_at: str = ""
    state: str = "pending"
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        require_text("id", self.id)
        require_text("resource_ref", self.resource_ref)
        if self.kind not in INBOX_KINDS:
            raise ContractValidationError("unknown inbox kind: " + self.kind)
        if self.state not in INBOX_STATES:
            raise ContractValidationError("unknown inbox state: " + self.state)


class OwnerInbox:
    def __init__(self, now: str = "") -> None:
        self.now = now
        self._items: dict[str, InboxItem] = {}

    def enqueue(self, item: InboxItem) -> InboxItem:
        self._items[item.id] = item
        return item

    def act(self, item_id: str, action: str, current_hash: str = "") -> InboxItem:
        item = self._items.get(item_id)
        if item is None:
            raise KeyError(item_id)
        if action not in ACTIONS:
            raise ContractValidationError("unknown action: " + action)
        if item.state != "pending":
            raise ContractValidationError("item already resolved")
        if self.now and item.expires_at and item.expires_at <= self.now:
            raise ContractValidationError("stale approval: expired")
        if (
            action == "approve"
            and item.resource_hash
            and current_hash != item.resource_hash
        ):
            raise ContractValidationError("resource hash mismatch")
        return self._set(
            item_id,
            replace(
                item,
                state={
                    "approve": "approved",
                    "deny": "denied",
                    "postpone": "postponed",
                }[action],
            ),
        )

    def pending(self) -> tuple[InboxItem, ...]:
        return tuple(i for i in self._items.values() if i.state == "pending")

    def get(self, item_id: str) -> InboxItem | None:
        return self._items.get(item_id)

    def _set(self, item_id: str, item: InboxItem) -> InboxItem:
        self._items[item_id] = item
        return item


def inspect_resource(resource: dict) -> dict:
    """Una vista uniforme per ogni risorsa, senza mai esporre segreti o credenziali."""
    safe: dict = {}
    for key, value in (resource or {}).items():
        lowered = key.lower()
        if any(
            marker in lowered
            for marker in ("secret", "password", "token", "key", "credential")
        ):
            continue
        safe[key] = value
    return {
        "kind": safe.get("kind", ""),
        "id": safe.get("id", ""),
        "name": safe.get("name", ""),
        "state": safe.get("state", ""),
        "owner": safe.get("owner", ""),
    }
