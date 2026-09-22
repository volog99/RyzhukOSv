"""Il completamento del codice nell'editor.

Due binari: un modello locale a trigrammi costruito dai file del progetto,
sempre disponibile e senza rete; e — se c'e' una chiave DeepSeek — il
completamento FIM vero, che riempie la riga come farebbe un copilota. Il
secondo e' un di piu': se manca la chiave o la rete non risponde, si resta
sul trigramma, che non lascia mai l'editor muto.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from pathlib import Path

from . import files as project_files
from . import providers

MAX_SUGGESTIONS = 4
MAX_CORPUS = 200_000       # caratteri di progetto letti per il modello locale
CONTEXT = 1200             # caratteri di suffisso mandati al FIM
TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|\S")

# I token FIM documentati da DeepSeek: inizio, buco (il pezzo da riempire) e fine.
FIM_BEGIN = "<｜fim▁begin｜>"
FIM_HOLE = "<｜fim▁hole｜>"
FIM_END = "<｜fim▁end｜>"
FIM_MODEL = "deepseek-chat"


def tokenize(text: str) -> list[str]:
    """Le parole, i numeri e la punteggiatura, nell'ordine in cui stanno."""
    return TOKEN_RE.findall(text or "")


class Trigram:
    """Un modello a trigrammi: dati due token, i successivi piu' probabili."""

    def __init__(self) -> None:
        self._next: dict[tuple[str, str], Counter] = defaultdict(Counter)

    def feed(self, text: str) -> None:
        tokens = tokenize(text)
        for a, b, c in zip(tokens, tokens[1:], tokens[2:]):
            self._next[(a, b)][c] += 1

    def suggest(self, before: str, k: int = MAX_SUGGESTIONS) -> list[str]:
        """I token piu' probabili dopo gli ultimi due di `before`."""
        tokens = tokenize(before)
        if not tokens:
            return []
        counts = self._next.get((tokens[-2], tokens[-1])) if len(tokens) >= 2 else None
        if not counts:
            counts = Counter()
            for (_, b), counter in self._next.items():
                if b == tokens[-1]:
                    counts.update(counter)
        return [word for word, _ in counts.most_common(k)]


def _corpus(root: Path) -> str:
    """I file del progetto, fino a un tetto, come un solo blocco di testo."""
    parts: list[str] = []
    try:
        for entry in project_files.tree(root):
            if entry.get("dir"):
                continue
            data = project_files.read(root, entry["path"])
            if data.get("binary") or not data.get("text"):
                continue
            parts.append(data["text"])
            if sum(len(p) for p in parts) >= MAX_CORPUS:
                break
    except project_files.FileError:
        pass
    return "\n".join(parts)


def local_suggestions(root: Path, text: str, cursor: int,
                      k: int = MAX_SUGGESTIONS) -> list[str]:
    """Le continuazioni dal trigramma, costruito su progetto + file aperto."""
    before = (text or "")[:cursor]
    model = Trigram()
    model.feed(_corpus(root))
    model.feed(text or "")
    return model.suggest(before, k)


def fim_suggestions(credential: dict, secret: str, prefix: str, suffix: str) -> str | None:
    """Il completamento FIM di DeepSeek, o None se non riesce per qualunque motivo."""
    import httpx
    base = (credential.get("baseUrl") or providers.DEFAULT_BASE.get("deepseek", "")).rstrip("/")
    if not base or not secret:
        return None
    prompt = f"{FIM_BEGIN}{prefix}{FIM_HOLE}{suffix}{FIM_END}"
    payload = {
        "model": credential.get("model") or FIM_MODEL,
        "prompt": prompt,
        "max_tokens": 64,
        "temperature": 0.2,
        "stop": [FIM_END, "```", "\n\n\n"],
    }
    response = httpx.post(base + "/beta/completions", json=payload,
                          headers={"Authorization": "Bearer " + secret}, timeout=20)
    response.raise_for_status()
    data = response.json()
    choices = data.get("choices") or [{}]
    return (choices[0].get("text") or "").strip() or None


def _fim_credential(store) -> tuple[dict, str] | None:
    """La prima chiave DeepSeek (o compatibile OpenAI con baseUrl), col suo segreto."""
    for cred in store.credentials():
        if cred.get("provider") == "deepseek" or cred.get("baseUrl"):
            secret = store.credential_secret(cred["id"])
            if secret:
                return cred, secret
    return None


def complete(store, root: Path, text: str, cursor: int,
             k: int = MAX_SUGGESTIONS) -> list[str]:
    """Le continuazioni per il cursore: FIM se c'e' una chiave, trigramma sempre."""
    pair = _fim_credential(store)
    if pair is not None:
        cred, secret = pair
        try:
            middle = fim_suggestions(cred, secret, (text or "")[:cursor],
                                     (text or "")[cursor:][:CONTEXT])
            if middle:
                return [middle]
        except Exception:            # noqa: BLE001 - il FIM e' un di piu', mai un muro
            pass
    return local_suggestions(root, text, cursor, k)
