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

from . import cost_governor, egress, providers
from . import files as project_files

MAX_SUGGESTIONS = 4
FIM_MAX_TOKENS = 64
MAX_CORPUS = 200_000  # caratteri di progetto letti per il modello locale
CONTEXT = 1200  # caratteri di suffisso mandati al FIM
TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+|\S")

# I token FIM documentati da DeepSeek: inizio, buco (il pezzo da riempire)
# e fine.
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
            try:
                data = project_files.read_for_model(root, entry["path"])
            except project_files.Reserved:
                continue
            if data.get("binary") or not data.get("text"):
                continue
            parts.append(data["text"])
            if sum(len(p) for p in parts) >= MAX_CORPUS:
                break
    except project_files.FileError:
        pass
    return "\n".join(parts)


def local_suggestions(root: Path, text: str, cursor: int, k: int = MAX_SUGGESTIONS) -> list[str]:
    """Le continuazioni dal trigramma, costruito su progetto + file aperto."""
    before = (text or "")[:cursor]
    model = Trigram()
    model.feed(_corpus(root))
    model.feed(text or "")
    return model.suggest(before, k)


def fim_request(credential: dict, prompt: str) -> cost_governor.GovernorRequest:
    """La domanda per la porta dei costi di un completamento FIM (S02).

    Un modello senza prezzo in listino passa come ogni altro dalla porta: vale
    la stima pessimistica, che entra nella spesa del mese, e se il tetto non
    la permette il FIM non parte e resta il trigramma.
    """
    provider = str(credential.get("provider") or "deepseek").strip()
    model = str(credential.get("model") or FIM_MODEL).strip()
    return cost_governor.GovernorRequest(
        provider=provider,
        model=model,
        estimated_tokens_in=max(1, len(prompt) // 3),
        estimated_tokens_out=FIM_MAX_TOKENS,
        base_url=str(credential.get("baseUrl") or ""),
    )


def fim_suggestions(
    credential: dict, secret: str, prefix: str, suffix: str, *, store
) -> str | None:
    """Il completamento FIM di DeepSeek, o None se non riesce per qualunque motivo.

    La chiamata passa dalla porta dei costi (S02): riserva prima, saldo dopo
    con i token dichiarati dal servizio. Un rifiuto solleva
    `cost_governor.CostDenied`, che `complete` trasforma nel trigramma.
    """
    import httpx

    base = (credential.get("baseUrl") or providers.DEFAULT_BASE.get("deepseek", "")).rstrip("/")
    if not base or not secret:
        return None
    # Criterio 28: prima e dopo il cursore escono filtrati; l'Authorization e' del servizio.
    prefix = egress.outbound(prefix, "fim")
    suffix = egress.outbound(suffix, "fim")
    prompt = f"{FIM_BEGIN}{prefix}{FIM_HOLE}{suffix}{FIM_END}"
    request = fim_request(credential, prompt)
    payload = {
        "model": request.model,
        "prompt": prompt,
        "max_tokens": FIM_MAX_TOKENS,
        "temperature": 0.2,
        "stop": [FIM_END, "```", "\n\n\n"],
    }
    with cost_governor.Metered(store, request, purpose="completamento") as meter:
        response = httpx.post(
            base + "/beta/completions",
            json=payload,
            headers={"Authorization": "Bearer " + secret},
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}
        meter.usage = {
            "tokensIn": int(usage.get("prompt_tokens") or 0),
            "tokensOut": int(usage.get("completion_tokens") or 0),
        }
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


def complete(
    store, root: Path, text: str, cursor: int, k: int = MAX_SUGGESTIONS, path: str = ""
) -> list[str]:
    """Le continuazioni per il cursore: FIM se c'e' una chiave, trigramma sempre.

    Spec progetti 7.4: il testo di un file riservato (`path`) non va al FIM.
    """
    if path and project_files.reserved(root, path):
        return local_suggestions(root, text, cursor, k)
    pair = _fim_credential(store)
    if pair is not None:
        cred, secret = pair
        try:
            middle = fim_suggestions(
                cred,
                secret,
                (text or "")[:cursor],
                (text or "")[cursor:][:CONTEXT],
                store=store,
            )
            if middle:
                return [middle]
        except Exception:  # noqa: BLE001 - il FIM e' un di piu', mai un muro
            pass
    return local_suggestions(root, text, cursor, k)
