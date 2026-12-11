"""Ripresa dei Progetti-run dopo il riavvio (MZ4d; spec motore L2, criteri 22 e 42).

`recover(store, motore)` rimette in coda le tappe a meta' dei Progetti-run attivi. Il pacchetto
del motore non importa i moduli autorevoli: freno, permesso, registro e decisione sull'ultima
esecuzione arrivano dalle porte di `motore` (versione governata: `GovernedRecovery` in
`durable_execution.py`, che espone `recover()`). Il ciclo del gestore e' di AS7b, che la chiama
da `requeue_on_boot(store, motore)`.

Regole:
- archivio in sola lettura, freno tirato o motore in pausa: nulla riparte;
- le tappe chiuse non si rifanno: riparte una tappa `running`, o `queued` gia' partita (con una
  voce in coda o un passo in `stage_runs`); quelle mai partite le avvia il gestore;
- all'avvio (`all_avvio=True`) una voce presa e' morta solo se il blocco del suo avvio e'
  libero (`blocco_avvio`), anche col battito recente; senza id vale la scadenza del battito;
- la voce ripresa porta ramo, PR e pacchetto aggiornati, scritti col CAS sul battito;
- un'esecuzione senza esito confermato non riparte da sola, va verificata (niente doppie PR);
- la voce in coda si scrive una sola volta (`enqueue_once`) e porta ramo e PR gia' aperti;
- il permesso e la sua riga nel registro vengono prima della voce in coda;
- un errore resta sul run o sulla tappa dove nasce e il giro continua sugli altri.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

from ryzhuk_os.contracts.work_order import WorkOrder
from ryzhuk_os.durable import heartbeat_age, normalize_status

LOG = logging.getLogger(__name__)

RIPRENDIBILI = frozenset({"queued", "running"})
PAUSA_DA = ("agentId", "bossId")
SOLA_LETTURA = "l'archivio e' di una versione piu' nuova: si apre solo in lettura"
RUN_NON_RIUSCITO = "ripresa del progetto non riuscita: resta com'era, si riprova al prossimo giro"
TAPPA_NON_RIUSCITA = "ripresa della tappa non riuscita: resta com'era, si riprova al prossimo giro"
SESSIONI_NON_RIUSCITE = "tappa in coda, ma le sue sessioni non sono ripartite"
DA_VERIFICARE = {
    "verify": "esito del tentativo precedente non confermato: verifica prima di riprovare",
}


@dataclass(frozen=True)
class EsitoRipresa:
    """Cosa ha fatto un giro di ripresa; vuoto quando non c'era nulla da riprendere."""

    riprese: tuple[str, ...] = ()
    gia_in_coda: tuple[str, ...] = ()
    in_pausa: tuple[str, ...] = ()
    da_verificare: tuple[tuple[str, str], ...] = ()
    proposte: tuple[str, ...] = ()
    sessioni: int = 0
    errori: tuple[tuple[str, str], ...] = ()
    fermo: str = ""

    @property
    def totale(self) -> int:
        """Le tappe toccate dal giro, in qualunque modo."""
        return (
            len(self.riprese)
            + len(self.gia_in_coda)
            + len(self.in_pausa)
            + len(self.da_verificare)
            + len(self.proposte)
            + len(self.errori)
        )


class MotoreRipresa(Protocol):
    """Le porte che la ripresa usa; nessuna tocca gli interni di un altro modulo."""

    scadenza_battito: float
    priorita: int

    def fermo(self) -> str:
        """Il motivo per cui nulla puo' ripartire (freno, pausa del motore), oppure vuoto."""

    def in_pausa(self, agente: str) -> bool:
        """Vero se l'agente della tappa e' in pausa dalla plancia."""

    def decisione(self, work_order_id: str) -> tuple[str, int]:
        """`fresh`, `finish`, `verify` o `done`, con la posizione dell'ultimo checkpoint."""

    def autorizza(self, dettaglio: str) -> tuple[str, str]:
        """`ok`, `proposta` o `negato`, col motivo; scrive la riga nel registro firmato."""

    def annota(self, esito: str, dettaglio: str, perche: str = "") -> None:
        """Una riga nel registro firmato."""

    def pacchetto(self, tappa: WorkOrder) -> dict:
        """Il pacchetto di ripresa della tappa in forma JSON, vuoto se non c'e'."""

    def riaccoda_sessioni(self, tappa: WorkOrder) -> int:
        """Rimette in coda le sessioni riprendibili della tappa (AS4a/AS7b); quante."""


@dataclass
class _Giro:
    riprese: list[str] = field(default_factory=list)
    gia_in_coda: list[str] = field(default_factory=list)
    in_pausa: list[str] = field(default_factory=list)
    da_verificare: list[tuple[str, str]] = field(default_factory=list)
    proposte: list[str] = field(default_factory=list)
    sessioni: int = 0
    errori: list[tuple[str, str]] = field(default_factory=list)
    fermo: str = ""
    all_avvio: bool = False

    def esito(self) -> EsitoRipresa:
        return EsitoRipresa(
            riprese=tuple(self.riprese),
            gia_in_coda=tuple(self.gia_in_coda),
            in_pausa=tuple(self.in_pausa),
            da_verificare=tuple(self.da_verificare),
            proposte=tuple(self.proposte),
            sessioni=self.sessioni,
            errori=tuple(self.errori),
            fermo=self.fermo,
        )


def recover(store: Any, motore: MotoreRipresa, *, all_avvio: bool = False) -> EsitoRipresa:
    """Un giro di ripresa su tutti i Progetti-run attivi; ripetibile senza duplicare.

    `all_avvio=True` (solo dal percorso di boot): una voce `dequeued` il cui avvio non tiene
    piu' il blocco e' di un processo morto anche se il suo battito e' recente.
    """
    if getattr(store, "sola_lettura", False):
        return EsitoRipresa(fermo=SOLA_LETTURA)
    runs = store.workflow_store.active_project_runs()
    if not runs:
        return EsitoRipresa()
    motivo = motore.fermo()
    if motivo:
        motore.annota("rifiutato", "ripresa dei progetti dopo il riavvio", motivo)
        return EsitoRipresa(fermo=motivo)
    giro = _Giro(all_avvio=all_avvio)
    for run in runs:
        if giro.fermo:
            break
        run_id = str(run.get("id") or "")
        try:
            _riprendi_run(store, motore, run, giro)
        except Exception:
            LOG.warning("ripresa del progetto %s non riuscita", run_id, exc_info=True)
            giro.errori.append((run_id, RUN_NON_RIUSCITO))
            _annota(motore, "non riuscito", "progetto " + run_id, RUN_NON_RIUSCITO)
    return giro.esito()


def _riprendi_run(store: Any, motore: MotoreRipresa, run: dict, giro: _Giro) -> None:
    run_id = str(run.get("id") or "")
    padre = store.contracts.get("work-order", str(run.get("work_order_id") or ""))
    if padre is None:
        raise LookupError("progetto senza ordine di lavoro")
    if normalize_status(padre.status) not in RIPRENDIBILI:
        return
    for tappa in store.contracts.list("work-order"):
        if giro.fermo:
            return
        if tappa.parent_id != padre.id:
            continue
        try:
            _riprendi_tappa(store, motore, run_id, tappa, giro)
        except Exception:
            LOG.warning("ripresa della tappa %s non riuscita", tappa.id, exc_info=True)
            giro.errori.append((tappa.id, TAPPA_NON_RIUSCITA))
            _annota(motore, "non riuscito", "tappa " + tappa.id, TAPPA_NON_RIUSCITA)


def _riprendi_tappa(
    store: Any, motore: MotoreRipresa, run_id: str, tappa: WorkOrder, giro: _Giro
) -> None:
    stato = normalize_status(tappa.status)
    if stato not in RIPRENDIBILI:
        return  # chiusa o ferma: non si rifa' e non si forza
    flusso = store.workflow_store
    voce = flusso.live_item(tappa.id)
    passo = flusso.stage_run(tappa.id)
    if stato == "queued" and voce is None and passo is None:
        return  # mai partita: la avvia il gestore nell'ordine delle dipendenze, non la ripresa
    inputs = tappa.inputs if isinstance(tappa.inputs, dict) else {}
    for chiave in PAUSA_DA:
        agente = str(inputs.get(chiave) or "")
        if agente and motore.in_pausa(agente):
            giro.in_pausa.append(tappa.id)
            return
    decisione, posizione = motore.decisione(tappa.id)
    if decisione == "done":
        return  # esito gia' registrato: il passo dopo non e' compito della ripresa
    if decisione not in ("fresh", "finish"):
        giro.da_verificare.append((tappa.id, DA_VERIFICARE.get(decisione, DA_VERIFICARE["verify"])))
        return
    if voce is not None and _viva(flusso, voce, motore, giro.all_avvio):
        giro.gia_in_coda.append(tappa.id)
        return
    motivo = motore.fermo()  # il freno si puo' tirare a meta' giro
    if motivo:
        giro.fermo = motivo
        motore.annota("rifiutato", "ripresa della tappa " + tappa.id, motivo)
        return
    esito, perche = motore.autorizza(f"ripresa della tappa {tappa.id} (progetto {run_id})")
    if esito == "proposta":
        giro.proposte.append(tappa.id)
        return
    if esito != "ok":
        giro.fermo = perche or "ripresa non concessa"
        return
    payload = {
        "motivo": "ripresa",
        "progetto": run_id,
        "tappa": tappa.id,
        "checkpoint": posizione,
        "branch": str((passo or {}).get("branch") or ""),
        "pr": int((passo or {}).get("pr") or 0),
        "pacchetto": motore.pacchetto(tappa),
    }
    if voce is not None:
        # Il lavoratore di prima e' morto: si riprende la stessa voce con ramo, PR e pacchetto
        # aggiornati, solo se nessuno l'ha toccata dopo la lettura (CAS sul battito).
        nuovo = _unisci(voce.payload, payload)
        nuova = flusso.requeue_stale(voce, payload=nuovo) is not None
    else:
        _, nuova = flusso.enqueue_once(tappa.id, motore.priorita, payload)
    if not nuova:
        giro.gia_in_coda.append(tappa.id)
        return
    giro.riprese.append(tappa.id)
    try:
        giro.sessioni += int(motore.riaccoda_sessioni(tappa) or 0)
    except Exception:
        LOG.warning("sessioni della tappa %s non riprese", tappa.id, exc_info=True)
        giro.errori.append((tappa.id, SESSIONI_NON_RIUSCITE))
        _annota(motore, "non riuscito", "sessioni della tappa " + tappa.id, SESSIONI_NON_RIUSCITE)


def _viva(flusso: Any, voce: Any, motore: MotoreRipresa, all_avvio: bool) -> bool:
    """Una voce in attesa o presa da un lavoratore che batte ancora."""
    if voce.status == "pending":
        return True
    if all_avvio:
        # All'avvio decide il blocco di chi l'ha presa: libero = processo morto, anche col
        # battito recente; tenuto = vivo, anche se lento. Voci senza id: vale il battito.
        vivo = flusso.claim_alive(voce.id)
        if vivo is not None:
            return bool(vivo)
    return heartbeat_age(voce.heartbeat_at) <= motore.scadenza_battito


def _unisci(vecchio: Any, nuovo: dict) -> dict:
    """Il payload della voce ripresa: i campi nuovi vincono, ma un vuoto non cancella un pieno."""
    unito = dict(vecchio) if isinstance(vecchio, dict) else {}
    for chiave, valore in nuovo.items():
        if valore or not unito.get(chiave):
            unito[chiave] = valore
    return unito


def _annota(motore: MotoreRipresa, esito: str, dettaglio: str, perche: str) -> None:
    """La riga dell'errore; se anche il registro non risponde, resta il log."""
    try:
        motore.annota(esito, dettaglio, perche)
    except Exception:
        LOG.warning("registro non disponibile per: %s", dettaglio, exc_info=True)
