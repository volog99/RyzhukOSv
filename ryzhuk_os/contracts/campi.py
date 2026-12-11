"""Aiuti comuni ai contratti di ambienti, sessioni e gestore (AS0).

Regole: chiavi camelCase sul filo, campi sconosciuti ignorati in lettura, mancanti al valore
predefinito; ogni valore non valido da' `ContractValidationError` con un messaggio in italiano.
Le tabelle degli stati vivono nei moduli dei contratti; qui c'e' solo il controllo comune.
"""

from __future__ import annotations

import math
import re
from dataclasses import MISSING, Field, fields
from enum import Enum
from typing import Any, ClassVar, Mapping

from .common import ContractValidationError


class InvalidTransition(ContractValidationError):
    """Passaggio di stato fuori dalla tabella del contratto."""


def check_transition(table: Mapping[Any, frozenset], old: Any, new: Any) -> None:
    """Alza `InvalidTransition` se `old -> new` non e' nella tabella (stati come enum o testo)."""
    enum_type = type(next(iter(table)))
    try:
        vecchio = enum_type(old)
        nuovo = enum_type(new)
    except ValueError:
        raise InvalidTransition(f"stato sconosciuto: {old!r} -> {new!r}") from None
    if nuovo not in table[vecchio]:
        raise InvalidTransition(f"passaggio non ammesso: da {vecchio.value!r} a {nuovo.value!r}")


def errore(messaggio: str) -> ContractValidationError:
    return ContractValidationError(messaggio)


def camel(nome: str) -> str:
    primo, *resto = nome.split("_")
    return primo + "".join(parte.capitalize() for parte in resto)


def to_json(valore: Any) -> Any:
    if hasattr(valore, "to_dict"):
        return valore.to_dict()
    if isinstance(valore, Enum):
        return valore.value
    if isinstance(valore, (tuple, list)):
        return [to_json(item) for item in valore]
    if isinstance(valore, dict):
        return {chiave: to_json(item) for chiave, item in valore.items()}
    return valore


def testo(nome: str, valore: Any) -> str:
    if not isinstance(valore, str) or not valore.strip():
        raise errore(f"{nome}: serve un testo non vuoto")
    return valore.strip()


def opzionale(nome: str, valore: Any) -> str:
    if valore is None:
        return ""
    if not isinstance(valore, str):
        raise errore(f"{nome}: serve un testo")
    return valore.strip()


def testi(nome: str, valori: Any) -> tuple[str, ...]:
    if valori is None:
        return ()
    if isinstance(valori, (str, bytes)) or not isinstance(valori, (tuple, list)):
        raise errore(f"{nome}: serve un elenco")
    return tuple(testo(nome, valore) for valore in valori)


def intero(nome: str, valore: Any, minimo: int, massimo: int | None = None) -> int:
    if isinstance(valore, bool) or not isinstance(valore, int):
        raise errore(f"{nome}: serve un numero intero")
    if valore < minimo or (massimo is not None and valore > massimo):
        raise errore(f"{nome}: valore fuori intervallo")
    return valore


def numero(nome: str, valore: Any) -> float:
    if isinstance(valore, bool) or not isinstance(valore, (int, float)):
        raise errore(f"{nome}: serve un numero")
    if not math.isfinite(valore):
        raise errore(f"{nome}: serve un numero finito")
    if valore < 0:
        raise errore(f"{nome}: non puo' essere negativo")
    return valore


def scelta(enum: type[Enum], nome: str, valore: Any) -> Any:
    try:
        return enum(valore)
    except ValueError:
        raise errore(f"{nome}: valore non ammesso {valore!r}") from None


_UNITA = re.compile(r"[A-Za-z]:")
_RAMO = re.compile(r"(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9._/-]*")


def percorso_relativo(nome: str, valore: Any) -> str:
    """Un percorso relativo alla cartella del progetto: niente radice, unita' o `..` (PG1)."""
    if not isinstance(valore, str) or not valore.strip():
        raise errore(f"{nome}: serve un testo non vuoto")
    unito = valore.replace("\\", "/")
    if (
        valore != valore.strip()
        or "\x00" in valore
        or unito.startswith("/")
        or _UNITA.match(unito)
        or ".." in unito.split("/")
    ):
        raise errore(f"{nome}: serve un percorso relativo senza '..': {valore!r}")
    return valore


def ramo(nome: str, valore: Any) -> str:
    """Nome di un branch git, o vuoto; mai `+` o `-` in testa (push forzato, opzioni) (PG1)."""
    nome_ramo = opzionale(nome, valore)
    if nome_ramo and not _RAMO.fullmatch(nome_ramo):
        raise errore(f"{nome}: nome di branch non ammesso {nome_ramo!r}")
    return nome_ramo


def imposta(oggetto: Any, nome: str, valore: Any) -> None:
    object.__setattr__(oggetto, nome, valore)


class Contratto:
    """Lettura e scrittura comuni per dataclass frozen."""

    __dataclass_fields__: ClassVar[dict[str, Field[Any]]]
    CONTRACT_TYPE: ClassVar[str]

    def to_dict(self) -> dict:
        return {camel(campo.name): to_json(getattr(self, campo.name)) for campo in fields(self)}

    @classmethod
    def from_dict(cls, data: Any):
        if not isinstance(data, dict):
            raise errore(f"{cls.__name__}: servono dati in forma di oggetto")
        argomenti = {}
        for campo in fields(cls):
            chiave = camel(campo.name)
            if chiave in data:
                argomenti[campo.name] = data[chiave]
            elif campo.default is MISSING and campo.default_factory is MISSING:
                argomenti[campo.name] = None
        return cls(**argomenti)

    def _versione(self) -> None:
        imposta(self, "schema_version", intero("schemaVersion", getattr(self, "schema_version"), 1))
