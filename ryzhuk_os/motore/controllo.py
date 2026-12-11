"""Controlli statici sui plugin del motore (spec motore, 2.2, 2.6 e criteri 3 e 6).

- `problemi_sorgente` / `problemi_plugin`: scansione AST del modulo di un plugin; un plugin passa solo dal
  `Contesto` e non importa i moduli autorevoli (permessi, gate, store, ledger, vault) ne' strumenti che li
  aggirano (shell, rete, import dinamici). E' una difesa in profondita', non una sandbox: il confine vero
  resta il `Contesto` a porte strette.
- `fuori_perimetro_aggiunta`: i file di un diff che un'«aggiunta plugin» non dovrebbe toccare.
"""

from __future__ import annotations

import ast
import fnmatch
import inspect
import re
from collections.abc import Iterable

from ryzhuk_os.motore.protocollo import PORTE

PACCHETTO_PLUGIN = "ryzhuk_os.motore.plugin"
MODULI_AMMESSI = ("ryzhuk_os.contracts.motore", "ryzhuk_os.motore.protocollo")
# Moduli della libreria standard ammessi: solo calcolo e testo. Shell, rete, file, ambiente, import
# dinamici (os, sys, builtins, asyncio, subprocess, socket, ssl, importlib...) passano dalle porte del
# Contesto. Un modulo non in elenco, anche di terze parti, e' rifiutato.
STDLIB_AMMESSI = frozenset(
    {
        "__future__",
        "abc",
        "bisect",
        "collections",
        "dataclasses",
        "datetime",
        "decimal",
        "difflib",
        "enum",
        "fnmatch",
        "fractions",
        "functools",
        "heapq",
        "itertools",
        "json",
        "math",
        "numbers",
        "operator",
        "re",
        "statistics",
        "string",
        "textwrap",
        "typing",
        "uuid",
        "zoneinfo",
    }
)
NOMI_VIETATI = frozenset(
    {"eval", "exec", "compile", "globals", "vars", "getattr", "setattr", "delattr"}
)
NOMI_DUNDER_AMMESSI = frozenset({"__name__"})
ATTRIBUTI_DUNDER_AMMESSI = frozenset({"__init__"})
ATTRIBUTI_VIETATI = frozenset(
    {
        "store",
        "set_flag",
        "set_setting",
        "setting",
        "delete_setting",
        "add_credential",
        "credential",
        "credentials",
    }
)
NOME_VALIDO = re.compile(r"^[a-z0-9_]+$")


def _modulo_assoluto(nodo: ast.ImportFrom, pacchetto: str) -> str:
    if not nodo.level:
        return nodo.module or ""
    parti = pacchetto.split(".")
    base = parti[: max(len(parti) - nodo.level + 1, 0)]
    return ".".join(base + ([nodo.module] if nodo.module else []))


def _ammesso(modulo: str) -> bool:
    return any(modulo == ammesso or modulo.startswith(ammesso + ".") for ammesso in MODULI_AMMESSI)


def _problema_import(modulo: str) -> str:
    radice = modulo.split(".")[0]
    if radice == "ryzhuk_os":
        if _ammesso(modulo):
            return ""
        return f"importa {modulo}: un plugin usa solo il Contesto e i contratti del motore"
    if radice in STDLIB_AMMESSI:
        return ""
    return f"importa {modulo}: modulo non in elenco; shell, rete e file passano dalle porte del Contesto"


def _dunder(nome: str) -> bool:
    return len(nome) > 4 and nome.startswith("__") and nome.endswith("__")


def _nomi_contesto(albero: ast.AST) -> set[str]:
    """Parametri che portano il contesto: chiamati `ctx` o annotati `Contesto`."""
    nomi = {"ctx"}
    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.arg) and nodo.annotation is not None:
            testo = ast.unparse(nodo.annotation)
            if testo.split(".")[-1].strip("'\"") == "Contesto":
                nomi.add(nodo.arg)
    return nomi


def problemi_sorgente(sorgente: str, pacchetto: str = PACCHETTO_PLUGIN) -> list[str]:
    """Problemi del sorgente di un plugin, in italiano; lista vuota se il plugin rispetta il contratto."""
    if not (sorgente or "").strip():
        return []
    try:
        albero = ast.parse(sorgente)
    except (SyntaxError, ValueError) as errore:
        riga = getattr(errore, "lineno", None) or 0
        return [f"sorgente non leggibile (errore di sintassi alla riga {riga})"]

    contesto = _nomi_contesto(albero)
    problemi: list[str] = []

    def segnala(nodo: ast.AST, testo: str) -> None:
        problemi.append(f"riga {getattr(nodo, 'lineno', 0)}: {testo}")

    for nodo in ast.walk(albero):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                testo = _problema_import(alias.name)
                if testo:
                    segnala(nodo, testo)
        elif isinstance(nodo, ast.ImportFrom):
            modulo = _modulo_assoluto(nodo, pacchetto)
            if any(alias.name == "*" for alias in nodo.names):
                segnala(nodo, f"importa tutto da {modulo}: si importano i nomi uno a uno")
                continue
            if modulo in ("ryzhuk_os", "ryzhuk_os.motore", "ryzhuk_os.contracts"):
                # `from ryzhuk_os.contracts import motore` importa un modulo: si giudica il nome importato.
                nomi = [modulo + "." + alias.name for alias in nodo.names]
                testo = next(
                    (_problema_import(nome) for nome in nomi if _problema_import(nome)), ""
                )
            else:
                testo = _problema_import(modulo)
            if testo:
                segnala(nodo, testo)
        elif isinstance(nodo, ast.Name) and (
            nodo.id in NOMI_VIETATI or (_dunder(nodo.id) and nodo.id not in NOMI_DUNDER_AMMESSI)
        ):
            segnala(nodo, f"usa {nodo.id}: vietato in un plugin")
        elif isinstance(nodo, ast.Attribute):
            privato_altrui = nodo.attr.startswith("_") and not (
                isinstance(nodo.value, ast.Name) and nodo.value.id in ("self", "cls")
            )
            if _dunder(nodo.attr) and nodo.attr not in ATTRIBUTI_DUNDER_AMMESSI:
                segnala(nodo, f"usa .{nodo.attr}: gli attributi speciali non sono per i plugin")
            elif privato_altrui and not _dunder(nodo.attr):
                segnala(
                    nodo, f"usa .{nodo.attr}: un plugin non tocca le parti private di altri oggetti"
                )
            elif nodo.attr in ATTRIBUTI_VIETATI:
                segnala(nodo, f"usa .{nodo.attr}: store, flag e credenziali non sono per i plugin")
            elif (
                isinstance(nodo.value, ast.Name)
                and nodo.value.id in contesto
                and nodo.attr not in PORTE
            ):
                segnala(
                    nodo, f"usa ctx.{nodo.attr}: il contesto ha solo le porte {', '.join(PORTE)}"
                )
    return problemi


def problemi_plugin(plugin: object) -> list[str]:
    """Scansione del modulo intero in cui e' definita la classe del plugin."""
    try:
        modulo = inspect.getmodule(type(plugin))
        if modulo is None:
            raise TypeError("modulo del plugin non trovato")
        sorgente = inspect.getsource(modulo)
    except (OSError, TypeError):
        return ["sorgente del plugin non leggibile: senza sorgente non si puo' controllare"]
    return problemi_sorgente(sorgente, getattr(modulo, "__package__", None) or PACCHETTO_PLUGIN)


def _normalizza(percorso: str) -> str:
    return (percorso or "").strip().replace("\\", "/")


def fuori_perimetro_aggiunta(
    percorsi: Iterable[str], nome: str, cambia_contratto: bool = False
) -> list[str]:
    """I file di un diff fuori dal perimetro di «aggiunta plugin» (spec 2.6), nell'ordine dato."""
    if not isinstance(nome, str) or not NOME_VALIDO.match(nome):
        raise ValueError(
            "nome del plugin non valido: solo lettere minuscole, cifre e trattino basso"
        )
    ammessi = {
        f"ryzhuk_os/motore/plugin/{nome}.py",
        "ryzhuk_os/motore/registro.py",
        "ryzhuk_os/feature_flags.py",
        "schemas/motore/soglie.default.json",
        f"tests/motore/test_{nome}.py",
    }
    if cambia_contratto:
        ammessi |= {"ryzhuk_os/contracts/motore.py", ".cline/memory/contract-registry.md"}
    fuori = []
    for grezzo in percorsi:
        percorso = _normalizza(grezzo)
        if not percorso or percorso in ammessi:
            continue
        if cambia_contratto and fnmatch.fnmatchcase(
            percorso, "schemas/contracts/motore-*.schema.json"
        ):
            continue
        fuori.append(percorso)
    return fuori
