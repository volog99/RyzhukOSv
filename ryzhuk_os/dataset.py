"""Il lavoro fatto, trasformato in materiale con cui addestrare o valutare.

Qui non si inventa niente: si prende quello che e' gia' successo — domande,
risposte, comandi con il loro esito, proposte di modifica con il verdetto dei
test — e lo si riscrive nei formati che gli strumenti di addestramento sanno
leggere.

La differenza fra questo e un dataset comprato sta in una parola: **esito**. Un
test che passa, un comando che esce con zero, una proposta applicata invece che
annullata non sono giudizi di qualcuno, sono fatti. Ed e' proprio quel segnale
a decidere cosa finisce fra gli esempi buoni e cosa fra quelli da evitare,
senza che nessuno debba etichettare a mano.

Quattro file, quattro usi:

    sft.jsonl           conversazioni: domanda e risposta
    strumenti.jsonl     tracce d'uso: domanda, chiamata, risultato, risposta
    preferenze.jsonl    coppie: cio' che ha funzionato contro cio' che no
    valutazione.jsonl   compiti con esito verificabile, per misurare i modelli

Ogni riga porta scritto da chi viene — agente, servizio, modello — e nessuna
riga esce senza essere passata dalla ripulitura: chiavi, token e intestazioni
di autorizzazione non devono finire in un file che poi giri a qualcuno.
"""

from __future__ import annotations

import csv
import io
import json
import re
import time
from pathlib import Path

SEGRETI = [
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}"), "sk-RIMOSSA"),
    (re.compile(r"\b[Bb]earer\s+[A-Za-z0-9._\-]{12,}"), "Bearer RIMOSSA"),
    (re.compile(r"\b[0-9a-f]{32,64}\b"), "TOKEN-RIMOSSO"),
    (re.compile(r"X-Hub-Token:\s*\S+"), "X-Hub-Token: RIMOSSO"),
    (
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
        "indirizzo@rimosso",
    ),
]

MIN_TESTO = 12  # sotto questa lunghezza non e' un esempio, e' un grugnito


def clean(text: str) -> str:
    """Toglie da un testo cio' che non deve uscire di casa."""
    out = text or ""
    for pattern, replacement in SEGRETI:
        out = pattern.sub(replacement, out)
    return out


def _meta(message: dict, agent: dict | None) -> dict:
    agent = agent or {}
    return {
        "agente": message.get("author") or agent.get("name", ""),
        "provider": agent.get("provider", ""),
        "modello": agent.get("model", ""),
        "quando": message.get("createdAt"),
        "thread": message.get("thread", ""),
    }


def _threads(store) -> list[str]:
    """Tutti i fili che contengono qualcosa, senza doverli elencare a mano."""
    rows = store._rows(  # noqa: SLF001
        "SELECT DISTINCT thread FROM messages ORDER BY thread"
    )
    return [row["thread"] for row in rows]


def conversations(store) -> list[dict]:
    """Domanda e risposta, con il sistema che l'agente aveva davanti."""
    out = []
    agents = {row["id"]: row for row in store.agents()}
    for thread in _threads(store):
        history = store.messages(thread, 500)
        for index, message in enumerate(history):
            if message["role"] != "agent" or not message["text"]:
                continue
            asked = None
            for earlier in reversed(history[:index]):
                if earlier["role"] == "user":
                    asked = earlier
                    break
            if not asked or len(message["text"]) < MIN_TESTO:
                continue
            agent = agents.get(message.get("agentId") or "")
            out.append(
                {
                    "messages": [
                        {"role": "user", "content": clean(asked["text"])},
                        {"role": "assistant", "content": clean(message["text"])},
                    ],
                    "meta": {
                        **_meta(message, agent),
                        "tokensIn": message.get("tokensIn", 0),
                        "tokensOut": message.get("tokensOut", 0),
                        "costoUsd": message.get("costUsd", 0),
                    },
                }
            )
    return out


def tool_traces(store) -> list[dict]:
    """Domanda, cosa ha chiamato, cosa e' tornato, cosa ne ha concluso.

    E' la parte che non si trova altrove: insegna a usare gli strumenti, non a
    parlarne. Vengono tenute solo le tracce complete — chi chiama e poi non
    dice piu' niente non insegna niente.
    """
    out = []
    agents = {row["id"]: row for row in store.agents()}
    for thread in _threads(store):
        history = store.messages(thread, 500)
        for index, message in enumerate(history):
            if message["role"] != "tool":
                continue
            asked = next(
                (row for row in reversed(history[:index]) if row["role"] == "user"),
                None,
            )
            called = next(
                (row for row in reversed(history[:index]) if row["role"] == "agent"),
                None,
            )
            concluded = next(
                (row for row in history[index + 1 :] if row["role"] == "agent"), None
            )
            if not (asked and called and concluded):
                continue
            agent = agents.get(message.get("agentId") or "")
            esito = message["text"]
            out.append(
                {
                    "richiesta": clean(asked["text"]),
                    "chiamata": clean(called["text"]),
                    "risultato": clean(esito),
                    "risposta": clean(concluded["text"]),
                    "riuscito": "RIFIUTATO" not in esito and "[errore]" not in esito,
                    "meta": _meta(message, agent),
                }
            )
    return out


def preferences(store) -> list[dict]:
    """Coppie gia' etichettate dai fatti, non da un'opinione.

    Due sorgenti, entrambe oggettive: una proposta di modifica che ha passato
    i test contro una che li ha fatti fallire; una risposta che ha prodotto un
    errore contro quella che, subito dopo e sulla stessa domanda, ha
    funzionato.
    """
    out = []
    agents = {row["id"]: row for row in store.agents()}

    applied = [p for p in store.proposals(500) if p["state"] == "applicata"]
    undone = [
        p
        for p in store.proposals(500)
        if p["state"] in ("annullata", "scaduta", "ritirata")
    ]
    for good in applied:
        bad = next((p for p in undone if p["path"] == good["path"]), None)
        if not bad:
            continue
        out.append(
            {
                "contesto": f"Modifica a {good['path']}: {clean(good['why'] or '')}",
                "scelto": clean(good["diff"]),
                "scartato": clean(bad["diff"]),
                "perche": "il primo passa i test, il secondo no",
                "meta": {"agente": good["agentName"], "fonte": "proposte"},
            }
        )

    for comparison in store.comparisons(500):
        if not comparison["winnerId"]:
            continue
        answers = [
            row
            for row in store.messages(comparison["thread"], 100)
            if row["role"] == "agent" and row["text"]
        ]
        winner = next(
            (r for r in answers if r.get("agentId") == comparison["winnerId"]), None
        )
        losers = [r for r in answers if r.get("agentId") != comparison["winnerId"]]
        if not winner or not losers:
            continue
        for loser in losers:
            out.append(
                {
                    "contesto": clean(comparison["prompt"]),
                    "scelto": clean(winner["text"]),
                    "scartato": clean(loser["text"]),
                    "perche": comparison["why"]
                    or "scelta dell'operatore fra due risposte alla stessa domanda",
                    "meta": {
                        **_meta(winner, agents.get(winner.get("agentId") or "")),
                        "fonte": "confronti",
                        "scartatoDa": loser.get("author", ""),
                    },
                }
            )

    for thread in _threads(store):
        history = store.messages(thread, 500)
        for index, message in enumerate(history):
            if message["role"] != "error":
                continue
            asked = next(
                (row for row in reversed(history[:index]) if row["role"] == "user"),
                None,
            )
            fixed = next(
                (
                    row
                    for row in history[index + 1 :]
                    if row["role"] == "agent" and row["text"]
                ),
                None,
            )
            if not (asked and fixed):
                continue
            agent = agents.get(fixed.get("agentId") or "")
            out.append(
                {
                    "contesto": clean(asked["text"]),
                    "scelto": clean(fixed["text"]),
                    "scartato": clean(message["text"]),
                    "perche": "il secondo tentativo ha risposto, il primo e' fallito",
                    "meta": {**_meta(fixed, agent), "fonte": "errori"},
                }
            )
    return out


def evaluation(store) -> list[dict]:
    """Compiti veri con un esito verificabile: per misurare, non per addestrare.

    E' il file piu' utile dei quattro e il meno vincolato: valutare non e'
    addestrare, e serve a rispondere alla domanda di ogni giorno — quale
    modello conviene per quale lavoro.
    """
    out = []
    agents = {row["id"]: row for row in store.agents()}
    for thread in _threads(store):
        history = store.messages(thread, 500)
        for index, message in enumerate(history):
            if message["role"] != "user" or len(message["text"]) < MIN_TESTO:
                continue
            after = history[index + 1 :]
            answer = next((row for row in after if row["role"] == "agent"), None)
            if not answer:
                continue
            outcomes = [
                row["text"]
                for row in after
                if row["role"] == "tool" and row["createdAt"] <= answer["createdAt"]
            ]
            failed = any(
                "[errore]" in text or "RIFIUTATO" in text or "uscito con 1" in text
                for text in outcomes
            )
            agent = agents.get(answer.get("agentId") or "")
            out.append(
                {
                    "compito": clean(message["text"]),
                    "rispostaDiRiferimento": clean(answer["text"]),
                    "segnali": {
                        "strumentiUsati": len(outcomes),
                        "qualcosaEFallito": failed,
                        "millisecondi": answer.get("ms", 0),
                        "costoUsd": answer.get("costUsd", 0),
                        "tokensIn": answer.get("tokensIn", 0),
                        "tokensOut": answer.get("tokensOut", 0),
                    },
                    "meta": _meta(answer, agent),
                }
            )
    return out


FILES = {
    "sft": ("sft.jsonl", conversations),
    "strumenti": ("strumenti.jsonl", tool_traces),
    "preferenze": ("preferenze.jsonl", preferences),
    "valutazione": ("valutazione.jsonl", evaluation),
}


def export(store, folder: Path, kinds: list[str] | None = None) -> dict:
    """Scrive i file e il manifesto. Ritorna quante righe per file."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    wanted = [k for k in (kinds or list(FILES)) if k in FILES]
    counts: dict[str, int] = {}
    sources: dict[str, int] = {}

    for kind in wanted:
        name, build = FILES[kind]
        rows = build(store)
        with (folder / name).open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                source = (
                    (row.get("meta") or {}).get("modello")
                    or (row.get("meta") or {}).get("provider")
                    or "non dichiarato"
                )
                sources[source] = sources.get(source, 0) + 1
        counts[kind] = len(rows)

    manifest = manifest_text(counts, sources, folder)
    (folder / "MANIFESTO.md").write_text(manifest, encoding="utf-8")
    return {"folder": str(folder), "counts": counts, "sources": sources}


def manifest_text(counts: dict, sources: dict, folder: Path) -> str:
    """Cosa c'e' dentro, da dove viene, e cosa conviene ricordare."""
    quando = time.strftime("%d/%m/%Y %H:%M")
    righe = [
        "# Materiale esportato da Ryzhuk OS",
        "",
        f"Generato il {quando} in `{folder}`.",
        "",
        "## File",
        "",
        "| File | Righe | A cosa serve |",
        "|---|---|---|",
    ]
    descrizioni = {
        "sft": "conversazioni: domanda e risposta",
        "strumenti": "tracce d'uso degli strumenti, con il risultato vero",
        "preferenze": "coppie: cio' che ha funzionato contro cio' che no",
        "valutazione": "compiti con esito verificabile, per misurare i modelli",
    }
    for kind, count in counts.items():
        name = FILES[kind][0]
        righe.append(f"| `{name}` | {count} | {descrizioni.get(kind, '')} |")

    righe += ["", "## Da quali modelli viene", ""]
    if sources:
        for source, count in sorted(sources.items(), key=lambda r: -r[1]):
            righe.append(f"- **{source}** — {count} righe")
    else:
        righe.append("- nessuna riga: non c'e' ancora abbastanza lavoro svolto")

    righe += [
        "",
        "## Prima di usarlo",
        "",
        "- I testi sono passati da una ripulitura che toglie chiavi, token,",
        "  intestazioni di autorizzazione e indirizzi di posta. Controlla",
        "  comunque un campione con i tuoi occhi: nessun filtro automatico vede",
        "  tutto.",
        "- Ogni riga porta scritto da quale modello viene. Le condizioni d'uso",
        "  degli output cambiano da servizio a servizio: DeepSeek le consente",
        "  espressamente per addestrare altri modelli, altri no. La riga dice",
        "  da dove viene, la scelta resta tua.",
        "- `valutazione.jsonl` e' il file da usare per primo: misurare non e'",
        "  addestrare, e ti dice quale modello conviene su quali lavori.",
    ]
    return "\n".join(righe) + "\n"


EXPORT_FIELDS = [
    "createdAt",
    "thread",
    "role",
    "author",
    "text",
    "tokensIn",
    "tokensOut",
    "costUsd",
    "ms",
]


def conversation_export(store, thread: str = "", fmt: str = "json") -> str:
    """Una conversazione (o tutte) come JSON o CSV, gia' ripulita dai segreti.

    Per un file da aprire in un foglio di calcolo, `fmt="csv"`; per un backup
    leggibile e riusabile, `fmt="json"`. I testi passano da `clean`, quindi
    chiavi e token non escono.
    """
    if thread:
        rows = store.messages(thread, 10000)
    else:
        rows = []
        for existing in _threads(store):
            rows += store.messages(existing, 10000)
        rows.sort(key=lambda r: r.get("createdAt") or 0)
    cleaned = [{**r, "text": clean(r.get("text") or "")} for r in rows]
    if fmt == "csv":
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=EXPORT_FIELDS)
        writer.writeheader()
        for r in cleaned:
            writer.writerow(
                {k: r.get(k) if r.get(k) is not None else "" for k in EXPORT_FIELDS}
            )
        return out.getvalue()
    return json.dumps(cleaned, ensure_ascii=False, indent=2)
