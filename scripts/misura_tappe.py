"""Misura quanto contesto consumano i subagent di Claude Code, tappa per tappa.

Adattato dagli script di misura della regia (turni.py e costo.py, sessione del 11/12/2026), generalizzato.
Legge i transcript `<cartella>/<sessione>/subagents/agent-*.jsonl` con il loro `.meta.json` e stampa solo numeri
e nomi di tappa (mai il contenuto delle sessioni):
- turni (messaggi distinti del modello) e contesto medio e massimo, in migliaia di token;
- token di cache riletti (la voce che cresce con turni x contesto);
- KB entrati per tipo: Read, output Bash, CI (`gh`, `attendi-ci`, `rossi-ci`, `pr-stato`), altro;
- quota di turni con una sola chiamata a uno strumento (bassa = chiamate indipendenti raggruppate).
La tappa è il primo branch creato dall'agente (`git checkout -b`, `git switch -c`, `git worktree add -b`), altrimenti
l'inizio della descrizione dell'agente.

Uso: python -I scripts/misura_tappe.py [--cartella DIR] [--da AAAA-MM-GG] [--tipo esecutore-tappa] [--min-turni N]
Metodo di confronto: docs/ottimizzazione/processo-veloce.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

_BRANCH = re.compile(
    r"\bgit\s+(?:checkout\s+-b|switch\s+-c|worktree\s+add\b[^\n]*?-b)\s+([\w./-]+)"
)
_CI = re.compile(r"\bgh\s|attendi-ci|rossi-ci|pr-stato")
TIPI_KB = ("Read", "Bash", "CI", "altro")


@dataclass
class Misura:
    tappa: str
    tipo: str
    inizio: str = ""
    turni: int = 0
    contesto: list[int] = field(default_factory=list)
    cache_letta: int = 0
    kb: Counter = field(default_factory=Counter)
    turni_con_strumenti: int = 0
    turni_una_chiamata: int = 0


def _testo(contenuto) -> int:
    """Byte di testo di un risultato di strumento (stringa o lista di blocchi)."""
    if isinstance(contenuto, str):
        return len(contenuto.encode("utf-8"))
    if isinstance(contenuto, list):
        return sum(_testo(b.get("text", "")) for b in contenuto if isinstance(b, dict))
    return 0


def _tipo_chiamata(nome: str, ingresso: dict) -> str:
    if nome == "Read":
        return "Read"
    if nome in ("Bash", "PowerShell"):
        return "CI" if _CI.search(str(ingresso.get("command", ""))) else "Bash"
    return "altro"


def misura_agente(transcript: Path) -> Misura | None:
    """Una misura per transcript di subagent; None se il file non ha turni del modello."""
    meta_path = transcript.with_suffix(".meta.json")
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
    m = Misura(tappa="", tipo=str(meta.get("agentType") or "?"))
    uso: dict[str, dict] = {}
    chiamate_per_turno: Counter = Counter()
    chiamate: dict[str, str] = {}
    with transcript.open(encoding="utf-8", errors="replace") as righe:
        for riga in righe:
            try:
                o = json.loads(riga)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            msg = o.get("message") or {}
            if not m.inizio and o.get("timestamp"):
                m.inizio = str(o["timestamp"])[:10]
            contenuto = msg.get("content")
            blocchi: list = contenuto if isinstance(contenuto, list) else []
            if o.get("type") == "assistant" and msg.get("usage"):
                mid = str(msg.get("id") or len(uso))
                uso[mid] = msg["usage"]
                for b in blocchi:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        chiamate_per_turno[mid] += 1
                        ingresso = b.get("input") or {}
                        chiamate[str(b.get("id"))] = _tipo_chiamata(str(b.get("name")), ingresso)
                        trovato = _BRANCH.search(str(ingresso.get("command", "")))
                        if trovato and not m.tappa:
                            m.tappa = trovato.group(1)
            elif o.get("type") == "user":
                for b in blocchi:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        tipo = chiamate.get(str(b.get("tool_use_id")), "altro")
                        m.kb[tipo] += _testo(b.get("content"))
    if not uso:
        return None
    for u in uso.values():
        letta = int(u.get("cache_read_input_tokens") or 0)
        m.cache_letta += letta
        m.contesto.append(
            int(u.get("input_tokens") or 0) + letta + int(u.get("cache_creation_input_tokens") or 0)
        )
    m.turni = len(uso)
    m.turni_con_strumenti = len(chiamate_per_turno)
    m.turni_una_chiamata = sum(1 for n in chiamate_per_turno.values() if n == 1)
    if not m.tappa:
        m.tappa = str(meta.get("description") or "?")[:30]
    return m


def raccogli(cartella: Path, da: str = "", tipo: str = "", min_turni: int = 0) -> list[Misura]:
    misure = []
    for t in sorted(cartella.glob("*/subagents/**/agent-*.jsonl")):
        m = misura_agente(t)
        if m is None or m.turni < min_turni or (da and m.inizio < da) or (tipo and m.tipo != tipo):
            continue
        misure.append(m)
    return misure


def per_tappa(misure: list[Misura]) -> list[Misura]:
    """Somma gli agenti dello stesso tipo sulla stessa tappa (un esecutore ripartito conta una volta)."""
    gruppi: dict[tuple[str, str], Misura] = {}
    for m in misure:
        g = gruppi.setdefault(
            (m.tappa, m.tipo), Misura(tappa=m.tappa, tipo=m.tipo, inizio=m.inizio)
        )
        g.inizio = min(g.inizio, m.inizio) if g.inizio else m.inizio
        g.turni += m.turni
        g.contesto += m.contesto
        g.cache_letta += m.cache_letta
        g.kb.update(m.kb)
        g.turni_con_strumenti += m.turni_con_strumenti
        g.turni_una_chiamata += m.turni_una_chiamata
    return sorted(gruppi.values(), key=lambda g: (g.inizio, g.tappa))


def riga(m: Misura) -> str:
    medio = sum(m.contesto) // len(m.contesto) // 1000 if m.contesto else 0
    massimo = max(m.contesto) // 1000 if m.contesto else 0
    quota = (
        round(100 * m.turni_una_chiamata / m.turni_con_strumenti) if m.turni_con_strumenti else 0
    )
    kb = " | ".join(str(m.kb[k] // 1000) for k in TIPI_KB)
    return (
        f"| {m.tappa} | {m.tipo} | {m.inizio} | {m.turni} | {medio} | {massimo} | "
        f"{round(m.cache_letta / 1e6, 2)} | {kb} | {quota}% |"
    )


INTESTAZIONE = (
    "| Tappa | Agente | Inizio | Turni | Contesto medio (k) | Max (k) | Cache riletta (M) | "
    "KB Read | KB Bash | KB CI | KB altro | Turni con 1 chiamata |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|"
)


def tabella(misure: list[Misura]) -> str:
    return "\n".join([INTESTAZIONE] + [riga(m) for m in per_tappa(misure)])


def _cartella_predefinita() -> Path:
    radice = Path(__file__).resolve().parent.parent
    while radice.parent.name == "worktrees" and radice.parent.parent.name == ".claude":
        radice = radice.parent.parent.parent
    nome = re.sub(r"[^A-Za-z0-9]", "-", str(radice))
    return Path.home() / ".claude" / "projects" / nome


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Turni e contesto dei subagent, per tappa (solo numeri)."
    )
    p.add_argument(
        "--cartella", type=Path, default=None, help="cartella dei transcript del progetto"
    )
    p.add_argument("--da", default="", help="solo agenti partiti da questa data (AAAA-MM-GG)")
    p.add_argument("--tipo", default="", help="solo questo tipo di agente (es. esecutore-tappa)")
    p.add_argument("--min-turni", type=int, default=0, help="salta gli agenti con meno turni")
    a = p.parse_args(argv)
    cartella = a.cartella or _cartella_predefinita()
    if not cartella.is_dir():
        print(f"Cartella dei transcript non trovata: {cartella}")
        return 1
    print(tabella(raccogli(cartella, a.da, a.tipo, a.min_turni)))
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # su Windows, rediretto, sarebbe cp1252
    raise SystemExit(main())
