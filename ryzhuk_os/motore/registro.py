"""Registro dei plugin del motore (spec motore, 2.2 e 2.6).

Un plugin entra con `register(plugin, flag, dipende)` e gira solo se sono accesi il flag del nucleo
(`motore_progetto`), il suo flag e quelli dei plugin da cui dipende. Un plugin che parla un contratto piu'
nuovo del nucleo, o che non rispetta il contratto (scansione di `controllo.py`), e' rifiutato. L'errore
di un plugin resta su quel plugin: diventa un `Esito` «fallito».

Per aggiungere un plugin (spec 2.6) basta una riga in `PREDEFINITI` e una in `feature_flags.DEFAULTS`.
"""

from __future__ import annotations

import importlib
import importlib.util
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from ryzhuk_os import feature_flags
from ryzhuk_os.contracts.motore import Dichiarazione, Esito, StatoEsito
from ryzhuk_os.motore.controllo import problemi_plugin, problemi_sorgente
from ryzhuk_os.motore.protocollo import Contesto, MotorePlugin

logger = logging.getLogger(__name__)

FLAG_NUCLEO = "motore_progetto"
VERSIONE_CONTRATTO = 1

Voce = tuple[str, str, tuple[str, ...]]
# Una voce per plugin: ("modulo:Classe", flag, (dipendenze,)). Si aggiunge una riga, in ordine di dipendenza.
PREDEFINITI: tuple[Voce, ...] = (
    # ("ryzhuk_os.motore.plugin.<nome>:<Classe>", "motore_<nome>", ()),
)


class PluginRifiutato(ValueError):
    """Il plugin non puo' entrare nel registro; il messaggio dice perche', in italiano."""


@dataclass(frozen=True)
class _Voce:
    plugin: MotorePlugin
    flag: str
    dipende: tuple[str, ...]


class Registro:
    def __init__(self, flag_attivo: Callable[[str], bool]) -> None:
        self._flag_attivo = flag_attivo
        self._voci: dict[str, _Voce] = {}

    def nomi(self) -> tuple[str, ...]:
        return tuple(self._voci)

    def register(self, plugin: object, flag: str, dipende: Iterable[str] = ()) -> None:
        nome = getattr(plugin, "nome", "")
        if not isinstance(nome, str) or not nome.strip():
            raise PluginRifiutato("il plugin non ha un nome")
        if nome in self._voci:
            raise PluginRifiutato(f"{nome}: nome gia' registrato")
        self._controlla_versione(plugin, nome)
        if not isinstance(flag, str) or not flag or not feature_flags.known(flag):
            raise PluginRifiutato(f"{nome}: il flag {flag!r} non e' in feature_flags.DEFAULTS")
        if not isinstance(plugin, MotorePlugin):
            raise PluginRifiutato(f"{nome}: mancano i metodi del contratto dei plugin")
        dichiarazione = self._dichiarazione(plugin, nome)
        if dichiarazione.nome != nome or dichiarazione.flag != flag:
            raise PluginRifiutato(f"{nome}: nome o flag diversi da quelli dichiarati")
        if dichiarazione.ruolo.value != getattr(plugin, "ruolo", ""):
            raise PluginRifiutato(f"{nome}: ruolo diverso da quello dichiarato")
        problemi = problemi_plugin(plugin)
        if problemi:
            raise PluginRifiutato(
                f"{nome}: non rispetta il contratto dei plugin ({'; '.join(problemi)})"
            )
        dipendenze = tuple(dipende or ())
        mancanti = [dip for dip in dipendenze if dip not in self._voci]
        if mancanti:
            raise PluginRifiutato(f"{nome}: dipende da {mancanti[0]}, da registrare prima")
        self._voci[nome] = _Voce(plugin, flag, dipendenze)

    @staticmethod
    def _controlla_versione(plugin: object, nome: str) -> None:
        versione = getattr(plugin, "versione_contratto", None)
        if isinstance(versione, bool) or not isinstance(versione, int) or versione < 1:
            raise PluginRifiutato(f"{nome}: versione del contratto non valida")
        if versione > VERSIONE_CONTRATTO:
            raise PluginRifiutato(
                f"{nome}: parla il contratto {versione}, il nucleo arriva al {VERSIONE_CONTRATTO}"
            )
        if versione < VERSIONE_CONTRATTO:
            logger.warning(
                "%s: contratto %s piu' vecchio del nucleo (%s)", nome, versione, VERSIONE_CONTRATTO
            )

    @staticmethod
    def _dichiarazione(plugin: MotorePlugin, nome: str) -> Dichiarazione:
        try:
            dichiarazione = plugin.dichiara()
        except Exception:
            logger.exception("%s: dichiarazione non riuscita", nome)
            raise PluginRifiutato(f"{nome}: la dichiarazione non e' riuscita") from None
        if not isinstance(dichiarazione, Dichiarazione):
            raise PluginRifiutato(f"{nome}: la dichiarazione non e' del tipo atteso")
        return dichiarazione

    def _flag_necessari(self, nome: str) -> list[str]:
        """Flag del nucleo, del plugin e di tutte le sue dipendenze, in ordine e senza ripetizioni."""
        flag = [FLAG_NUCLEO]
        da_vedere = [nome]
        while da_vedere:
            voce = self._voci[da_vedere.pop(0)]
            if voce.flag not in flag:
                flag.append(voce.flag)
            da_vedere.extend(voce.dipende)
        return flag

    def esegui(self, nome: str, ctx: Contesto) -> Esito:
        if nome not in self._voci:
            raise LookupError(f"plugin non registrato: {nome}")
        spenti = [flag for flag in self._flag_necessari(nome) if not self._flag_attivo(flag)]
        if spenti:
            return Esito(
                stato=StatoEsito.SALTATO,
                messaggio=f"{nome}: non eseguito, flag spento ({spenti[0]})",
            )
        try:
            esito = self._voci[nome].plugin.esegui(ctx.per_esecuzione())
        except Exception:
            logger.exception("plugin %s fermato da un errore", nome)
            return Esito(
                stato=StatoEsito.FALLITO, messaggio=f"il plugin {nome} si e' fermato con un errore"
            )
        if not isinstance(esito, Esito):
            logger.error("plugin %s: esito di tipo %s", nome, type(esito).__name__)
            return Esito(
                stato=StatoEsito.FALLITO,
                messaggio=f"il plugin {nome} non ha restituito un esito valido",
            )
        return esito


def _carica(percorso: str) -> object:
    """Istanza del plugin di una voce; il sorgente si controlla prima di importarlo."""
    if percorso not in {voce[0] for voce in PREDEFINITI}:
        raise PluginRifiutato(f"{percorso}: non e' una voce di PREDEFINITI")
    modulo, _, classe = percorso.partition(":")
    spec = importlib.util.find_spec(modulo) if modulo else None
    if spec is None or not spec.origin or not classe:
        raise PluginRifiutato(f"{percorso}: modulo o classe del plugin non trovati")
    sorgente = Path(spec.origin).read_text(encoding="utf-8")
    problemi = problemi_sorgente(sorgente, modulo.rpartition(".")[0])
    if problemi:
        raise PluginRifiutato(f"{percorso}: non rispetta il contratto dei plugin ({problemi[0]})")
    return getattr(importlib.import_module(modulo), classe)()


def da_predefiniti(flag_attivo: Callable[[str], bool]) -> Registro:
    """Registro con i plugin di `PREDEFINITI`, importati solo qui. Una voce rotta si salta, con il log."""
    registro = Registro(flag_attivo)
    for percorso, flag, dipende in PREDEFINITI:
        try:
            registro.register(_carica(percorso), flag, dipende)
        except Exception:
            logger.exception("plugin %s non caricato: si prosegue con gli altri", percorso)
    return registro
