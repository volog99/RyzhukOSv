# Idea da SearchJob (backend/tests/conftest.py, `_no_real_network`); codice riscritto, nessuna riga copiata.
"""Guardia di rete dei test: nessuna connessione fuori dal PC, nessuna eccezione.

Livello socket (connect, connect_ex, sendto, sendmsg, risoluzione dei nomi). Due strade:
- pytest: la fixture autouse di `conftest.py` (install/uninstall + controllo al teardown);
- unittest (`python -m unittest discover -s tests`, come in CI): `test_00_guardia_rete.py`
  la installa all'import e `install_unittest()` fa fallire il test se un tentativo e' stato
  inghiottito da un `except Exception`.
Nota: asyncio con ProactorEventLoop (Windows) usa chiamate native (ConnectEx) che non passano da
`socket.connect`; i test con asyncio devono comunque usare solo localhost.
"""

import ipaddress
import os
import socket
import sys
import threading
import traceback
import unittest

_NOMI_LOCALI = {"localhost", "localhost.localdomain", "ip6-localhost"}
_originali = {}
tentativi = []


class RetePrivataVietata(AssertionError):
    pass


def host_locale(host):
    if isinstance(host, bytes):
        host = host.decode("ascii", "ignore")
    if host is None or host == "":
        return True
    host = str(host).split("%", 1)[0].strip("[]")
    if host.lower() in _NOMI_LOCALI:
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _chiamante():
    """Dove il codice del progetto ha tentato la rete (per trovare il vero colpevole)."""
    pezzi = []
    for riga in traceback.extract_stack()[:-2]:
        if "ryzhuk_os" in riga.filename or "tests" in riga.filename:
            pezzi.append(f"{os.path.basename(riga.filename)}:{riga.lineno}:{riga.name}")
    return " > ".join(pezzi[-4:]) + " [" + threading.current_thread().name + "]"


def controlla(indirizzo):
    # Socket unix: indirizzo str/bytes, non una tupla.
    if not isinstance(indirizzo, tuple) or not indirizzo:
        return
    if not host_locale(indirizzo[0]):
        tentativi.append(repr(indirizzo[0]) + " da " + _chiamante())
        raise RetePrivataVietata(
            f"Connessione di rete bloccata nei test: {indirizzo[0]!r}. "
            "I test non usano la rete: serve un finto."
        )


def _metodo(nome):
    originale = _originali[("socket", nome)]

    def guardato(self, *args, **kwargs):
        if nome == "sendmsg":
            indirizzo = args[3] if len(args) > 3 else kwargs.get("address")
        elif nome == "sendto":
            indirizzo = args[-1] if len(args) >= 2 else None
        else:
            indirizzo = args[0] if args else None
        if indirizzo is not None:
            controlla(indirizzo)
        return originale(self, *args, **kwargs)

    return guardato


def _funzione(nome):
    originale = _originali[("modulo", nome)]

    def guardata(arg=None, *args, **kwargs):
        if nome == "getnameinfo":
            controlla((arg[0] if arg else None,))
        elif nome == "getfqdn":
            if arg:
                controlla((arg,))
        else:
            controlla((arg,))
        return originale(arg, *args, **kwargs)

    return guardata


_METODI = ("connect", "connect_ex", "sendto", "sendmsg")
_FUNZIONI = (
    "getaddrinfo",
    "gethostbyname",
    "gethostbyname_ex",
    "gethostbyaddr",
    "getnameinfo",
    "getfqdn",
)


def install():
    if _originali:
        return
    for nome in _METODI:
        if hasattr(socket.socket, nome):
            _originali[("socket", nome)] = getattr(socket.socket, nome)
            setattr(socket.socket, nome, _metodo(nome))
    for nome in _FUNZIONI:
        _originali[("modulo", nome)] = getattr(socket, nome)
        setattr(socket, nome, _funzione(nome))
    tentativi.clear()


def uninstall():
    for (tipo, nome), originale in _originali.items():
        setattr(socket.socket if tipo == "socket" else socket, nome, originale)
    _originali.clear()


def messaggio_tentativi():
    if not tentativi:
        return ""
    return "Il test ha tentato connessioni di rete (bloccate): " + ", ".join(tentativi)


def install_unittest():
    """Per `unittest`: installa la guardia e fa fallire il test se un tentativo e' stato ignorato."""
    if getattr(sys, "_ryzhuk_pytest", False):
        return  # sotto pytest provvede la fixture di conftest.py (non basta `_pytest` in sys.modules)
    install()
    if getattr(unittest.TestCase.run, "guardia_rete", False):
        return
    run_originale = unittest.TestCase.run

    def run(self, result=None):
        esito = run_originale(self, result)
        if tentativi and result is not None:
            try:
                raise AssertionError(messaggio_tentativi())
            except AssertionError:
                result.addFailure(self, sys.exc_info())
            tentativi.clear()
        return esito

    run.guardia_rete = True
    unittest.TestCase.run = run
