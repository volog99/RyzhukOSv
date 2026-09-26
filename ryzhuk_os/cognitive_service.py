"""La facciata del Cognitive Operating Environment: un solo punto JSON.

Compone shell adattiva, Command Center, Owner Inbox e stato di salute in
un'unica API serializzabile per il frontend e la voce. Non duplica memoria,
audit, gateway, governor o registry dei Pacchetti 1–4.
"""

from __future__ import annotations

from dataclasses import asdict

from ryzhuk_os.cognitive_shell import MODES, normalize_layout
from ryzhuk_os.command_center import CommandCenter
from ryzhuk_os.health import HealthCheck, summarize
from ryzhuk_os.owner_inbox import InboxItem, OwnerInbox


class _AllowAll:
    def check(self, action: str) -> None:
        return None


class CognitiveService:
    def __init__(self, broker=None) -> None:
        self.broker = broker or _AllowAll()
        self.commands = CommandCenter(self.broker)
        self.inbox = OwnerInbox()
        self.layout = normalize_layout({}, ("monitor-1",))
        self._health = [
            HealthCheck("assistente", "healthy"),
            HealthCheck("voce", "healthy"),
            HealthCheck("modelli", "healthy"),
            HealthCheck("memoria", "healthy"),
            HealthCheck("database", "healthy"),
            HealthCheck("governor", "healthy"),
            HealthCheck("gpu", "healthy"),
            HealthCheck("disco", "healthy"),
        ]

    def state(self) -> dict:
        return {
            "modes": list(MODES),
            "layout": self.layout.to_dict(),
            "health": summarize(self._health),
            "inbox": [asdict(i) for i in self.inbox.pending()],
        }

    def run_command(self, text: str) -> dict:
        result = self.commands.run(text)
        return {
            "status": result.status,
            "action": result.action,
            "target": result.target,
            "detail": result.detail,
        }

    def set_layout(self, data: dict) -> dict:
        self.layout = normalize_layout(data, ("monitor-1",))
        return self.layout.to_dict()

    def enqueue(self, item: InboxItem) -> dict:
        self.inbox.enqueue(item)
        return asdict(item)

    def inbox_act(self, item_id: str, action: str, current_hash: str = "") -> dict:
        return asdict(self.inbox.act(item_id, action, current_hash))


SERVICE = CognitiveService()
