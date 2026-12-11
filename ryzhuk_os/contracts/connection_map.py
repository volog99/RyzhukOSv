"""Contratti della mappa delle connessioni (spec mappa delle connessioni, sezioni 3, 4 e 5).

Regola d'oro: la mappa conosce solo destinazione (`node_id`), direzione, quantita' e tempo;
mai valori, testi, URL o nomi di file. Un nodo sconosciuto ha id opaco `unknown-<n>` e porta
solo il dominio registrabile in `domain`, che esce solo dalle rotte del capo. Il tick dal vivo
(`ConnectionTick`) porta solo numeri e id di nodo e rifiuta ogni chiave in piu'.
Il modulo non entra in `contracts/__init__.py`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from datetime import datetime
from enum import Enum
from typing import Any, ClassVar

from .campi import Contratto, camel, errore, imposta, intero, numero, opzionale, scelta, testo
from .codec import register_contract

__all__ = [
    "ERROR_KINDS",
    "GROUPS",
    "NODE_ID",
    "SCHEMA_VERSION",
    "SLOW_MS",
    "UNKNOWN_ID",
    "Bucket",
    "ConnectionChain",
    "ConnectionDetail",
    "ConnectionEdge",
    "ConnectionGraph",
    "ConnectionNode",
    "ConnectionPoint",
    "ConnectionSeries",
    "ConnectionTick",
]

SCHEMA_VERSION = 1

ERROR_KINDS = ("timeout", "rifiutato", "rete", "http_4xx", "http_5xx")
GROUPS = ("modelli", "agenti", "strumenti", "canali", "osservabilita", "locale", "servizi")
SLOW_MS = 2000
# niente `/`, `.`, `?`: in un id di nodo non ci sta un URL
NODE_ID = re.compile(r"^[a-z][a-z0-9-]*(:[A-Za-z0-9_-]{1,64})?$")
UNKNOWN_ID = re.compile(r"^unknown-[0-9]+$")
# dominio registrabile (eTLD+1), senza percorso, parametri o maiuscole. Per indirizzi IP e
# nomi senza suffisso pubblico (`localhost`, `router`) non c'e' dominio: `domain` resta vuoto.
# L'ultima parte ha almeno una lettera, quindi un IPv4 non passa; un IPv6 ha `:` e non passa.
DOMAIN = re.compile(r"^([a-z0-9-]{1,63}\.)+[a-z0-9-]*[a-z][a-z0-9-]*$")
# data e ora ISO 8601 con fuso (`Z` o `+hh:mm`), con calendario (mesi, giorni, bisestili):
# lo stesso pattern sta nello schema, cosi' classe e schema accettano le stesse date
ISO = re.compile(
    r"^(?!0000)(?:\d{4}-(?:(?:0[13578]|1[02])-(?:0[1-9]|[12]\d|3[01])|(?:0[469]|11)-(?:0[1-9]|[12]\d|30)"
    r"|02-(?:0[1-9]|1\d|2[0-8]))"
    r"|(?:\d{2}(?:0[48]|[2468][048]|[13579][26])|(?:[02468][048]|[13579][26])00)-02-29)"
    r"T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$"
)
MODULE = re.compile(r"^[a-z][a-z0-9_]*$")


class Bucket(str, Enum):
    MINUTE = "minute"
    HOUR = "hour"


def _id(nome: str, valore: Any) -> str:
    if not isinstance(valore, str) or not NODE_ID.fullmatch(valore):
        raise errore(f"{nome}: id di nodo non ammesso {valore!r}")
    return valore


_FRAZIONE = re.compile(r"\.(\d{1,6})")


def _sei_cifre(trovato: re.Match) -> str:
    return "." + trovato.group(1).ljust(6, "0")


def _data(nome: str, valore: Any, *, vuoto: bool = False) -> str:
    """Data ISO con fuso; vuota solo dove il contratto lo ammette."""
    testo_ = opzionale(nome, valore) if vuoto else testo(nome, valore)
    if not testo_:
        return testo_
    try:
        # Python 3.10 legge solo frazioni di 3 o 6 cifre: si portano a 6 (zeri a destra)
        normale = _FRAZIONE.sub(_sei_cifre, testo_.replace("Z", "+00:00"))
        ok = ISO.fullmatch(testo_) and datetime.fromisoformat(normale)
    except ValueError:
        ok = None
    if not ok:
        raise errore(f"{nome}: serve una data ISO con fuso orario")
    return testo_


def _vero_falso(nome: str, valore: Any) -> bool:
    if not isinstance(valore, bool):
        raise errore(f"{nome}: serve vero o falso")
    return valore


def _conteggio(nome: str, valore: Any) -> int:
    return intero(nome, valore, 0)


def _forse_numero(nome: str, valore: Any) -> float | None:
    return None if valore is None else numero(nome, valore)


def _elenco(cls: Any, nome: str, valori: Any) -> tuple:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore(f"{nome}: serve un elenco")
    uscita = []
    for valore in valori:
        if isinstance(valore, dict):
            valore = cls.from_dict(valore)
        if not isinstance(valore, cls):
            raise errore(f"{nome}: elemento non valido")
        uscita.append(valore)
    return tuple(uscita)


def _solo_chiavi_note(cls: Any, data: Any) -> None:
    if not isinstance(data, dict):
        raise errore(f"{cls.__name__}: servono dati in forma di oggetto")
    note = {camel(campo.name) for campo in fields(cls)}
    altre = sorted(set(data) - note)
    if altre:
        raise errore(f"{cls.__name__}: chiavi non ammesse {altre}")


@dataclass(frozen=True)
class ConnectionNode(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "connection-node"

    node_id: str
    name: str
    group: str
    on: bool = False
    last_contact: str = ""
    domain: str = ""
    measurable: bool = True

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "node_id", _id("nodeId", self.node_id))
        imposta(self, "name", testo("name", self.name))
        if self.group not in GROUPS:
            raise errore(f"group: gruppo non ammesso {self.group!r}")
        imposta(self, "on", _vero_falso("on", self.on))
        imposta(self, "measurable", _vero_falso("measurable", self.measurable))
        imposta(self, "last_contact", _data("lastContact", self.last_contact, vuoto=True))
        dominio = self.domain if self.domain is not None else ""
        if not isinstance(dominio, str):
            raise errore("domain: serve un testo")
        if dominio and not (UNKNOWN_ID.fullmatch(self.node_id) and DOMAIN.fullmatch(dominio)):
            raise errore("domain: solo il dominio registrabile, e solo per i nodi sconosciuti")
        imposta(self, "domain", dominio)


@dataclass(frozen=True)
class ConnectionEdge(Contratto):
    """Arco verso un nodo: velocita' degli ultimi 5 s, totali della finestra di 15 min."""

    CONTRACT_TYPE: ClassVar[str] = "connection-edge"

    node_id: str
    up_bps: float = 0
    down_bps: float = 0
    bytes_out: int = 0
    bytes_in: int = 0
    requests_ok: int = 0
    requests_slow: int = 0
    requests_error: int = 0

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "node_id", _id("nodeId", self.node_id))
        for nome in ("up_bps", "down_bps"):
            imposta(self, nome, numero(camel(nome), getattr(self, nome)))
        for nome in ("bytes_out", "bytes_in", "requests_ok", "requests_slow", "requests_error"):
            imposta(self, nome, _conteggio(camel(nome), getattr(self, nome)))


@dataclass(frozen=True)
class ConnectionChain(Contratto):
    """Una richiesta e' passata da `source` a `target`: legame reale, mai decorativo."""

    CONTRACT_TYPE: ClassVar[str] = "connection-chain"

    source: str
    target: str
    calls: int = 0

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "source", _id("source", self.source))
        imposta(self, "target", _id("target", self.target))
        imposta(self, "calls", _conteggio("calls", self.calls))


@dataclass(frozen=True)
class ConnectionGraph(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "connection-graph"

    generated_at: str
    nodes: tuple[ConnectionNode, ...] = ()
    edges: tuple[ConnectionEdge, ...] = ()
    chains: tuple[ConnectionChain, ...] = ()
    meter_errors: int = 0

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "generated_at", _data("generatedAt", self.generated_at))
        imposta(self, "nodes", _elenco(ConnectionNode, "nodes", self.nodes))
        imposta(self, "edges", _elenco(ConnectionEdge, "edges", self.edges))
        imposta(self, "chains", _elenco(ConnectionChain, "chains", self.chains))
        imposta(self, "meter_errors", _conteggio("meterErrors", self.meter_errors))


@dataclass(frozen=True)
class ConnectionDetail(Contratto):
    """Riquadro di un nodo: descrizioni fisse, numeri, tipi di errore; mai testo libero."""

    CONTRACT_TYPE: ClassVar[str] = "connection-detail"

    node_id: str
    sends: str
    receives: str
    bytes_out_today: int = 0
    bytes_in_today: int = 0
    bytes_out_month: int = 0
    bytes_in_month: int = 0
    redacted_month: int = 0
    last_contact: str = ""
    latency_median_ms: float | None = None
    latency_p95_ms: float | None = None
    errors: dict[str, int] = field(default_factory=dict)
    spent_month_eur: float | None = None
    modules: tuple[str, ...] = ()
    measurable: bool = True

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "node_id", _id("nodeId", self.node_id))
        imposta(self, "sends", testo("sends", self.sends))
        imposta(self, "receives", testo("receives", self.receives))
        for nome in (
            "bytes_out_today",
            "bytes_in_today",
            "bytes_out_month",
            "bytes_in_month",
            "redacted_month",
        ):
            imposta(self, nome, _conteggio(camel(nome), getattr(self, nome)))
        imposta(self, "last_contact", _data("lastContact", self.last_contact, vuoto=True))
        for nome in ("latency_median_ms", "latency_p95_ms", "spent_month_eur"):
            imposta(self, nome, _forse_numero(camel(nome), getattr(self, nome)))
        imposta(self, "errors", _errori(self.errors))
        imposta(self, "modules", _moduli(self.modules))
        imposta(self, "measurable", _vero_falso("measurable", self.measurable))


def _errori(valori: Any) -> dict[str, int]:
    if valori is None:
        valori = {}
    if not isinstance(valori, dict):
        raise errore("errors: serve un oggetto con i conteggi per tipo")
    altri = sorted(set(valori) - set(ERROR_KINDS), key=str)
    if altri:
        raise errore(f"errors: tipi di errore non ammessi {altri}")
    return {tipo: _conteggio(f"errors.{tipo}", valori.get(tipo, 0)) for tipo in ERROR_KINDS}


def _moduli(valori: Any) -> tuple[str, ...]:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore("modules: serve un elenco")
    for valore in valori:
        if not isinstance(valore, str) or not MODULE.fullmatch(valore):
            raise errore(f"modules: serve un'etichetta di modulo, mai un percorso: {valore!r}")
    return tuple(valori)


@dataclass(frozen=True)
class ConnectionPoint(Contratto):
    """Un secchio della serie (non registrato: vive dentro `ConnectionSeries`)."""

    at: str
    bytes_out: int = 0
    bytes_in: int = 0
    errors: int = 0

    def __post_init__(self) -> None:
        imposta(self, "at", _data("at", self.at))
        for nome in ("bytes_out", "bytes_in", "errors"):
            imposta(self, nome, _conteggio(camel(nome), getattr(self, nome)))


@dataclass(frozen=True)
class ConnectionSeries(Contratto):
    CONTRACT_TYPE: ClassVar[str] = "connection-series"

    node_id: str
    bucket: Bucket = Bucket.MINUTE
    points: tuple[ConnectionPoint, ...] = ()

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "node_id", _id("nodeId", self.node_id))
        imposta(self, "bucket", scelta(Bucket, "bucket", self.bucket))
        imposta(self, "points", _elenco(ConnectionPoint, "points", self.points))


@dataclass(frozen=True)
class ConnectionTick(Contratto):
    """Evento `connections.tick`: solo numeri e id di nodo, mai `domain` ne' nomi."""

    CONTRACT_TYPE: ClassVar[str] = "connection-tick"

    at: str
    edges: tuple[ConnectionEdge, ...] = ()
    chains: tuple[ConnectionChain, ...] = ()

    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        imposta(self, "at", _data("at", self.at))
        imposta(self, "edges", _elenco(ConnectionEdge, "edges", self.edges))
        imposta(self, "chains", _elenco(ConnectionChain, "chains", self.chains))

    @classmethod
    def from_dict(cls, data: Any):
        # a differenza degli altri contratti, qui una chiave in piu' e' un errore: il tick
        # va a tutti gli abbonati, anche non amministratori (spec §5)
        _solo_chiavi_note(cls, data)
        for chiave, interno in (("edges", ConnectionEdge), ("chains", ConnectionChain)):
            elementi = data.get(chiave) or ()
            if isinstance(elementi, (str, bytes)) or not isinstance(elementi, (list, tuple)):
                raise errore(f"{chiave}: serve un elenco")
            for elemento in elementi:
                _solo_chiavi_note(interno, elemento)
        return super().from_dict(data)


for _cls in (
    ConnectionNode,
    ConnectionEdge,
    ConnectionChain,
    ConnectionGraph,
    ConnectionDetail,
    ConnectionSeries,
    ConnectionTick,
):
    register_contract(_cls.CONTRACT_TYPE, str(SCHEMA_VERSION), _cls)
