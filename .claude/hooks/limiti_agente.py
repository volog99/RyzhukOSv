"""Limiti dei subagent: avviso da 100 turni o 85k di contesto, chiusura da 120 turni o 100k.

Usato da `bash_guard.py` e `read_guard.py`, che lo caricano per percorso (con `-I` la cartella dell'hook non è negli
import). Vale solo per i subagent: nel payload degli hook di Claude Code `agent_id` c'è solo quando lo strumento è
chiamato da un subagent («Present only when the hook fires from within a subagent», schema degli hook nella 2.1.332).
`transcript_path` è quello della sessione principale; il transcript del subagent sta in
`<transcript_path senza .jsonl>/subagents/agent-<agent_id>.jsonl`.
Il tetto rigido resta `maxTurns` nel frontmatter degli agenti (`.claude/agents/*.md`), con margine per chiudere.
"""

from __future__ import annotations

import json
from pathlib import Path

AVVISO_TURNI = 100
CHIUSURA_TURNI = 120
AVVISO_CONTESTO = 85_000
CHIUSURA_CONTESTO = 100_000
CHIUSURA = (
    "limite dell'agente raggiunto ({turni} turni, contesto {k}k; tetto {t} turni o {c}k): chiudi ora. "
    "Commit e push del lavoro, nota di passaggio (fatto, mancante, prossimo passo, file) nella descrizione della "
    "PR, poi il rapporto finale: la regia avvia un agente nuovo. Restano permessi solo git, gh e scripts/commit.sh."
)
AVVISO = (
    "Avviso limiti: {turni} turni, contesto {k}k. Alla soglia di {t} turni o {c}k gli strumenti si fermano: "
    "porta il lavoro a un punto di commit e prepara la nota di passaggio."
)


BLOCCATI = {
    "esecutore-tappa"
}  # gli altri subagent lavorano in sola lettura: al limite solo un avviso
LETTURA = (
    "Avviso limiti: {turni} turni, contesto {k}k, oltre il tetto di {t} turni o {c}k: chiudi ora con il rapporto "
    "finale su ciò che hai già controllato."
)


def tipo(payload: dict, path: Path) -> str:
    """Tipo dell'agente: `agent_type` del payload (documentato con `agent_id`), altrimenti `agentType` del
    `.meta.json` accanto al transcript; "" se non si sa."""
    dichiarato = str(payload.get("agent_type") or "")
    if dichiarato:
        return dichiarato
    try:
        meta = json.loads(path.with_suffix(".meta.json").read_text(encoding="utf-8"))
        return str(meta.get("agentType") or "") if isinstance(meta, dict) else ""
    except (OSError, ValueError):
        return ""


def transcript(payload: dict) -> Path | None:
    agente = str(payload.get("agent_id") or "")
    principale = str(payload.get("transcript_path") or "")
    if not agente or not principale:
        return None
    p = Path(principale)
    nome = f"agent-{agente}.jsonl"
    if p.name == nome:
        return p
    cartella = p.with_suffix("") / "subagents"
    diretto = cartella / nome
    if diretto.exists():
        return diretto
    return next(iter(cartella.glob(f"**/{nome}")), None) if cartella.is_dir() else None


def misura(path: Path) -> tuple[int, int]:
    """Turni (messaggi distinti del modello) e contesto dell'ultimo turno, in token."""
    visti: set[str] = set()
    contesto = 0
    with path.open(encoding="utf-8", errors="replace") as righe:
        for riga in righe:
            if '"usage"' not in riga:
                continue
            try:
                o = json.loads(riga)
            except ValueError:
                continue
            msg = o.get("message") if isinstance(o, dict) else None
            if not isinstance(msg, dict) or o.get("type") != "assistant" or not msg.get("usage"):
                continue
            u = msg["usage"]
            visti.add(str(msg.get("id") or len(visti)))
            contesto = (
                int(u.get("input_tokens") or 0)
                + int(u.get("cache_read_input_tokens") or 0)
                + int(u.get("cache_creation_input_tokens") or 0)
            )
    return len(visti), contesto


def stato(payload: dict) -> tuple[str, str]:
    """("chiusura", motivo), ("avviso", testo) oppure ("", "") per la sessione principale o sotto soglia."""
    path = transcript(payload)
    if path is None or not path.exists():
        return "", ""
    turni, contesto = misura(path)
    dati = {
        "turni": turni,
        "k": contesto // 1000,
        "t": CHIUSURA_TURNI,
        "c": CHIUSURA_CONTESTO // 1000,
    }
    oltre = turni >= CHIUSURA_TURNI or contesto >= CHIUSURA_CONTESTO
    if tipo(payload, path) not in BLOCCATI:
        return ("avviso", LETTURA.format(**dati)) if oltre and turni % 5 == 0 else ("", "")
    if oltre:
        return "chiusura", CHIUSURA.format(**dati)
    vicino = turni >= AVVISO_TURNI or contesto >= AVVISO_CONTESTO
    if vicino and turni % 5 == 0:  # un avviso ogni 5 turni, non a ogni chiamata
        return "avviso", AVVISO.format(**dati)
    return "", ""


def avviso_json(testo: str) -> str:
    """Uscita di un hook PreToolUse che lascia passare e aggiunge un testo al contesto dell'agente."""
    return json.dumps(
        {"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": testo}},
        ensure_ascii=False,
    )
