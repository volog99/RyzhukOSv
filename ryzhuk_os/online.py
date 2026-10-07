"""Cercare e leggere il web, dentro il recinto di sempre.

Un agente che sa solo scrivere risponde a memoria: su domande che richiedono il
presente — un prezzo, una notizia, una documentazione aggiornata — inventa invece
di non sapere. Qui gli si danno due strumenti in piu': `cerca` (interroga un
motore di ricerca) e `apri` (scarica una pagina e ne estrae il testo). Niente
JavaScript, niente browser: quel che serve per la maggior parte delle domande.

Come tutto il resto, passa dal pannello: il potere si chiama `web` e di default
chiede il permesso. La ricerca ha bisogno di una chiave (Brave), che vive fra le
credenziali protette come le altre; se manca, lo si dice chiaramente invece di
fingere un risultato.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import httpx

from . import gate as gates

FENCE = re.compile(r"```(?:web|rete|ricerca|search)\s*\n(.*?)```", re.S)

MAX_PER_REPLY = 4  # operazioni eseguibili in una singola risposta
TIMEOUT = 20.0  # secondi concessi a una pagina o a una ricerca
OUTPUT_LIMIT = 4000  # caratteri riportati all'agente
FETCH_BYTES = 500_000  # byte scaricati al massimo da una pagina

BRAVE_URL = "https://api.search.brave.com/res/v1/web/search"
BRAVE_RESULTS = 8

SEARCH_ACTIONS = ("cerca", "search", "cerca_web", "ricerca")
OPEN_ACTIONS = ("apri", "open", "fetch", "leggi")

PROTOCOL = """Puoi cercare sul web e aprire pagine, dentro limiti che non decidi tu.

Per cercare o aprire una pagina, scrivi un blocco cosi':

```web
{{"azione": "cerca", "testo": "la domanda"}}
{{"azione": "apri", "url": "https://..."}}
```

L'esito ti viene riportato: leggilo prima di dire com'e' andata, e non dare per
fatto cio' che non hai letto. Al massimo {max} operazioni per risposta. La
ricerca usa una chiave configurata dall'operatore: se manca, te lo dice invece
di inventare risultati."""


class _Text(HTMLParser):
    """Riduce una pagina HTML a testo leggibile, ignorando script e stili."""

    _DROP = {"script", "style", "noscript", "svg", "head"}
    _BREAK = {
        "p",
        "br",
        "li",
        "tr",
        "div",
        "section",
        "article",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "blockquote",
    }

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in self._DROP:
            self._skip += 1
        elif tag in self._BREAK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._DROP and self._skip:
            self._skip -= 1
        elif tag in self._BREAK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)

    def text(self) -> str:
        return re.sub(r"[ \t\r\f\v]+", " ", "".join(self.parts))


def _plain(html: str) -> str:
    parser = _Text()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:  # noqa: BLE001 - una pagina strana non ferma il turno
        return ""
    lines = [re.sub(r"\s+", " ", line).strip() for line in parser.text().split("\n")]
    return "\n".join(line for line in lines if line)


def parse(text: str) -> list[dict]:
    """Le richieste web scritte in una risposta, una per riga, in ordine."""
    found = []
    for match in FENCE.finditer(text or ""):
        for line in match.group(1).strip().splitlines():
            line = line.strip().rstrip(",")
            if not line:
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(item, dict):
                continue
            action = (item.get("azione") or item.get("action") or "").strip().lower()
            has = (
                item.get("testo")
                or item.get("query")
                or item.get("q")
                or item.get("url")
                or item.get("indirizzo")
                or ""
            )
            if action and has:
                found.append(item)
    return found[:MAX_PER_REPLY]


def fetch(url: str) -> dict:
    """Scarica una pagina e ne restituisce il testo, senza eseguire niente."""
    url = (url or "").strip()
    if not url:
        return {"ok": False, "text": "manca l'indirizzo"}
    if not re.match(r"^https?://", url, re.IGNORECASE):
        return {"ok": False, "text": "solo indirizzi http e https"}
    try:
        response = httpx.get(
            url,
            headers={
                "User-Agent": "RyzhukOS/1.0 (strumento locale)",
                "Accept": "text/html,text/plain,*/*",
            },
            timeout=TIMEOUT,
            follow_redirects=True,
        )
        content_type = response.headers.get("Content-Type", "")
        data = response.content[: FETCH_BYTES + 1]
    except httpx.HTTPStatusError as error:
        return {"ok": False, "text": f"la pagina ha risposto HTTP {
                error.response.status_code}"}
    except httpx.HTTPError as error:
        return {"ok": False, "text": f"non raggiungibile: {error}"}
    except Exception as error:  # noqa: BLE001 - un errore strano non ferma il turno
        return {"ok": False, "text": f"non letta: {error}"}

    clipped = len(data) > FETCH_BYTES
    data = data[:FETCH_BYTES]
    charset = "utf-8"
    found = re.search(r"charset=([\w-]+)", content_type, re.IGNORECASE)
    if found:
        charset = found.group(1)
    try:
        text = data.decode(charset, "replace")
    except LookupError:
        text = data.decode("utf-8", "replace")
    body = _plain(text).strip() or "(nessun testo leggibile nella pagina)"
    if clipped:
        body += f"\n[...pagina troncata a {FETCH_BYTES} byte]"
    return {
        "ok": True,
        "text": body[:OUTPUT_LIMIT],
        "truncated": len(body) > OUTPUT_LIMIT,
    }


def search(query: str, key: str) -> dict:
    """Interroga Brave Search e restituisce titolo, estratto e indirizzo."""
    query = (query or "").strip()
    if not query:
        return {"ok": False, "text": "manca la domanda da cercare"}
    if not key:
        return {
            "ok": False,
            "text": "nessuna chiave di ricerca: aggiungi una credenziale"
            " di provider «brave» nel pannello",
        }
    try:
        response = httpx.get(
            BRAVE_URL,
            params={"q": query, "count": BRAVE_RESULTS},
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": key,
                "User-Agent": "RyzhukOS/1.0 (strumento locale)",
            },
            timeout=TIMEOUT,
        )
        payload = response.json()
    except httpx.HTTPStatusError as error:
        return {"ok": False, "text": f"la ricerca ha risposto HTTP {
                error.response.status_code}"}
    except httpx.HTTPError as error:
        return {"ok": False, "text": f"non raggiungibile: {error}"}
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "text": f"risposta illeggibile: {error}"}

    rows = []
    for item in ((payload or {}).get("web") or {}).get("results") or []:
        title = (item.get("title") or "").strip()
        snippet = " ".join((item.get("description") or "").split())
        url = item.get("url") or ""
        rows.append(f"- {title}\n  {snippet}\n  {url}")
    if not rows:
        return {"ok": True, "text": "nessun risultato", "truncated": False}
    body = "\n\n".join(rows)
    return {
        "ok": True,
        "text": body[:OUTPUT_LIMIT],
        "truncated": len(body) > OUTPUT_LIMIT,
    }


def execute(agent: dict, gate, store, rows: list[dict]) -> str:
    """Passa al vaglio, chiede il permesso e poi esegue. Un rifiuto e' un esito."""
    lines = []
    for row in rows:
        action = (row.get("azione") or row.get("action") or "").strip().lower()
        query = (row.get("testo") or row.get("query") or row.get("q") or "").strip()
        url = (row.get("url") or row.get("indirizzo") or "").strip()
        if action in SEARCH_ACTIONS:
            head, detail = "web/cerca", "ricerca: " + (query or "?")
            try:
                gate.check(agent, "web", detail)
            except gates.Denied as denied:
                lines.append(f"→ {head}\n[RIFIUTATO] {denied}")
                continue
            result = search(query, store.search_key("brave"))
            head = "→ " + head
        elif action in OPEN_ACTIONS:
            head, detail = "web/apri", "apre " + (url or "?")
            try:
                gate.check(agent, "web", detail)
            except gates.Denied as denied:
                lines.append(f"→ {head}\n[RIFIUTATO] {denied}")
                continue
            result = fetch(url)
            head = "→ " + head
        else:
            lines.append(f"→ web/?\n[RIFIUTATO] azione «{action or '?'}» sconosciuta")
            continue
        body = result["text"] or "(nessun risultato)"
        if result.get("truncated"):
            body += "\n[...risultato troncato]"
        state = "ok" if result["ok"] else "errore"
        lines.append(f"{head}\n[{state}] {body}")
    return "\n\n".join(lines)
