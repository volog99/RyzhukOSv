"""La conoscenza condivisa: documenti che gli agenti consultano mentre lavorano.

Un documento entra, viene spezzato in pezzi sovrapposti, e quando un agente
lavora puo' ripescare i pezzi che c'entrano con cio' che sta facendo. La ricerca
e' ibrida: le parole in comune contano, ma conta anche il significato, perche'
ogni pezzo porta un vettore (embedding) calcolato qui, senza rete ne' chiavi.
Chi vuole un modello vero puo' agganciarlo con `embeddings.set_embedder`.

I documenti vivono nello stesso file SQLite di tutto il resto, con il loro
registro: chi ha aggiunto cosa resta scritto come per ogni altra azione.
"""

from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
import uuid

from . import embeddings

CHUNK_CHARS = 600  # un pezzo: abbastanza contesto, non troppo rumore
OVERLAP = 80  # le parole sul confine non si perdono
MAX_CHUNKS = 2000  # un documento non puo' riempire il database
SIMILARITY_FLOOR = 0.05  # sotto questa somiglianza, un vettore non c'entra


def _chunks(text: str) -> list[str]:
    """Spezza il testo in pezzi sovrapposti, saltando quelli vuoti."""
    text = (text or "").replace("\r\n", "\n").strip()
    if not text:
        return []
    parts: list[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + CHUNK_CHARS, n)
        piece = text[start:end].strip()
        if piece:
            parts.append(piece)
        if end >= n:
            break
        start = end - OVERLAP
    return parts


def _words(text: str) -> set[str]:
    """Le parole che contano: minuscole, niente punteggiatura, almeno 3 lettere."""
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}


class Knowledge:
    """Documenti e pezzi, sopra lo stesso file SQLite di tutto il resto."""

    def __init__(self, db: sqlite3.Connection, lock, embed=None) -> None:
        self._db = db
        self._lock: threading.RLock = lock
        self.embed = embed if embed is not None else embeddings.embed
        with self._lock:
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS chunk_embeddings ("
                " chunk_id TEXT PRIMARY KEY, embedding TEXT NOT NULL)"
            )

    def _embedding(self, text: str) -> list[float] | None:
        if self.embed is None or not (text or "").strip():
            return None
        try:
            vector = self.embed(text)
        except Exception:  # noqa: BLE001 - un vettore non blocca niente
            return None
        return vector if vector else None

    def ingest(self, title: str, text: str, url: str = "") -> dict:
        """Aggiunge un documento, lo spezza e ne calcola i vettori.

        `url` e' la fonte da cui e' arrivato, se c'e': resta scritta con il
        documento e torna nelle citazioni, cosi' una risposta puo' dire da dove
        viene senza che l'agente debba ricordarselo.
        """
        chunks = _chunks(text)[:MAX_CHUNKS]
        doc_id = uuid.uuid4().hex[:12]
        title = (title or "").strip()[:200] or "senza titolo"
        url = (url or "").strip()
        stored: list[tuple[str, str]] = []
        with self._lock:
            self._db.execute(
                "INSERT INTO documents (id, title, url, created_at) VALUES (?, ?, ?, ?)",
                (doc_id, title, url, time.time()),
            )
            for position, chunk in enumerate(chunks):
                chunk_id = uuid.uuid4().hex[:12]
                stored.append((chunk_id, chunk))
                self._db.execute(
                    "INSERT INTO chunks (id, doc_id, text, position) VALUES (?, ?, ?, ?)",
                    (chunk_id, doc_id, chunk, position),
                )
            self._db.commit()
        # I vettori fuori dal lock: una chiamata di rete non deve bloccare chi
        # scrive. Qui e' locale, ma il patto con un modello vero resta lo
        # stesso.
        for chunk_id, chunk in stored:
            vector = self._embedding(chunk)
            if vector is not None:
                with self._lock:
                    self._db.execute(
                        "INSERT OR REPLACE INTO chunk_embeddings (chunk_id, embedding)"
                        " VALUES (?, ?)",
                        (chunk_id, json.dumps(vector)),
                    )
                    self._db.commit()
        return {"id": doc_id, "title": title, "url": url, "chunks": len(chunks)}

    def ingest_url(self, url: str, title: str = "") -> dict:
        """Scarica una pagina, ne estrae il testo e lo indicizza.

        Il titolo, se non lo dai tu, e' l'indirizzo stesso: almeno la fonte
        resta sempre scritta, e la risposta potra' citarla.
        """
        url = (url or "").strip()
        if not url:
            raise ValueError("url mancante")
        from . import parsers

        text = parsers.fetch_text(url)
        if not text.strip():
            raise ValueError(f"niente testo da {url}")
        return self.ingest((title or url).strip(), text, url=url)

    def documents(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT d.id, d.title, d.url, d.created_at, COUNT(c.id) AS chunks"
                " FROM documents d LEFT JOIN chunks c ON c.doc_id = d.id"
                " GROUP BY d.id ORDER BY d.created_at DESC"
            ).fetchall()
        return [
            {
                "id": r["id"],
                "title": r["title"],
                "url": r["url"],
                "createdAt": r["created_at"],
                "chunks": r["chunks"],
            }
            for r in rows
        ]

    def delete(self, doc_id: str) -> bool:
        with self._lock:
            self._db.execute(
                "DELETE FROM chunk_embeddings WHERE chunk_id IN"
                " (SELECT id FROM chunks WHERE doc_id = ?)",
                (doc_id,),
            )
            cur = self._db.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
            self._db.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))
            self._db.commit()
        return cur.rowcount > 0

    def _chunk_rows(self) -> list[dict]:
        with self._lock:
            return self._db.execute(
                "SELECT c.id, c.text, d.title, d.url FROM chunks c"
                " JOIN documents d ON d.id = c.doc_id"
            ).fetchall()

    def reindex(self) -> dict:
        """Ricalcola i vettori di tutti i pezzi con l'embedder attuale.

        Operazione esplicita del proprietario (T-042, requisito 4): cambiare
        embedder (`embeddings.set_embedder`/`configure`) non tocca da solo i
        vettori gia' salvati, altrimenti ogni ricerca durante il cambio
        pagherebbe il costo di un modello nuovo senza che nessuno l'abbia
        chiesto. Si chiama solo qui, mai in automatico.
        """
        rows = self._chunk_rows()
        reindexed = 0
        for row in rows:
            vector = self._embedding(row["text"])
            if vector is None:
                continue
            with self._lock:
                self._db.execute(
                    "INSERT OR REPLACE INTO chunk_embeddings (chunk_id, embedding) VALUES (?, ?)",
                    (row["id"], json.dumps(vector)),
                )
                self._db.commit()
            reindexed += 1
        return {"chunks": len(rows), "reindexed": reindexed}

    def _keyword(self, query: str, k: int) -> list[dict]:
        """I pezzi con le parole della domanda in comune, i migliori per primi."""
        wanted = _words(query)
        if not wanted:
            return []
        scored = []
        for row in self._chunk_rows():
            score = len(wanted & _words(row["text"]))
            if score:
                scored.append((score, row))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            {
                "id": row["id"],
                "source": row["title"],
                "url": row["url"],
                "text": row["text"],
                "score": score,
                "method": "parole",
            }
            for score, row in scored[:k]
        ]

    def _semantic(self, query: str, k: int) -> list[dict]:
        """I pezzi vicini per significato, per coseno dei vettori."""
        vector = self._embedding(query)
        if vector is None:
            return []
        with self._lock:
            rows = self._db.execute(
                "SELECT c.id, c.text, d.title, d.url, e.embedding FROM chunks c"
                " JOIN documents d ON d.id = c.doc_id"
                " JOIN chunk_embeddings e ON e.chunk_id = c.id"
            ).fetchall()
        scored = []
        for row in rows:
            try:
                other = json.loads(row["embedding"])
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(other, list):
                continue
            similarity = embeddings.cosine(vector, other)
            if similarity > SIMILARITY_FLOOR:
                scored.append((similarity, row))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            {
                "id": row["id"],
                "source": row["title"],
                "url": row["url"],
                "text": row["text"],
                "score": round(similarity, 4),
                "method": "vettore",
            }
            for similarity, row in scored[:k]
        ]

    def search(self, query: str, k: int = 5, mode: str = "ibrida") -> list[dict]:
        """I pezzi piu' pertinenti, per parole, per vettore, o per tutti e due."""
        if mode == "parole":
            return self._keyword(query, k)
        if mode == "vettore":
            return self._semantic(query, k)
        return self._hybrid(query, k)

    def _hybrid(self, query: str, k: int) -> list[dict]:
        """Parole e vettore insieme: ciascuno conta meta' del punteggio finale."""
        by_word = self._keyword(query, 20)
        by_vector = self._semantic(query, 20)
        word_max = max((h["score"] for h in by_word), default=0)
        vector_max = max((h["score"] for h in by_vector), default=0)
        merged: dict[str, dict] = {}
        for hit in by_word:
            merged[hit["id"]] = {
                **hit,
                "score": (hit["score"] / word_max) if word_max else 0,
            }
        for hit in by_vector:
            norm = (hit["score"] / vector_max) if vector_max else 0
            entry = merged.get(hit["id"])
            if entry:
                entry["score"] += norm
                entry["method"] = "ibrida"
            else:
                merged[hit["id"]] = {**hit, "score": norm}
        ranked = sorted(merged.values(), key=lambda h: -h["score"])
        return [dict(h, score=round(h["score"], 4)) for h in ranked[:k]]

    def rerank(self, query: str, hits: list[dict], k: int = 5) -> list[dict]:
        """Riordina con un segnale piu' fine: copertura e frequenza, non solo presenza.

        Il primo giro allarga (parole + vettore); questo secondo giro conta quante
        parole della domanda compaiono in ogni pezzo e quante volte.
        """
        wanted = _words(query)
        if not wanted:
            return hits[:k]

        def fine(hit: dict) -> float:
            chunk_words = re.findall(r"[a-z0-9]+", (hit.get("text") or "").lower())
            coverage = sum(1 for w in wanted if w in set(chunk_words)) / len(wanted)
            frequency = sum(chunk_words.count(w) for w in wanted) / max(
                len(chunk_words), 1
            )
            return coverage + frequency

        return sorted(hits, key=fine, reverse=True)[:k]

    def context_for(self, query: str, k: int = 5) -> str:
        """Il blocco da aggiungere al prompt, o stringa vuota se non c'e' nulla."""
        candidates = self.search(query, max(k * 3, 10))
        hits = self.rerank(query, candidates, k)
        if not hits:
            return ""
        lines = ["CONOSCENZA (estratti dai documenti, in ordine di rilevanza):"]
        for hit in hits:
            source = hit["source"]
            if hit.get("url"):
                source += f" — {hit['url']}"
            lines.append(f"- [{source}] {hit['text'][:400]}")
        return "\n".join(lines)

    def full_context(self) -> str:
        """Tutto il sapere, senza filtri: per quando la base e' piccola e vuoi
        che l'agente veda ogni riga invece di una scelta."""
        with self._lock:
            rows = self._db.execute(
                "SELECT c.text, d.title, d.url FROM chunks c"
                " JOIN documents d ON d.id = c.doc_id"
                " ORDER BY d.created_at, c.position"
            ).fetchall()
        if not rows:
            return ""
        lines = ["CONOSCENZA (tutti i documenti, per intero):"]
        for row in rows:
            source = row["title"]
            if row["url"]:
                source += f" — {row['url']}"
            lines.append(f"- [{source}] {row['text'][:400]}")
        return "\n".join(lines)
