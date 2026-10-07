"""Il Command Center (Ctrl+K / voce): comandi tipizzati passati dal broker.

Ogni comando viene parsato in un'azione tipizzata e autorizzato dal Capability
Broker prima dell'esecuzione. I comandi ambigui o negati non producono effetti.
"""

from __future__ import annotations

from dataclasses import dataclass

# verbo digitato -> azione tipizzata (capability)
VERBS = {
    "vai": "navigate",
    "apri": "open_file",
    "modello": "select_model",
    "missione": "start_mission",
    "promuovi": "promote_model",
    "rollback": "rollback_model",
    "ferma": "stop",
}


@dataclass(frozen=True)
class CommandResult:
    status: str  # ok | denied | ambiguous | unavailable
    action: str = ""
    target: str = ""
    detail: str = ""

    def ok(self) -> bool:
        return self.status == "ok"


class CommandCenter:
    def __init__(self, broker) -> None:
        self.broker = broker  # .check(action) -> None, alza Denied se vietato

    def run(self, command_text: str) -> CommandResult:
        parsed = self.parse(command_text)
        if parsed is None:
            return CommandResult(status="ambiguous", detail="comando non riconosciuto")
        action, target = parsed
        if not target:
            return CommandResult(
                status="ambiguous", action=action, detail="manca l'oggetto"
            )
        try:
            self.broker.check(action)
        except Exception:  # noqa: BLE001 — il broker può alzare Denied/ScopeError
            return CommandResult(status="denied", action=action, target=target)
        return CommandResult(status="ok", action=action, target=target)

    @staticmethod
    def parse(command_text: str) -> tuple[str, str] | None:
        tokens = (command_text or "").strip().lower().split()
        if not tokens:
            return None
        action = VERBS.get(tokens[0])
        if action is None:
            return None
        return action, " ".join(tokens[1:])
