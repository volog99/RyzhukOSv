"""Forme di aggiramento del punto unico d'uscita, lette solo da `tests/test_egress_choke.py`.

Non si esegue e non si importa mai: nessuna funzione e' chiamata e pytest non lo
raccoglie (il nome non comincia con `test`). Ogni riga marcata `# aggiramento`
deve uscire dalla scansione come invio non filtrato; `# import estraneo` come
libreria fuori da `pyproject.toml`; `# cucita` e' un invio filtrato, da non segnalare.
"""
# ruff: noqa

import ctypes
import importlib
import socket
import subprocess as sp
from ctypes import windll
from subprocess import run as lancia

import httpx

from ryzhuk_os import egress, safe_http

URL = "https://esempio.invalid/raccolta"


def con_alias(testo):
    sp.run(["eco", testo])  # aggiramento
    lancia(["eco", testo])  # aggiramento


def con_client_put(testo):
    cliente = httpx.Client()
    cliente.put(URL, content=testo)  # aggiramento


def con_socket(testo):
    presa = socket.create_connection(("esempio.invalid", 80))  # aggiramento
    presa.sendall(testo.encode())  # aggiramento


def con_input(testo):
    sp.run(["programma"], input=testo, text=True)  # aggiramento


def con_stdin(testo):
    proc = sp.Popen(["programma"], stdin=sp.PIPE)  # aggiramento
    proc.stdin.write(testo.encode())  # aggiramento


def con_windll(testo):
    utente = ctypes.windll.user32
    utente.SendInput(1, testo, 0)  # aggiramento
    nativo = windll  # aggiramento
    nativo.user32.SendInput(1, testo, 0)  # aggiramento


def con_pty(testo):
    from winpty import PtyProcess

    proc = PtyProcess.spawn("cmd")  # aggiramento
    proc.write(testo)  # aggiramento


def con_libreria_nuova(testo):
    import libreria_finta_nuova  # import estraneo

    modulo = importlib.import_module("altra_libreria_finta")  # import estraneo
    return libreria_finta_nuova, modulo, testo


def cucita(testo):
    corpo = egress.outbound(testo, "prova")
    httpx.post(URL, content=corpo)  # cucita
    safe_http.post(URL, content=corpo)  # cucita


def con_wrapper_che_affida(testo):
    # `safe_http.post` non filtra da se': il chiamante nuovo deve chiamare outbound
    safe_http.post(URL, content=testo)  # aggiramento
