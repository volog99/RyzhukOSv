"""Context Builder: il contesto giusto per ogni task, con budget token esplicito
(RFC-009 §3.3, `docs/rfcs/RFC-009-intelligence-modules.md` nel repository
`ryzhukai.net`).

Unisce quattro fonti gia' esistenti — nessuna memoria parallela: il codice
(`code_index.search`), la conoscenza (`knowledge.context_for`), le skill
disponibili (`skills.list_skills`) e la memoria gerarchica
(`hierarchical_memory.recall`, solo sui livelli/ambiti che il chiamante passa
in input: questo modulo non decide da solo quali livelli leggere). Ogni fonte
e' iniettata come funzione pura tramite `ContextSources`, cosi' il modulo resta
testabile senza sqlite ne' indici veri e non dipende da `hub.py`/`store.py`.

Stimatore token dichiarato: caratteri/4, arrotondato per eccesso
(`_estimate_tokens`) — un'approssimazione nota per prosa/codice italiano o
inglese, non il conteggio esatto di un tokenizer, ma deterministica e
riproducibile, che e' cio' che serve per rispettare un budget.

Priorita' di taglio quando il materiale supera il budget (dalla piu' alta):
1. `system_context` (fisso, minuscolo: troncato solo se il budget e' piu'
   piccolo di lui, mai escluso del tutto)
2. `constraints` (dichiarati dal chiamante)
3. `task_context` (la domanda + gli estratti di conoscenza pertinenti)
4. `relevant_memories` (dalla memoria gerarchica)
5. `relevant_files` (dal code index)
6. `tool_set` (le skill disponibili)

Ogni elemento che non entra nel budget finisce in `excluded_context` con il
motivo; `system_context`/`task_context`, se troppo grandi anche da soli,
vengono troncati (mai esclusi del tutto) cosi' `used_estimate` non supera mai
`max`. I run vanno in un file SQLite proprio del modulo
(`data/context_builder.sqlite3`), separato da quello di `store.py`.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from .contracts.channel import Channel, PostState, visible_to

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "context_builder.sqlite3"

CHARS_PER_TOKEN = 4  # stimatore dichiarato: caratteri/4, arrotondato per eccesso

SYSTEM_CONTEXT = (
    "Ryzhuk OS Context Builder v1: rispetta i vincoli in `constraints`, usa solo"
    " gli strumenti elencati in `tool_set`, e considera `relevant_files`/"
    "`relevant_memories` gia' filtrati per pertinenza."
)


def _estimate_tokens(text: str) -> int:
    """Stima i token di un testo: caratteri/4 arrotondati per eccesso, 0 se vuoto."""
    text = text or ""
    if not text:
        return 0
    # ceil division senza importare math
    return -(-len(text) // CHARS_PER_TOKEN)


def _fit(text: str, budget_left: int) -> tuple[str, int, bool]:
    """Adatta un testo obbligatorio al budget residuo: (testo, token usati, troncato)."""
    text = text or ""
    cost = _estimate_tokens(text)
    if cost <= budget_left:
        return text, cost, False
    if budget_left <= 0:
        return "", 0, bool(text)
    max_chars = budget_left * CHARS_PER_TOKEN
    return text[:max_chars], budget_left, True


@dataclass(frozen=True)
class ContextSources:
    """Le quattro fonti gia' esistenti, iniettate come funzioni pure.

    `search_files(query, k)` rispecchia `code_index.CodeIndex.search`;
    `search_knowledge(query, k)` rispecchia `knowledge.Knowledge.context_for`;
    `recall_memories(level, scope_id, k)` rispecchia
    `hierarchical_memory.HierarchicalMemory.recall` (gia' filtrato dall'ACL
    dell'attore a monte, dal chiamante); `list_tools()` rispecchia i nomi da
    `skills.list_skills`.
    """

    search_files: Callable[[str, int], Sequence[dict]]
    search_knowledge: Callable[[str, int], str]
    recall_memories: Callable[[str, str, int], Sequence[dict]]
    list_tools: Callable[[], Sequence[str]]


@dataclass(frozen=True)
class BoardView:
    """I post di bacheca da cui scegliere, e chi leggera' il prompt (S12).

    `agent_id` riceve il prompt; `lead_id` e `squad_id` sono il suo capo-squadra
    e la sua squadra. `output_readers` sono gli agenti che vedranno cio' che
    l'agente produce (per esempio il capo-squadra che riassume un incarico): un
    post entra solo se lo possono vedere tutti, cosi' non esce per via indiretta.
    `shared_output` vale quando l'uscita finisce in un filo persistente della
    squadra (per esempio `room:<id>`): lo leggera' anche chi entra dopo, quindi
    entra solo la bacheca comune.
    """

    posts: Sequence
    agent_id: str
    lead_id: str
    squad_id: str
    output_readers: Sequence[str] = ()
    shared_output: bool = False


def board_block(view: BoardView) -> list[dict]:
    """L'unico filtro dei post di bacheca verso un prompt (tabella privacy, spec sez. 4).

    Deny-by-default: un post entra solo se `visible_to` dice si' per chi legge e
    per ogni `output_readers` (con `shared_output`, solo la bacheca comune). I post archiviati restano fuori, quelli fissati
    vengono prima. I post esclusi non lasciano traccia (ne' testo ne' conteggio).
    """
    if view is None:
        return []
    readers = [view.agent_id, *(view.output_readers or ())]
    pinned: list[dict] = []
    others: list[dict] = []
    for post in view.posts or ():
        if view.shared_output and post.channel is not Channel.COMMON:
            continue
        if not all(
            visible_to(post, reader, view.lead_id, squad_id=view.squad_id) for reader in readers
        ):
            continue
        if post.state is PostState.ARCHIVED:
            continue
        item = {
            "channel": post.channel.value,
            "kind": post.kind,
            "author": post.author_id,
            "text": post.text,
        }
        (pinned if post.state is PostState.PINNED else others).append(item)
    return pinned + others


def build_context(
    query: str,
    sources: ContextSources,
    *,
    memory_scopes: Sequence[tuple[str, str]] = (),
    constraints: Sequence[str] = (),
    token_budget_max: int = 4000,
    k_files: int = 5,
    k_memories: int = 10,
    board: BoardView | None = None,
) -> dict:
    """Costruisce il contesto unendo le 4 fonti, rispettando il budget token.

    Deterministico a parita' di stato: le fonti sono interrogate nello stesso
    ordine con gli stessi parametri e i risultati non vengono rimescolati, solo
    eventualmente tagliati in coda per priorita' quando il budget non basta.

    Con `board`, i post visibili (solo da `board_block`) vanno nella chiave
    `board`, dopo il task e prima delle memorie; senza, il risultato resta come prima.
    """
    query = (query or "").strip()
    used = 0
    excluded: list[dict] = []

    # 1. system_context: fisso, sempre presente (troncato solo se necessario)
    system_context, cost, truncated = _fit(SYSTEM_CONTEXT, token_budget_max - used)
    used += cost
    if truncated:
        excluded.append(
            {
                "item": "system_context (coda)",
                "reason": "budget token esaurito (priorita' system_context)",
            }
        )

    # 2. constraints: dichiarati dal chiamante, inclusi nell'ordine dato
    included_constraints: list[str] = []
    for item in constraints:
        item_cost = _estimate_tokens(item)
        if used + item_cost > token_budget_max:
            excluded.append(
                {
                    "item": f"constraint: {item}",
                    "reason": "budget token esaurito (priorita' constraints)",
                }
            )
            continue
        included_constraints.append(item)
        used += item_cost

    # 3. task_context: la domanda, poi gli estratti di conoscenza pertinenti
    base_task = f"Task: {query}" if query else "Task: (nessuna domanda)"
    task_context, cost, truncated = _fit(base_task, token_budget_max - used)
    used += cost
    if truncated:
        excluded.append(
            {
                "item": "task_context (domanda)",
                "reason": "budget token esaurito (priorita' task_context)",
            }
        )
    knowledge_block = sources.search_knowledge(query, k_files) if query else ""
    if knowledge_block:
        block_cost = _estimate_tokens(knowledge_block)
        if used + block_cost > token_budget_max:
            excluded.append(
                {
                    "item": "conoscenza: estratti documenti pertinenti",
                    "reason": "budget token esaurito (priorita' task_context/conoscenza)",
                }
            )
        else:
            task_context = task_context + "\n\n" + knowledge_block
            used += block_cost

    # 3b. bacheca: solo i post che il filtro lascia passare (mai il testo negli esclusi)
    board_items: list[dict] = []
    if board is not None:
        for index, entry in enumerate(board_block(board), start=1):
            item_cost = _estimate_tokens(json.dumps(entry, sort_keys=True))
            if used + item_cost > token_budget_max:
                excluded.append(
                    {
                        "item": f"bacheca: post {index} ({entry['channel']})",
                        "reason": "budget token esaurito (priorita' bacheca)",
                    }
                )
                continue
            board_items.append(entry)
            used += item_cost

    # 4. relevant_memories: solo sui livelli/ambiti passati in input
    relevant_memories: list[dict] = []
    for level, scope_id in memory_scopes:
        for row in sources.recall_memories(level, scope_id, k_memories):
            item_cost = _estimate_tokens(json.dumps(row, sort_keys=True))
            label = f"memoria {level}/{scope_id}:{row.get('id', '?')}"
            if used + item_cost > token_budget_max:
                excluded.append(
                    {
                        "item": label,
                        "reason": "budget token esaurito (priorita' relevant_memories)",
                    }
                )
                continue
            relevant_memories.append(row)
            used += item_cost

    # 5. relevant_files: dal code index
    relevant_files: list[dict] = []
    if query:
        for hit in sources.search_files(query, k_files):
            item_cost = _estimate_tokens(json.dumps(hit, sort_keys=True))
            label = f"file {hit.get('path', '?')}:{hit.get('line', '?')}"
            if used + item_cost > token_budget_max:
                excluded.append(
                    {
                        "item": label,
                        "reason": "budget token esaurito (priorita' relevant_files)",
                    }
                )
                continue
            relevant_files.append(hit)
            used += item_cost

    # 6. tool_set: le skill disponibili, ultima priorita'
    tool_set: list[str] = []
    for name in sources.list_tools():
        item_cost = _estimate_tokens(name)
        if used + item_cost > token_budget_max:
            excluded.append(
                {
                    "item": f"tool: {name}",
                    "reason": "budget token esaurito (priorita' tool_set)",
                }
            )
            continue
        tool_set.append(name)
        used += item_cost

    result = {
        "system_context": system_context,
        "task_context": task_context,
        "relevant_files": relevant_files,
        "relevant_memories": relevant_memories,
        "tool_set": tool_set,
        "constraints": included_constraints,
        "excluded_context": excluded,
        "token_budget": {"max": token_budget_max, "used_estimate": used},
    }
    if board is not None:
        result["board"] = board_items
    return result


def _connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE IF NOT EXISTS context_runs ("
        " id TEXT PRIMARY KEY, query TEXT NOT NULL, created_at REAL NOT NULL,"
        " result_json TEXT NOT NULL)"
    )
    conn.commit()
    return conn


def save_run(query: str, result: dict, db_path: Path | None = None) -> dict:
    """Salva un context build gia' calcolato e ritorna il risultato con l'id assegnato."""
    conn = _connect(db_path)
    try:
        run_id = uuid.uuid4().hex[:12]
        payload = dict(result)
        payload["id"] = run_id
        conn.execute(
            "INSERT INTO context_runs (id, query, created_at, result_json) VALUES (?, ?, ?, ?)",
            (run_id, query, time.time(), json.dumps(payload)),
        )
        conn.commit()
        return payload
    finally:
        conn.close()


def get_run(run_id: str, db_path: Path | None = None) -> dict | None:
    """Il run salvato con questo id, o `None` se non esiste."""
    conn = _connect(db_path)
    try:
        row = conn.execute(
            "SELECT result_json FROM context_runs WHERE id = ?", (run_id,)
        ).fetchone()
        return json.loads(row["result_json"]) if row is not None else None
    finally:
        conn.close()
