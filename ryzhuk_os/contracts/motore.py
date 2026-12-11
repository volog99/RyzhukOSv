"""Contratti del motore del progetto (spec motore, 3.1 e 3.10).

Tipi dati che il motore scambia fra nucleo, plugin e plancia. Regole comuni:
- `schema_version` intero; un dato piu' nuovo del codice si apre in sola lettura (`sola_lettura`);
- in lettura i campi sconosciuti si ignorano, i mancanti prendono il valore predefinito;
- ogni valore non valido da' `ContractValidationError`, mai un'eccezione generica.

Il modulo non entra in `contracts/__init__.py`: chi lo usa lo importa per nome.
"""

from __future__ import annotations

import json
from dataclasses import MISSING, Field, dataclass, field, fields
from enum import Enum
from typing import Any, ClassVar

from .codec import register_contract
from .common import ContractValidationError, require_text
from .work_order import WorkOrderStatus

SCHEMA_VERSION = 1
STATI_WORK_ORDER = frozenset(status.value for status in WorkOrderStatus)
CATEGORIE_CHE_SCADONO = frozenset({"preferenza", "informazione"})
CONCLUSIONI_CI = frozenset({"success", "failure", "cancelled", "timed_out", "skipped", "neutral"})


class TipoDomanda(str, Enum):
    PREFERENZA = "preferenza"
    TECNICA = "tecnica"
    INFORMAZIONE_MANCANTE = "informazione_mancante"


class CategoriaDomanda(str, Enum):
    """Le prime due scadono con una scelta automatica; le altre aspettano il capo (spec 2.3)."""

    PREFERENZA = "preferenza"
    INFORMAZIONE = "informazione"
    IDEE = "idee"
    SPEC = "spec"
    DIPENDENZE = "dipendenze"
    REGOLE = "regole"
    SEGRETI = "segreti"
    STORIA = "storia"
    CANCELLAZIONI = "cancellazioni"
    SPESA = "spesa"
    IRREVERSIBILI = "irreversibili"
    APPROVAZIONI_RISERVATE = "approvazioni_riservate"
    INFORMAZIONI_SENZA_OPZIONE = "informazioni_senza_opzione"


class OrigineDecisione(str, Enum):
    SCADENZA = "scadenza"
    PREVISIONE = "previsione"


class StatoDecisione(str, Enum):
    DA_CONFERMARE = "da_confermare"
    CONFERMATA = "confermata"
    CAMBIATA = "cambiata"


class StatoPullRequest(str, Enum):
    APERTA = "aperta"
    UNITA = "unita"
    CHIUSA = "chiusa"


class EventoCI(str, Enum):
    PUSH = "push"
    PULL_REQUEST = "pull_request"


class StatoControlloCI(str, Enum):
    QUEUED = "queued"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class Gravita(str, Enum):
    ALTA = "alta"
    MEDIA = "media"
    BASSA = "bassa"


class StatoProposta(str, Enum):
    PROPOSTA = "proposta"
    APPROVATA = "approvata"
    APPLICATA = "applicata"
    SCARTATA = "scartata"


class RuoloPlugin(str, Enum):
    FASE = "fase"
    CONTROLLO = "controllo"
    ADATTATORE = "adattatore"
    REGOLA = "regola"


class StatoEsito(str, Enum):
    FATTO = "fatto"
    FALLITO = "fallito"
    SALTATO = "saltato"
    IN_ATTESA = "in_attesa"


# --- aiuti di validazione -------------------------------------------------------------------


def _errore(messaggio: str) -> ContractValidationError:
    return ContractValidationError(messaggio)


def _camel(nome: str) -> str:
    primo, *resto = nome.split("_")
    return primo + "".join(parte.capitalize() for parte in resto)


def _json(valore: Any) -> Any:
    if hasattr(valore, "to_dict"):
        return valore.to_dict()
    if isinstance(valore, Enum):
        return valore.value
    if isinstance(valore, (tuple, list)):
        return [_json(item) for item in valore]
    if isinstance(valore, dict):
        return {chiave: _json(item) for chiave, item in valore.items()}
    return valore


def _testo(nome: str, valore: Any) -> str:
    if not isinstance(valore, str):
        raise _errore(f"{nome}: serve un testo")
    return require_text(nome, valore)


def _opzionale(nome: str, valore: Any) -> str:
    if valore is None:
        return ""
    if not isinstance(valore, str):
        raise _errore(f"{nome}: serve un testo")
    return valore.strip()


def _testi(nome: str, valori: Any) -> tuple[str, ...]:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise _errore(f"{nome}: serve un elenco")
    return tuple(_testo(nome, valore) for valore in valori)


def _intero(nome: str, valore: Any, minimo: int) -> int:
    if isinstance(valore, bool) or not isinstance(valore, int):
        raise _errore(f"{nome}: serve un numero intero")
    if valore < minimo:
        raise _errore(f"{nome}: deve valere almeno {minimo}")
    return valore


def _scelta(enum: type[Enum], nome: str, valore: Any) -> Enum:
    try:
        return enum(valore)
    except ValueError:
        raise _errore(f"{nome}: valore non ammesso {valore!r}") from None


def _elenco_di(tipo: type[_Contratto], nome: str, valori: Any) -> tuple:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise _errore(f"{nome}: serve un elenco")
    elementi = []
    for valore in valori:
        if isinstance(valore, dict):
            valore = tipo.from_dict(valore)
        if not isinstance(valore, tipo):
            raise _errore(f"{nome}: elemento non valido")
        elementi.append(valore)
    return tuple(elementi)


def _set(oggetto: Any, nome: str, valore: Any) -> None:
    object.__setattr__(oggetto, nome, valore)


class _Contratto:
    """Lettura e scrittura comuni: chiavi camelCase, campi sconosciuti ignorati."""

    # Solo per il controllo dei tipi: le sottoclassi sono dataclass e i tipi registrati hanno CONTRACT_TYPE.
    __dataclass_fields__: ClassVar[dict[str, Field[Any]]]
    CONTRACT_TYPE: ClassVar[str]

    def to_dict(self) -> dict:
        return {_camel(campo.name): _json(getattr(self, campo.name)) for campo in fields(self)}

    @classmethod
    def from_dict(cls, data: Any):
        if not isinstance(data, dict):
            raise _errore(f"{cls.__name__}: servono dati in forma di oggetto")
        argomenti = {}
        for campo in fields(cls):
            chiave = _camel(campo.name)
            if chiave in data:
                argomenti[campo.name] = data[chiave]
            elif campo.default is MISSING and campo.default_factory is MISSING:
                argomenti[campo.name] = None
        return cls(**argomenti)

    def _versione(self) -> None:
        _set(
            self,
            "schema_version",
            _intero("schemaVersion", getattr(self, "schema_version", None), 1),
        )


def sola_lettura(contratto: Any) -> bool:
    """Vero se il dato e' stato scritto da un motore piu' nuovo: si mostra ma non si modifica."""
    return getattr(contratto, "schema_version", SCHEMA_VERSION) > SCHEMA_VERSION


# --- tipi ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Fase(_Contratto):
    """Una fase del ciclo (spec 2.1): raggruppa stati consecutivi del work order."""

    CONTRACT_TYPE: ClassVar[str] = "motore-fase"

    id: str
    nome: str
    stati: tuple[str, ...]
    uscita: str
    plugin: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "id", _testo("id", self.id))
        _set(self, "nome", _testo("nome", self.nome))
        _set(self, "uscita", _testo("uscita", self.uscita))
        _set(self, "plugin", _opzionale("plugin", self.plugin))
        stati = _testi("stati", self.stati)
        if not stati:
            raise _errore("stati: una fase ha almeno uno stato")
        sconosciuti = [stato for stato in stati if stato not in STATI_WORK_ORDER]
        if sconosciuti:
            raise _errore(f"stati: stato sconosciuto {sconosciuti[0]!r}")
        _set(self, "stati", stati)


@dataclass(frozen=True)
class Tappa(_Contratto):
    CONTRACT_TYPE: ClassVar[str] = "motore-tappa"

    id: str
    titolo: str
    dipendenze: tuple[str, ...] = ()
    file_toccati: tuple[str, ...] = ()
    stato: WorkOrderStatus = WorkOrderStatus.DRAFT
    branch: str = ""
    pr: int = 0
    spec: str = ""
    modello: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "id", _testo("id", self.id))
        _set(self, "titolo", _testo("titolo", self.titolo))
        _set(self, "dipendenze", _testi("dipendenze", self.dipendenze))
        if self.id in self.dipendenze:
            raise _errore("dipendenze: una tappa non dipende da se' stessa")
        _set(self, "file_toccati", _testi("file_toccati", self.file_toccati))
        _set(self, "stato", _scelta(WorkOrderStatus, "stato", self.stato))
        _set(self, "pr", _intero("pr", self.pr, 0))
        for nome in ("branch", "spec", "modello"):
            _set(self, nome, _opzionale(nome, getattr(self, nome)))


@dataclass(frozen=True)
class Piano(_Contratto):
    CONTRACT_TYPE: ClassVar[str] = "motore-piano"

    id: str
    titolo: str
    spec: str
    tappe: tuple[Tappa, ...]
    risorse_esterne: tuple[str, ...] = ()
    dipendenze_nuove: tuple[str, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "id", _testo("id", self.id))
        _set(self, "titolo", _testo("titolo", self.titolo))
        _set(self, "spec", _testo("spec", self.spec))
        tappe = _elenco_di(Tappa, "tappe", self.tappe)
        if not tappe:
            raise _errore("tappe: un piano ha almeno una tappa")
        ids = [tappa.id for tappa in tappe]
        if len(set(ids)) != len(ids):
            raise _errore("tappe: id di tappa ripetuto")
        for tappa in tappe:
            ignote = [dip for dip in tappa.dipendenze if dip not in ids]
            if ignote:
                raise _errore(f"tappe: {tappa.id} dipende da una tappa assente ({ignote[0]})")
        _set(self, "tappe", tappe)
        _set(self, "risorse_esterne", _testi("risorse_esterne", self.risorse_esterne))
        _set(self, "dipendenze_nuove", _testi("dipendenze_nuove", self.dipendenze_nuove))


@dataclass(frozen=True)
class Domanda(_Contratto):
    """Una domanda al capo (spec 2.3). Scadono solo preferenze e informazioni."""

    CONTRACT_TYPE: ClassVar[str] = "motore-domanda"

    id: str
    testo: str
    tipo: TipoDomanda
    categoria: CategoriaDomanda
    opzioni: tuple[str, ...] = ()
    consigliata: str = ""
    perche: str = ""
    creata_il: str = ""
    scade_il: str = ""
    decisione_automatica: str = ""
    risposta: str = ""
    schema_version: int = SCHEMA_VERSION

    @property
    def scade(self) -> bool:
        return self.categoria.value in CATEGORIE_CHE_SCADONO

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "id", _testo("id", self.id))
        _set(self, "testo", _testo("testo", self.testo))
        _set(self, "tipo", _scelta(TipoDomanda, "tipo", self.tipo))
        _set(self, "categoria", _scelta(CategoriaDomanda, "categoria", self.categoria))
        _set(self, "opzioni", _testi("opzioni", self.opzioni))
        for nome in (
            "consigliata",
            "perche",
            "creata_il",
            "scade_il",
            "decisione_automatica",
            "risposta",
        ):
            _set(self, nome, _opzionale(nome, getattr(self, nome)))
        for nome in ("consigliata", "decisione_automatica"):
            valore = getattr(self, nome)
            if valore and valore not in self.opzioni:
                raise _errore(f"{nome}: deve essere una delle opzioni")
        if not self.scade and (self.scade_il or self.decisione_automatica):
            raise _errore(
                "categoria: questa domanda aspetta il capo, non ha scadenza ne' scelta automatica"
            )


@dataclass(frozen=True)
class Preferenza(_Contratto):
    """Una scelta del capo con fonte e validita' (spec 2.3, memoria delle preferenze)."""

    CONTRACT_TYPE: ClassVar[str] = "motore-preferenza"

    chiave: str
    scelta: str
    perche: str
    fonte: str
    valido_da: str
    valido_fino: str = ""
    sostituita_da: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("chiave", "scelta", "perche", "fonte", "valido_da"):
            _set(self, nome, _testo(nome, getattr(self, nome)))
        _set(self, "valido_fino", _opzionale("valido_fino", self.valido_fino))
        _set(self, "sostituita_da", _opzionale("sostituita_da", self.sostituita_da))
        if self.valido_fino and self.valido_fino < self.valido_da:
            raise _errore("valido_fino: viene prima di valido_da")


@dataclass(frozen=True)
class DecisioneAutomatica(_Contratto):
    """Una scelta presa dal motore al posto del capo; resta «deciso, da confermare»."""

    CONTRACT_TYPE: ClassVar[str] = "motore-decisione-automatica"
    ETICHETTA: ClassVar[str] = "deciso, da confermare"

    id: str
    domanda_id: str
    scelta: str
    origine: OrigineDecisione
    deciso_il: str
    stato: StatoDecisione = StatoDecisione.DA_CONFERMARE
    nuova_scelta: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("id", "domanda_id", "scelta", "deciso_il"):
            _set(self, nome, _testo(nome, getattr(self, nome)))
        _set(self, "origine", _scelta(OrigineDecisione, "origine", self.origine))
        _set(self, "stato", _scelta(StatoDecisione, "stato", self.stato))
        _set(self, "nuova_scelta", _opzionale("nuova_scelta", self.nuova_scelta))
        if self.stato is StatoDecisione.CAMBIATA and not self.nuova_scelta:
            raise _errore("nuova_scelta: una decisione cambiata dice la scelta nuova")


@dataclass(frozen=True)
class StatoPR(_Contratto):
    CONTRACT_TYPE: ClassVar[str] = "motore-stato-pr"

    numero: int
    branch: str
    titolo: str
    stato: StatoPullRequest = StatoPullRequest.APERTA
    bozza: bool = False
    head_sha: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "numero", _intero("numero", self.numero, 1))
        _set(self, "branch", _testo("branch", self.branch))
        _set(self, "titolo", _testo("titolo", self.titolo))
        _set(self, "stato", _scelta(StatoPullRequest, "stato", self.stato))
        if not isinstance(self.bozza, bool):
            raise _errore("bozza: serve vero o falso")
        _set(self, "head_sha", _opzionale("head_sha", self.head_sha))


@dataclass(frozen=True)
class ControlloCI(_Contratto):
    """Un controllo della CI (tipo di appoggio di `EsitoCI`, non registrato da solo)."""

    nome: str
    evento: EventoCI
    stato: StatoControlloCI
    conclusione: str = ""

    def __post_init__(self) -> None:
        _set(self, "nome", _testo("nome", self.nome))
        _set(self, "evento", _scelta(EventoCI, "evento", self.evento))
        _set(self, "stato", _scelta(StatoControlloCI, "stato", self.stato))
        conclusione = _opzionale("conclusione", self.conclusione)
        finito = self.stato is StatoControlloCI.COMPLETED
        if finito and conclusione not in CONCLUSIONI_CI:
            raise _errore("conclusione: un controllo finito ha una conclusione ammessa")
        if not finito and conclusione:
            raise _errore("conclusione: un controllo non finito non ha conclusione")
        _set(self, "conclusione", conclusione)


@dataclass(frozen=True)
class EsitoCI(_Contratto):
    CONTRACT_TYPE: ClassVar[str] = "motore-esito-ci"

    pr: int
    head_sha: str
    controlli: tuple[ControlloCI, ...] = ()
    letto_il: str = ""
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "pr", _intero("pr", self.pr, 1))
        _set(self, "head_sha", _testo("head_sha", self.head_sha))
        _set(self, "controlli", _elenco_di(ControlloCI, "controlli", self.controlli))
        _set(self, "letto_il", _opzionale("letto_il", self.letto_il))


@dataclass(frozen=True)
class Difetto(_Contratto):
    """Un difetto trovato da una revisione (tipo di appoggio di `Revisione`)."""

    gravita: Gravita
    descrizione: str
    file: str = ""
    riga: int = 0
    scenario: str = ""

    def __post_init__(self) -> None:
        _set(self, "gravita", _scelta(Gravita, "gravita", self.gravita))
        _set(self, "descrizione", _testo("descrizione", self.descrizione))
        _set(self, "file", _opzionale("file", self.file))
        _set(self, "riga", _intero("riga", self.riga, 0))
        _set(self, "scenario", _opzionale("scenario", self.scenario))


@dataclass(frozen=True)
class Revisione(_Contratto):
    CONTRACT_TYPE: ClassVar[str] = "motore-revisione"

    id: str
    oggetto: str
    revisore: str
    giro: int
    difetti: tuple[Difetto, ...] = ()
    schema_version: int = SCHEMA_VERSION

    @property
    def ha_difetti_alti(self) -> bool:
        return any(difetto.gravita is Gravita.ALTA for difetto in self.difetti)

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("id", "oggetto", "revisore"):
            _set(self, nome, _testo(nome, getattr(self, nome)))
        _set(self, "giro", _intero("giro", self.giro, 1))
        _set(self, "difetti", _elenco_di(Difetto, "difetti", self.difetti))


@dataclass(frozen=True)
class PropostaMiglioramento(_Contratto):
    """Un errore che diventa regola e poi controllo automatico (spec 2.5)."""

    CONTRACT_TYPE: ClassVar[str] = "motore-proposta-miglioramento"

    id: str
    errore: str
    regola: str
    controllo: str = ""
    origine: str = ""
    stato: StatoProposta = StatoProposta.PROPOSTA
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        for nome in ("id", "errore", "regola"):
            _set(self, nome, _testo(nome, getattr(self, nome)))
        _set(self, "controllo", _opzionale("controllo", self.controllo))
        _set(self, "origine", _opzionale("origine", self.origine))
        _set(self, "stato", _scelta(StatoProposta, "stato", self.stato))
        if self.stato is StatoProposta.APPLICATA and not self.controllo:
            raise _errore("controllo: una proposta applicata dice quale controllo la fa rispettare")


@dataclass(frozen=True)
class Dichiarazione(_Contratto):
    """Cio' che un plugin dichiara di se' (spec 3.10): ruolo, flag, ingressi, uscite, soglie."""

    CONTRACT_TYPE: ClassVar[str] = "motore-dichiarazione"

    nome: str
    ruolo: RuoloPlugin
    flag: str
    ingressi: tuple[str, ...] = ()
    uscite: tuple[str, ...] = ()
    permessi: tuple[str, ...] = ()
    soglie: tuple[str, ...] = ()
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "nome", _testo("nome", self.nome))
        _set(self, "ruolo", _scelta(RuoloPlugin, "ruolo", self.ruolo))
        _set(self, "flag", _testo("flag", self.flag))
        for nome in ("ingressi", "uscite", "permessi", "soglie"):
            _set(self, nome, _testi(nome, getattr(self, nome)))
        estranee = [soglia for soglia in self.soglie if not soglia.startswith("motore.")]
        if estranee:
            raise _errore(f"soglie: un plugin legge solo soglie del motore ({estranee[0]})")


@dataclass(frozen=True)
class Esito(_Contratto):
    """Il risultato di un plugin. Un esito vuoto vale «fatto»."""

    CONTRACT_TYPE: ClassVar[str] = "motore-esito"

    stato: StatoEsito = StatoEsito.FATTO
    messaggio: str = ""
    uscite: dict = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        self._versione()
        _set(self, "stato", _scelta(StatoEsito, "stato", self.stato))
        _set(self, "messaggio", _opzionale("messaggio", self.messaggio))
        if self.stato is StatoEsito.FALLITO and not self.messaggio:
            raise _errore("messaggio: un esito fallito dice cosa non va")
        uscite = {} if self.uscite is None else self.uscite
        if not isinstance(uscite, dict):
            raise _errore("uscite: serve un oggetto")
        if any(not isinstance(chiave, str) or not chiave.strip() for chiave in uscite):
            raise _errore("uscite: ogni chiave e' un testo non vuoto")
        try:
            json.dumps(uscite)
        except (TypeError, ValueError):
            raise _errore(
                "uscite: i valori devono essere dati semplici (testo, numeri, elenchi)"
            ) from None
        _set(self, "uscite", dict(uscite))


REGISTRATI: tuple[type[_Contratto], ...] = (
    Fase,
    Tappa,
    Piano,
    Domanda,
    Preferenza,
    DecisioneAutomatica,
    StatoPR,
    EsitoCI,
    Revisione,
    PropostaMiglioramento,
    Dichiarazione,
    Esito,
)

for _tipo in REGISTRATI:
    register_contract(_tipo.CONTRACT_TYPE, str(SCHEMA_VERSION), _tipo, avanti=True)
