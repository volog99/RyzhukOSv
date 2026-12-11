# Adattato da tldextract/tldextract/tldextract.py (_PublicSuffixListTLDExtractor, BSD-3-Clause)
"""Dominio registrabile (eTLD+1) con la Public Suffix List, solo sezione ICANN.

Serve alla mappa delle connessioni per nominare un host sconosciuto senza il nome host intero, che può
contenere l'identificativo di un tunnel o di un webhook (spec mappa connessioni §4, criterio 12). La sezione
privata della lista è ignorata di proposito: con essa ``abc.ngrok-free.app`` resterebbe intero.
"""

from __future__ import annotations

import functools
import importlib.resources
import ipaddress
import re
from urllib.parse import urlsplit

_DATA_FILE = "data_files/public_suffix_list.dat"
_PRIVATE_MARKER = "===BEGIN PRIVATE DOMAINS==="
_LABEL = re.compile(r"^[a-z0-9_-]{1,63}$")


def _to_ascii(name: str) -> str:
    """Nome in minuscolo e in punycode; solleva ``UnicodeError`` se non è codificabile."""
    name = name.lower()
    if name.isascii():
        return name
    return ".".join(
        label if label == "*" else label.encode("idna").decode("ascii") for label in name.split(".")
    )


class PublicSuffixList:
    """Regole normali, jolly (``*.``) ed eccezioni (``!``) della sezione ICANN."""

    def __init__(self, rules: set[str], wildcards: set[str], exceptions: set[str]) -> None:
        self._rules = rules
        self._wildcards = wildcards
        self._exceptions = exceptions

    @classmethod
    def from_text(cls, text: str) -> PublicSuffixList:
        rules: set[str] = set()
        wildcards: set[str] = set()
        exceptions: set[str] = set()
        for raw in text.splitlines():
            line = raw.strip()
            if _PRIVATE_MARKER in line:
                break
            if not line or line.startswith("//"):
                continue
            token = line.split()[0]
            try:
                if token.startswith("!"):
                    exceptions.add(_to_ascii(token[1:]))
                elif token.startswith("*."):
                    wildcards.add(_to_ascii(token[2:]))
                else:
                    rules.add(_to_ascii(token))
            except UnicodeError:
                continue
        return cls(rules, wildcards, exceptions)

    def _suffix_index(self, labels: list[str]) -> int:
        """Indice della prima etichetta del suffisso pubblico; la regola più lunga vince, l'eccezione prima."""
        for i in range(len(labels)):
            candidate = ".".join(labels[i:])
            if candidate in self._exceptions:
                return i + 1
            if candidate in self._rules:
                return i
            if i + 1 < len(labels) and ".".join(labels[i + 1 :]) in self._wildcards:
                return i
        return len(labels) - 1  # regola implicita «*»

    def registrable_domain(self, url_or_host: object) -> str:
        labels = _host_labels(url_or_host)
        if len(labels) < 2:
            return ""
        index = self._suffix_index(labels)
        if index < 1:
            return ""
        return ".".join(labels[index - 1 :])


def _host_labels(url_or_host: object) -> list[str]:
    """Etichette dell'host in punycode; lista vuota per valori vuoti, IP o nomi non validi."""
    if not isinstance(url_or_host, str):
        return []
    value = url_or_host.strip()
    if not value:
        return []
    try:
        host = urlsplit(value if "://" in value else "//" + value).hostname
    except ValueError:
        return []
    if not host:
        return []
    host = host.rstrip(".")
    try:
        ipaddress.ip_address(host)
        return []
    except ValueError:
        pass
    try:
        host = _to_ascii(host)
    except UnicodeError:
        return []
    labels = host.split(".")
    if not all(_LABEL.match(label) for label in labels):
        return []
    return labels


@functools.lru_cache(maxsize=1)
def _default_list() -> PublicSuffixList:
    resource = importlib.resources.files("ryzhuk_os") / _DATA_FILE
    return PublicSuffixList.from_text(resource.read_text(encoding="utf-8"))


def registrable_domain(url_or_host: object) -> str:
    """eTLD+1 di un URL o di un host (``a.b.example.co.uk`` → ``example.co.uk``); vuoto se non c'è."""
    return _default_list().registrable_domain(url_or_host)
