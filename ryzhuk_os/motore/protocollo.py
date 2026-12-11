"""Protocollo dei plugin del motore e `Contesto` a porte strette (spec motore, 2.2 e 3.10).

Un plugin parla con il resto del programma solo attraverso `Contesto`: niente `store` grezzo, niente
`set_flag`, niente credenziali. Ogni porta e' una funzione data da chi costruisce il contesto (il nucleo
del motore, o un test con porte finte); una porta non data alza `PortaNonDisponibile`.
"""

from __future__ import annotations

from typing import Any, Callable, ClassVar, Protocol, runtime_checkable

from ryzhuk_os.contracts.motore import Dichiarazione, Esito

PORTE: tuple[str, ...] = (
    "leggi_soglia",
    "scrivi_esito",
    "chiedi_segreto",
    "gate",
    "ledger",
    "inbox",
    "clock",
    "run_program",
    "egress",
)
PREFISSO_SOGLIE = "motore."


class PortaNonDisponibile(RuntimeError):
    """Il plugin ha chiesto una porta che il nucleo non gli ha dato."""


@runtime_checkable
class MotorePlugin(Protocol):
    nome: str
    versione_contratto: int
    ruolo: str

    def dichiara(self) -> Dichiarazione: ...

    def esegui(self, ctx: Contesto) -> Esito: ...


class Contesto:
    """L'unica porta di un plugin verso il resto. Le porte non date non esistono."""

    __slots__ = ("_porte",)
    PORTE: ClassVar[tuple[str, ...]] = PORTE

    def __init__(self, **porte: Callable[..., Any]) -> None:
        ignote = sorted(set(porte) - set(PORTE))
        if ignote:
            raise ValueError(f"porta sconosciuta: {ignote[0]}")
        for nome, funzione in porte.items():
            if not callable(funzione):
                raise ValueError(f"la porta {nome} deve essere una funzione")
        object.__setattr__(self, "_porte", dict(porte))

    def __setattr__(self, nome: str, valore: Any) -> None:
        raise AttributeError("il contesto di un plugin non si modifica")

    def __delattr__(self, nome: str) -> None:
        raise AttributeError("il contesto di un plugin non si modifica")

    def _porta(self, nome: str) -> Callable[..., Any]:
        funzione = self._porte.get(nome)
        if funzione is None:
            raise PortaNonDisponibile(f"porta non disponibile in questo contesto: {nome}")
        return funzione

    def leggi_soglia(self, chiave: str) -> Any:
        """Una soglia del motore (`motore.*`); le altre impostazioni non si leggono da qui."""
        if (
            not isinstance(chiave, str)
            or not chiave.startswith(PREFISSO_SOGLIE)
            or chiave == PREFISSO_SOGLIE
        ):
            raise ValueError("un plugin legge solo soglie del motore (chiave motore.*)")
        return self._porta("leggi_soglia")(chiave)

    def scrivi_esito(self, esito: Esito) -> None:
        if not isinstance(esito, Esito):
            raise ValueError("si scrive solo un esito del motore")
        self._porta("scrivi_esito")(esito)

    def chiedi_segreto(self, nome: str) -> Any:
        """Un riferimento al segreto (mai il valore), rilasciato dal broker dei segreti."""
        if not isinstance(nome, str) or not nome.strip():
            raise ValueError("serve il nome del segreto")
        return self._porta("chiedi_segreto")(nome)

    def gate(self, azione: str, **dettagli: Any) -> Any:
        return self._porta("gate")(azione, **dettagli)

    def ledger(self, evento: str, **dettagli: Any) -> None:
        """Solo scrittura: il plugin non rilegge il registro."""
        self._porta("ledger")(evento, **dettagli)

    def inbox(self, domanda: Any) -> Any:
        return self._porta("inbox")(domanda)

    def clock(self) -> Any:
        return self._porta("clock")()

    def run_program(self, argv: Any, **opzioni: Any) -> Any:
        return self._porta("run_program")(argv, **opzioni)

    def egress(self, testo: str, destinazione: str, **opzioni: Any) -> Any:
        return self._porta("egress")(testo, destinazione, **opzioni)
