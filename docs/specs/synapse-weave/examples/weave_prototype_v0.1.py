#!/usr/bin/env python3
"""Ryzhuk Weave — demo educativa, non sicura per codice esterno.

Simula due agenti che propongono modifiche concorrenti a due funzioni dello
stesso file Python. L'integrazione conserva entrambi i contributi quando i
simboli di partenza non sono cambiati e ferma collisioni sullo stesso simbolo.

SOLO libreria standard. Non tocca i repository dell'utente.
NON fornisce sandbox, commit atomico multi-file o verifiche di sicurezza reali.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def get_top_level_function(source: str, name: str) -> tuple[int, int, str]:
    """Restituisce intervallo di righe e sorgente di una funzione top-level."""
    tree = ast.parse(source)
    hits = [node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == name]
    if len(hits) != 1:
        raise ValueError(f"Simbolo {name!r} assente o ambiguo")
    node = hits[0]
    if node.decorator_list:
        raise ValueError("Il dimostratore non gestisce decorator")
    lines = source.splitlines(keepends=True)
    first = node.lineno - 1
    end = node.end_lineno
    return first, end, "".join(lines[first:end])


@dataclass(frozen=True)
class Proposal:
    agent: str
    requirement: str
    symbol: str
    base_revision: int
    original_symbol_hash: str
    replacement: str
    test_name: str


@dataclass(frozen=True)
class Result:
    accepted: bool
    status: str
    revision: int
    explanation: str


class WeaveDemo:
    def __init__(self, target: Path):
        self.target = target
        self.revision = 0
        self._lock = threading.RLock()
        self._requirements: list[str] = []
        self._log = target.with_suffix(".journal.jsonl")
        self._tests: dict[str, Callable[[dict], None]] = {
            "reject_empty_name": self._test_reject_empty_name,
            "audit_cancel": self._test_audit_cancel,
        }

    @staticmethod
    def _test_reject_empty_name(namespace: dict) -> None:
        try:
            namespace["create_booking"]("")
        except ValueError:
            return
        raise AssertionError("Il nome vuoto deve essere rifiutato")

    @staticmethod
    def _test_audit_cancel(namespace: dict) -> None:
        obj = namespace["create_booking"]("Marta")
        cancelled = namespace["cancel_booking"](obj)
        assert "cancelled" in cancelled.get("events", []), "Audit non presente"

    def snapshot(self, symbol: str) -> tuple[int, str]:
        with self._lock:
            _, _, code = get_top_level_function(self.target.read_text(), symbol)
            return self.revision, digest(code)

    def propose(self, proposal: Proposal) -> Result:
        with self._lock:
            source = self.target.read_text(encoding="utf-8")
            try:
                first, end, current = get_top_level_function(source, proposal.symbol)
            except (SyntaxError, ValueError) as exc:
                return Result(False, "INVALID_TARGET", self.revision, str(exc))

            # Il file puo' essere stato aggiornato dall'altro agente; controlliamo
            # la versione del SIMBOLO, non solo quella dell'intero file.
            if digest(current) != proposal.original_symbol_hash:
                return Result(False, "CONFLICT", self.revision,
                              "Stesso simbolo gia' modificato: nessun overwrite")

            try:
                replacement_tree = ast.parse(proposal.replacement)
                if len(replacement_tree.body) != 1 or not isinstance(
                    replacement_tree.body[0], (ast.FunctionDef, ast.AsyncFunctionDef)
                ) or replacement_tree.body[0].name != proposal.symbol:
                    raise ValueError("La patch deve contenere solo la funzione dichiarata")

                lines = source.splitlines(keepends=True)
                replacement = proposal.replacement.rstrip() + "\n"
                candidate = "".join(lines[:first]) + replacement + "".join(lines[end:])
                # NOTA: exec serve esclusivamente sui frammenti statici inclusi
                # nella demo. NON eseguire codice di agenti esterni fuori sandbox.
                namespace: dict = {}
                exec(compile(candidate, str(self.target), "exec"), {"__builtins__": __builtins__}, namespace)
                valid = namespace["create_booking"]("Marta")
                assert valid["status"] == "active"
                cancelled = namespace["cancel_booking"](valid)
                assert cancelled["status"] == "cancelled"
                required_tests = [*self._requirements, proposal.test_name]
                for test in dict.fromkeys(required_tests):
                    self._tests[test](namespace)
            except Exception as exc:
                return Result(False, "VERIFICATION_FAILED", self.revision,
                              f"Test o sintassi: {exc}")

            # Sostituzione atomica di UN file: non e' una transazione completa
            # tra piu' file e journal; la specifica prevede manifesto + DB.
            fd, tmp_name = tempfile.mkstemp(prefix=".weave-", dir=str(self.target.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    file.write(candidate)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(tmp_name, self.target)
            finally:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)

            self.revision += 1
            self._requirements.append(proposal.test_name)
            event = {
                "event": "transaction.committed", "agent": proposal.agent,
                "requirement": proposal.requirement, "symbol": proposal.symbol,
                "base_revision": proposal.base_revision,
                "new_revision": self.revision, "file_hash": digest(candidate),
                "tests": list(dict.fromkeys(self._requirements)),
            }
            with self._log.open("a", encoding="utf-8") as journal:
                journal.write(json.dumps(event, ensure_ascii=False) + "\n")
            return Result(True, "COMMITTED", self.revision, "Gate dimostrativi superati")


ORIGINAL = '''def create_booking(name):
    return {"name": name, "status": "active"}


def cancel_booking(booking):
    booking["status"] = "cancelled"
    return booking
'''

CREATE_NEW = '''def create_booking(name):
    if not name.strip():
        raise ValueError("Il nome è obbligatorio")
    return {"name": name, "status": "active"}
'''

CANCEL_NEW = '''def cancel_booking(booking):
    booking["status"] = "cancelled"
    booking.setdefault("events", []).append("cancelled")
    return booking
'''

COLLIDING_CHANGE = '''def create_booking(name):
    return {"name": name, "status": "active", "alternative": True}
'''


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="ryzhuk-weave-demo-") as root:
        target = Path(root) / "booking.py"
        target.write_text(ORIGINAL, encoding="utf-8")
        weave = WeaveDemo(target)
        base_a, hash_a = weave.snapshot("create_booking")
        base_b, hash_b = weave.snapshot("cancel_booking")
        assert base_a == base_b == 0

        first = Proposal("Claude", "BOOK-12", "create_booking", base_a,
                         hash_a, CREATE_NEW, "reject_empty_name")
        second = Proposal("GPT", "BOOK-13", "cancel_booking", base_b,
                          hash_b, CANCEL_NEW, "audit_cancel")

        # Le due proposte partono davvero dalla stessa revisione; si contendono
        # il commit, gestito dalla serratura centrale.
        barrier = threading.Barrier(2)
        results: dict[str, Result] = {}

        def agent_run(name: str, proposal: Proposal) -> None:
            barrier.wait()
            results[name] = weave.propose(proposal)

        a = threading.Thread(target=agent_run, args=("Claude", first))
        b = threading.Thread(target=agent_run, args=("GPT", second))
        a.start()
        b.start()
        a.join()
        b.join()

        assert all(r.accepted for r in results.values()), results
        assert weave.revision == 2
        actual = target.read_text(encoding="utf-8")
        assert "raise ValueError" in actual and 'append("cancelled")' in actual

        stale = Proposal("DeepSeek", "BOOK-14", "create_booking", base_a,
                         hash_a, COLLIDING_CHANGE, "reject_empty_name")
        clash = weave.propose(stale)
        assert not clash.accepted and clash.status == "CONFLICT", clash

        print("RYZHUK WEAVE — DIMOSTRAZIONE")
        print("✓ Due agenti hanno proposto modifiche allo stesso file dallo snapshot 0")
        for name, result in sorted(results.items()):
            print(f"✓ {name}: {result.status}, revisione {result.revision}")
        print("✓ Entrambe le modifiche presenti nel file ufficiale")
        print("✓ Requisiti di entrambi gli agenti verificati in ogni commit")
        print(f"✓ Terzo agente, stessa funzione obsoleta: {clash.status}")
        print("✓ Nessuna scrittura effettuata su repository reali")
        print("\nCODICE FINALE:\n" + actual)
        print("JOURNAL:\n" + weave._log.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()