"""Il registro che nessuno puo' riscrivere di nascosto.

Un file di testo, una riga per azione, mai riaperto in scrittura: si aggiunge
in fondo e basta. Ogni riga porta l'impronta della riga precedente e una firma
calcolata con una chiave che sta sul tuo computer, cosi' la catena regge solo
se nessuno ha toccato niente. Cambiare una parola a meta' registro obbliga a
rifare la firma di quella riga e di tutte quelle dopo: senza la chiave non si
puo', con la chiave si vede lo stesso perche' il controllo dice **a quale riga**
la catena si e' spezzata.

Quello che questo fa e quello che non fa, detto chiaro:

    fa       rende la manomissione RILEVABILE, riga per riga
    fa       tiene separati operatore e modelli, con nome, servizio e modello
    non fa   impedire a un amministratore di cancellare il file
    non fa   impedire a chi ha la chiave di rifare l'intera catena

Chi ti promette un file «immodificabile» su un computer dove sei
amministratore ti sta vendendo qualcosa. Qui la promessa e' un'altra e si puo'
mantenere: **se qualcuno tocca il registro, te ne accorgi**. Per accorgertene
anche nel caso peggiore — chiave compresa — l'impronta di testa e' scritta nel
pannello: annotala ogni tanto fuori dal computer, e nessuna riscrittura potra'
tornare indietro senza che il confronto la sveli.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path

__authoritative_service__ = "audit"

VERSION = "v1"
GENESIS = "0" * 64
# La voce di costo (S01): la spesa del giorno e del mese si somma da qui.
COST_ACTION = "costo"

CAMPI = (
    "seq",
    "at",
    "actor",
    "actorId",
    "actorName",
    "provider",
    "model",
    "action",
    "detail",
    "outcome",
    "why",
)

# Un file, un solo scrittore. Due oggetti che scrivono lo stesso registro
# ognuno con la propria idea di «ultima riga» producono una catena spezzata
# senza che nessuno abbia manomesso niente: il registro perderebbe di senso
# proprio per colpa di chi lo tiene.
_APERTI: dict[str, "Ledger"] = {}
_APERTI_LOCK = threading.Lock()


def open_ledger(path, key: bytes | None = None) -> "Ledger":
    """Il registro di quel file: sempre lo stesso oggetto, dentro un processo."""
    resolved = str(Path(path).resolve())
    with _APERTI_LOCK:
        existing = _APERTI.get(resolved)
        if existing is None:
            existing = Ledger(Path(path), key)
            _APERTI[resolved] = existing
        return existing


class Ledger:
    """Il file, la chiave e la catena."""

    def __init__(self, path: Path, key: bytes | None = None) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.key = key or self._load_key()
        self._lock = threading.Lock()
        self._last = self._read_last()
        self._size = self.path.stat().st_size if self.path.exists() else 0
        self._costs: list[tuple[float, float]] = []
        self._cost_ids: set[str] = set()
        self._task_costs: dict[str, float] = {}
        self._costs_offset = 0

    # -- chiave --------------------------------------------------------

    def _load_key(self) -> bytes:
        """La chiave della firma, creata al primo avvio e protetta come le altre."""
        from .store import seal, unseal  # importazione tardiva: niente giri

        keyfile = self.path.with_suffix(".key")
        if keyfile.exists():
            stored = keyfile.read_text(encoding="utf-8").strip()
            if stored:
                return unseal(stored).encode("utf-8")
        fresh = hashlib.sha256(os.urandom(32)).hexdigest()
        keyfile.write_text(seal(fresh), encoding="utf-8")
        return fresh.encode("utf-8")

    # -- scrittura -----------------------------------------------------

    def _read_last(self) -> dict:
        """L'ultima riga, per sapere da dove riprende la catena."""
        if not self.path.exists():
            return {"seq": 0, "mac": GENESIS}
        last = {"seq": 0, "mac": GENESIS}
        with self.path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(row, dict) and row.get("mac"):
                    last = row
        return last

    def canonical(self, row: dict) -> str:
        """La stringa firmata. Non si tocca piu': cambiarla invalida il passato."""
        parts = [VERSION] + [str(row.get(name, "")) for name in CAMPI]
        parts.append(row.get("prev", GENESIS))
        return "|".join(part.replace("|", "¦") for part in parts)

    def sign(self, row: dict) -> str:
        return hmac.new(self.key, self.canonical(row).encode("utf-8"), hashlib.sha256).hexdigest()

    def write(
        self,
        action: str,
        outcome: str,
        actor: str = "operatore",
        agent: dict | None = None,
        detail: str = "",
        why: str = "",
    ) -> dict:
        """Aggiunge una riga. Solo in fondo, mai altrove.

        `actor` distingue chi ha agito: «operatore» sei tu, «agente» e' un
        modello — e in quel caso restano scritti il suo nome, il servizio e il
        modello esatto, cosi' a distanza di mesi si sa chi ha fatto cosa.
        """
        agent = agent or {}
        with self._lock:
            # Se il file e' cresciuto senza di noi — un altro processo, una
            # copia aperta altrove — si riparte dalla sua ultima riga invece
            # di agganciarsi a una che non e' piu' l'ultima.
            actual = self.path.stat().st_size if self.path.exists() else 0
            if actual != self._size:
                self._last = self._read_last()
                self._size = actual
            row = {
                "seq": int(self._last.get("seq", 0)) + 1,
                "at": round(time.time(), 3),
                "actor": actor,
                "actorId": agent.get("id", ""),
                "actorName": agent.get("name", "") or ("operatore" if actor == "operatore" else ""),
                "provider": agent.get("provider", ""),
                "model": agent.get("model", ""),
                "action": action,
                "detail": (detail or "")[:600],
                "outcome": outcome,
                "why": (why or "")[:300],
                "prev": self._last.get("mac", GENESIS),
            }
            row["mac"] = self.sign(row)
            # "a" e nient'altro: il file non viene mai riaperto in scrittura
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            self._last = row
            self._size = self.path.stat().st_size
        return row

    # -- voci di costo (S01) -------------------------------------------

    def write_cost(self, entry, outcome: str = "registrato", agent: dict | None = None) -> dict:
        """Una voce di costo nel registro firmato: il registro costi unico.

        `entry` e' un `CostLedgerEntry` (o qualunque oggetto con `to_dict()`
        nella stessa forma). Nel dettaglio vanno solo identificativi, token e
        importi, in JSON compatto: mai testo libero preso dalla chiamata, cosi'
        una chiave o un segreto non hanno una strada per arrivarci.
        """
        data = entry.to_dict()
        detail = {
            "id": str(data.get("id", ""))[:64],
            "res": str(data.get("reservationId", ""))[:64],
            "task": str(data.get("taskId", ""))[:64],
            "prov": str(data.get("provider", ""))[:64],
            "model": str(data.get("model", ""))[:120],
            "in": int(data.get("inputTokens") or 0),
            "out": int(data.get("outputTokens") or 0),
            "stima": str(data.get("estimatedCost", "0")),
            "usd": str(data.get("actualCost", "0")),
            "src": str(data.get("costSource", ""))[:20],
        }
        return self.write(
            COST_ACTION,
            outcome,
            actor="agente" if agent else "sistema",
            agent=agent,
            detail=json.dumps(detail, ensure_ascii=False, separators=(",", ":")),
            why=str(data.get("reason", "")),
        )

    def spent_since(self, since: float) -> float:
        """Dollari delle voci di costo scritte da `since` (epoch) in poi.

        Lettura incrementale: si ricorda fin dove ha letto e, alla chiamata
        dopo, legge solo le righe nuove. Un file piu' corto di prima (copiato
        o sostituito) si rilegge da capo.
        """
        with self._lock:
            self._scan_costs()
            return round(sum(usd for at, usd in self._costs if at >= since), 6)

    def first_cost_at(self) -> float | None:
        """L'istante (epoch) della prima voce di costo, None se non ce n'e'."""
        with self._lock:
            self._scan_costs()
            return min((at for at, _ in self._costs), default=None)

    def has_cost(self, entry_id: str) -> bool:
        """Quella voce (per esempio l'id di un messaggio) ha gia' il suo costo qui?"""
        with self._lock:
            self._scan_costs()
            return bool(entry_id) and str(entry_id)[:64] in self._cost_ids

    def spent_on_task(self, task_id: str) -> float:
        """Dollari delle voci di costo di quell'incarico (S20: la ripresa legge qui)."""
        key = str(task_id or "")[:64]
        if not key:
            return 0.0
        with self._lock:
            self._scan_costs()
            return round(self._task_costs.get(key, 0.0), 6)

    def _forget_costs(self) -> None:
        self._costs, self._cost_ids, self._costs_offset = [], set(), 0
        self._task_costs = {}

    def _scan_costs(self) -> None:
        if not self.path.exists():
            self._forget_costs()
            return
        size = self.path.stat().st_size
        if size < self._costs_offset:
            self._forget_costs()
        if size == self._costs_offset:
            return
        with self.path.open("rb") as handle:
            handle.seek(self._costs_offset)
            chunk = handle.read(size - self._costs_offset)
        end = chunk.rfind(b"\n") + 1  # una riga a meta' si legge la volta dopo
        for line in chunk[:end].splitlines():
            if COST_ACTION.encode("utf-8") not in line:
                continue
            try:
                row = json.loads(line.decode("utf-8", errors="replace"))
                if row.get("action") != COST_ACTION:
                    continue
                detail = json.loads(row.get("detail") or "{}")
                usd = max(0.0, float(detail.get("usd") or 0))
                self._costs.append((float(row.get("at") or 0), usd))
                self._cost_ids.add(str(detail.get("id") or ""))
                task = str(detail.get("task") or "")
                if task:
                    self._task_costs[task] = self._task_costs.get(task, 0.0) + usd
            except (ValueError, TypeError, AttributeError):
                continue
        self._costs_offset += end

    # -- lettura e controllo -------------------------------------------

    def read(self, limit: int = 200, actor: str = "") -> list[dict]:
        """Le ultime righe, piu' recenti per prime."""
        rows: list[dict] = []
        if not self.path.exists():
            return rows
        with self.path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    rows.append(
                        {
                            "seq": None,
                            "action": "riga illeggibile",
                            "outcome": "sospetta",
                            "detail": line[:120],
                        }
                    )
                    continue
                if actor and row.get("actor") != actor:
                    continue
                rows.append(row)
        return rows[-limit:][::-1]

    def verify(self) -> dict:
        """Ricalcola tutta la catena e dice se e dove si e' spezzata."""
        if not self.path.exists():
            return {
                "ok": True,
                "lines": 0,
                "head": GENESIS,
                "why": "registro ancora vuoto",
            }
        previous = GENESIS
        expected = 1
        count = 0
        with self.path.open("r", encoding="utf-8", errors="replace") as handle:
            for number, line in enumerate(handle, start=1):
                line = line.strip()
                if not line:
                    continue
                count += 1
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    return {
                        "ok": False,
                        "line": number,
                        "lines": count,
                        "why": "riga illeggibile: qualcuno ha scritto qui",
                    }
                if row.get("prev") != previous:
                    return {
                        "ok": False,
                        "line": number,
                        "lines": count,
                        "why": "la riga non si aggancia alla precedente:"
                        " qualcosa e' stato tolto o cambiato",
                    }
                if int(row.get("seq") or 0) != expected:
                    return {
                        "ok": False,
                        "line": number,
                        "lines": count,
                        "why": f"numero di riga fuori posto: atteso {expected}",
                    }
                if not hmac.compare_digest(row.get("mac", ""), self.sign(row)):
                    return {
                        "ok": False,
                        "line": number,
                        "lines": count,
                        "why": "la firma non torna: la riga e' stata modificata",
                    }
                previous = row["mac"]
                expected += 1
        return {
            "ok": True,
            "lines": count,
            "head": previous,
            "why": "catena integra dalla prima riga all'ultima",
        }

    def head(self) -> str:
        """L'impronta dell'ultima riga: annotala fuori dal computer, ogni tanto."""
        return self._last.get("mac", GENESIS)
