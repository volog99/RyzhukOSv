"""RYZHUK Failure Memory (T-018c2, RFC-009 SS3.7 + SS2 riga 7).

Copre SOLO le lacune che RFC-009 elenca per il modulo 7 "Failure Memory":
il catalogo `docs/errors-and-fixes/CATALOG.md` del sito (tabella manuale
Sintomo/Causa/Fix/Regressione) non ha `prevention`/`files`/`tests` come
campi propri ne' uno `status` esplicito, non ha API `/failures/*`, e non
c'e' una verifica automatica "cerca prima di correggere". Non tocca
Code Memory (RFC-006): resta la sorgente di verita' per `find_error_fix`
sui pezzi `piece.yml`; qui aggiungiamo solo il ponte richiesto (requisito
4) e, dove serve, i risultati del catalogo si aggiungono ai suoi.

Il Markdown resta la fonte di verita' testuale (RFC-006 SS3): questo
modulo legge e riscrive `CATALOG.md` per intero (tabella + sezione
"Dettagli"), mai a meta', con una scrittura atomica (file temporaneo +
`os.replace`, mai un file a meta' scritto se il processo si interrompe).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Sequence

from .contracts.common import ContractValidationError, utc_now
from .contracts.failure_memory import FailureEntry

TABLE_HEADER = "| ID | Sintomo | Causa | Fix | Regressione / riferimento |"
TABLE_SEP = "|---|---|---|---|---|"
DETAILS_HEADING = "## Dettagli (RFC-009 §3.7)"
DETAILS_INTRO = (
    "Sezioni Failure Memory (T-018c2): stato, prevenzione, file, test,"
    " memorie collegate, occorrenze. La tabella sopra resta la fonte"
    " primaria per sintomo/causa/fix (RFC-006 §3); qui solo i campi che la"
    " tabella non porta. Non modificare a mano lo stato: usare"
    " `PATCH /api/failures/{id}` o `POST /api/failures/{id}/occurrence`."
)
DEFAULT_PREAMBLE = (
    "# Catalogo errori e correzioni\n\n"
    "Prima di tentare una soluzione nuova si cerca qui. Ogni errore risolto"
    " che può ripetersi entra con il template"
    " `../templates/error-fix-template.md`."
)

_DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
_BACKTICK_RE = re.compile(r"`([^`]+)`")
_DETAIL_SECTION_RE = re.compile(r"^###\s+(ERR-\d{3,})\s*$", re.MULTILINE)
_FIELD_RE = re.compile(r"^-\s*([^:]+):\s*(.*)$")


def default_catalog_path() -> Path | None:
    """Nessuna euristica: come `code_memory.default_root`, solo la variabile
    d'ambiente `RYZHUK_OS_FAILURE_CATALOG_PATH` come ripiego (l'impostazione
    `failure_catalog_path` di `Store` ha sempre l'ultima parola)."""
    env = os.environ.get("RYZHUK_OS_FAILURE_CATALOG_PATH")
    return Path(env) if env else None


def _split_cells(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def _split_list(value: str) -> list[str]:
    if not value:
        return []
    return [p.strip() for p in value.split(",") if p.strip()]


def _mine_paths(text: str) -> tuple[list[str], list[str]]:
    """Euristica solo per la migrazione (requisito 1): dai riferimenti fra
    backtick della vecchia colonna Regressione, quelli con 'test'/'spec' nel
    nome vanno in `tests`, il resto (se ha un'estensione) in `files`. Non
    inventa nulla che non fosse gia' scritto nella riga."""
    files: list[str] = []
    tests: list[str] = []
    for token in _BACKTICK_RE.findall(text):
        tail = token.rsplit("/", 1)[-1]
        if "." not in tail:
            continue
        if "test" in token.lower() or "spec" in token.lower():
            tests.append(token)
        else:
            files.append(token)
    return files, tests


def _migrate_legacy_row(row: dict) -> dict:
    """Requisito 1: una voce senza sezione Dettagli migra deducendo lo stato
    (Fix presente e non segnato "(da fare)" -> solved, altrimenti open) senza
    perdere testo: la colonna Regressione originale diventa la prima (e per
    ora unica) voce di `related_memories`."""
    solution = row.get("solution", "")
    status = "open" if "(da fare)" in solution else "solved"
    related_text = row.get("related_text", "")
    date_match = _DATE_RE.search(related_text) or _DATE_RE.search(solution)
    seen = date_match.group(0) if date_match else ""
    files, tests = _mine_paths(related_text)
    return {
        "status": status,
        "prevention": "",
        "files": files,
        "tests": tests,
        "related_memories": [related_text] if related_text else [],
        "first_seen": seen,
        "last_seen": seen,
        "occurrences": 1,
    }


def _parse_detail_body(body: str) -> dict:
    data: dict = {"files": [], "tests": [], "related_memories": []}
    for raw in body.splitlines():
        m = _FIELD_RE.match(raw.strip())
        if not m:
            continue
        label = m.group(1).strip().lower()
        value = m.group(2).strip()
        if label == "stato":
            data["status"] = value or "open"
        elif label == "prevenzione":
            data["prevention"] = value
        elif label == "file":
            data["files"] = _split_list(value)
        elif label == "test":
            data["tests"] = _split_list(value)
        elif label == "memorie collegate":
            data["related_memories"] = _split_list(value)
        elif label == "prima osservazione":
            data["first_seen"] = "" if value in ("", "n/d") else value
        elif label == "ultima osservazione":
            data["last_seen"] = "" if value in ("", "n/d") else value
        elif label == "occorrenze":
            try:
                data["occurrences"] = int(value)
            except ValueError:
                data["occurrences"] = 1
    return data


def _parse_details(text: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    matches = list(_DETAIL_SECTION_RE.finditer(text))
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        out[m.group(1)] = _parse_detail_body(text[start:end])
    return out


def parse_catalog(text: str) -> tuple[str, list[FailureEntry]]:
    """Legge `CATALOG.md` (tabella + sezione Dettagli se c'e' gia'):
    `(preambolo, voci)`. Idempotente: `parse_catalog(render_catalog(*parse_catalog(t)))`
    da' le stesse voci (requisito 1, "senza perdere testo")."""
    lines = text.splitlines()
    header_idx = next(
        (
            i
            for i, line in enumerate(lines)
            if line.strip().lower().startswith("| id |")
        ),
        None,
    )
    if header_idx is None:
        return text.rstrip("\n"), []
    preamble = "\n".join(lines[:header_idx]).rstrip("\n")
    i = header_idx + 2  # salta intestazione + riga di separazione ---
    table_rows: dict[str, dict] = {}
    order: list[str] = []
    while i < len(lines) and lines[i].strip().startswith("|"):
        cells = _split_cells(lines[i])
        if len(cells) >= 5 and FailureEntry.ID_PATTERN.match(cells[0]):
            eid = cells[0]
            table_rows[eid] = {
                "symptoms": cells[1],
                "root_cause": cells[2],
                "solution": cells[3],
                "related_text": cells[4],
            }
            order.append(eid)
        i += 1
    details = _parse_details("\n".join(lines[i:]))
    entries: list[FailureEntry] = []
    for eid in order:
        row = table_rows[eid]
        detail = details.get(eid)
        if detail is None:
            detail = _migrate_legacy_row(row)
        entries.append(
            FailureEntry(
                id=eid,
                symptoms=row["symptoms"],
                root_cause=row["root_cause"],
                solution=row["solution"],
                prevention=detail.get("prevention", ""),
                files=tuple(detail.get("files", [])),
                tests=tuple(detail.get("tests", [])),
                related_memories=tuple(detail.get("related_memories", [])),
                status=detail.get("status", "open"),
                first_seen=detail.get("first_seen", ""),
                last_seen=detail.get("last_seen", ""),
                occurrences=int(detail.get("occurrences") or 1),
            )
        )
    return preamble, entries


def render_catalog(preamble: str, entries: list[FailureEntry]) -> str:
    lines = [preamble.rstrip("\n") or DEFAULT_PREAMBLE, "", TABLE_HEADER, TABLE_SEP]
    for e in entries:
        lines.append(
            f"| {e.id} | {e.symptoms} | {e.root_cause} | {e.solution} |"
            f" {'; '.join(e.related_memories)} |"
        )
    lines += ["", DETAILS_HEADING, "", DETAILS_INTRO, ""]
    for e in entries:
        lines.append(f"### {e.id}")
        lines.append("")
        lines.append(f"- Stato: {e.status}")
        lines.append(f"- Prevenzione: {e.prevention}")
        lines.append(f"- File: {', '.join(e.files)}")
        lines.append(f"- Test: {', '.join(e.tests)}")
        lines.append(f"- Memorie collegate: {', '.join(e.related_memories)}")
        lines.append(f"- Prima osservazione: {e.first_seen or 'n/d'}")
        lines.append(f"- Ultima osservazione: {e.last_seen or 'n/d'}")
        lines.append(f"- Occorrenze: {e.occurrences}")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


class FailureCatalog:
    """`CATALOG.md` come sorgente di verita': ogni lettura riparsa il file
    (e' piccolo, poche decine di voci: niente indice separato da tenere in
    sincronia, la stessa scelta di `code_memory` per `registry.md`), ogni
    scrittura e' l'intero file, atomica."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _read_raw(self) -> str:
        if not self.path.exists():
            return DEFAULT_PREAMBLE + "\n\n" + TABLE_HEADER + "\n" + TABLE_SEP + "\n"
        return self.path.read_text(encoding="utf-8")

    def load(self) -> list[FailureEntry]:
        _, entries = parse_catalog(self._read_raw())
        return entries

    def reindex(self) -> dict:
        """Rilegge il file: e' la stessa operazione di `load`, esposta col
        nome che il requisito 2 chiede ("entro un ciclo di reindex")."""
        entries = self.load()
        return {"indexed": len(entries)}

    def migrate(self) -> list[FailureEntry]:
        """Aggiunge la sezione Dettagli mancante, deducendo lo stato delle
        voci vecchie, e riscrive il file (idempotente: rilanciarla non
        cambia nulla se non c'e' testo legacy da migrare)."""
        preamble, entries = parse_catalog(self._read_raw())
        self._write(preamble or DEFAULT_PREAMBLE, entries)
        return entries

    def _write(self, preamble: str, entries: list[FailureEntry]) -> None:
        text = render_catalog(preamble, entries)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + f".tmp{os.getpid()}")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, self.path)  # requisito 3: scrittura atomica

    def _save(self, entries: list[FailureEntry]) -> None:
        preamble, _ = parse_catalog(self._read_raw())
        self._write(preamble or DEFAULT_PREAMBLE, entries)

    def get(self, entry_id: str) -> FailureEntry | None:
        for entry in self.load():
            if entry.id == entry_id:
                return entry
        return None

    def search(self, status: str = "", q: str = "") -> list[FailureEntry]:
        entries = self.load()
        if status:
            entries = [e for e in entries if e.status == status]
        q = (q or "").strip().lower()
        if q:

            def _hit(e: FailureEntry) -> bool:
                haystack = " ".join(
                    [e.id, e.symptoms, e.root_cause, e.solution, " ".join(e.files)]
                ).lower()
                return q in haystack

            entries = [e for e in entries if _hit(e)]
        return entries

    @staticmethod
    def _next_id(entries: list[FailureEntry]) -> str:
        nums = [
            int(e.id.split("-", 1)[1])
            for e in entries
            if e.id.split("-", 1)[1].isdigit()
        ]
        return f"ERR-{(max(nums) + 1) if nums else 1:03d}"

    def add(
        self,
        *,
        symptoms: str,
        root_cause: str = "",
        solution: str = "",
        prevention: str = "",
        files: Sequence[str] = (),
        tests: Sequence[str] = (),
        related_memories: Sequence[str] = (),
    ) -> FailureEntry:
        entries = self.load()
        now = utc_now()
        entry = FailureEntry(
            id=self._next_id(entries),
            symptoms=symptoms,
            root_cause=root_cause,
            solution=solution,
            prevention=prevention,
            files=tuple(files),
            tests=tuple(tests),
            related_memories=tuple(related_memories),
            status="open",
            first_seen=now,
            last_seen=now,
            occurrences=1,
        )
        entries.append(entry)
        self._save(entries)
        return entry

    def record_occurrence(self, entry_id: str) -> FailureEntry:
        entries = self.load()
        for i, e in enumerate(entries):
            if e.id != entry_id:
                continue
            new_status = "recurring" if e.status == "solved" else e.status
            updated = FailureEntry.from_dict(
                {
                    **e.to_dict(),
                    "status": new_status,
                    "lastSeen": utc_now(),
                    "occurrences": e.occurrences + 1,
                }
            )
            entries[i] = updated
            self._save(entries)
            return updated
        raise ValueError(f"voce sconosciuta: {entry_id}")

    def update(self, entry_id: str, patch: dict) -> FailureEntry:
        """Requisito 3: solo stato/soluzione/prevenzione/test. Una
        transizione di stato non ammessa (vedi `ALLOWED_TRANSITIONS`) solleva
        `ContractValidationError` invece di scrivere qualcosa di incoerente."""
        allowed = {"status", "solution", "prevention", "tests"}
        unknown = set(patch) - allowed
        if unknown:
            raise ContractValidationError(f"campi non modificabili da PATCH: {
                    sorted(unknown)}")
        entries = self.load()
        for i, e in enumerate(entries):
            if e.id != entry_id:
                continue
            data = e.to_dict()
            if "status" in patch and patch["status"] != e.status:
                if not e.can_transition_to(patch["status"]):
                    raise ContractValidationError(
                        f"transizione non ammessa: {e.status} -> {patch['status']}"
                    )
                data["status"] = patch["status"]
            if "solution" in patch:
                data["solution"] = str(patch["solution"])
            if "prevention" in patch:
                data["prevention"] = str(patch["prevention"])
            if "tests" in patch:
                data["tests"] = list(patch["tests"])
            data["lastSeen"] = utc_now()
            updated = FailureEntry.from_dict(data)
            entries[i] = updated
            self._save(entries)
            return updated
        raise ValueError(f"voce sconosciuta: {entry_id}")


def lookup_before_fix(
    catalog: FailureCatalog,
    symptom_text: str,
    files: Sequence[str] = (),
    code_memory=None,
) -> dict:
    """Requisito 4 — «cerca prima di correggere»: `07_RYZHUK_ASSISTANT_SPEC.md`
    §8 impone di cercare cause "prima nel catalogo errori" prima di proporre
    un fix. Punto di aggancio scelto: dove nasce una proposta di correzione
    in `selfedit.py`/`governor.py` (vedi nota nel modulo chiamante); questa
    funzione e' quello che va chiamato li', non indovina il punto da sola.
    Cerca nel catalogo (per testo e per file coinvolti) e, se le viene
    passato un `CodeMemory` (RFC-006), anche fra i pezzi `error_fix` gia'
    indicizzati — la proposta di fix porta entrambi come riferimenti."""
    entries = catalog.search(q=symptom_text)
    if files:
        wanted = set(files)
        seen_ids = {e.id for e in entries}
        for e in catalog.load():
            if e.id not in seen_ids and wanted & set(e.files):
                entries.append(e)
                seen_ids.add(e.id)
    catalog_matches = [e.to_dict() for e in entries[:5]]
    code_memory_matches: list[dict] = []
    if code_memory is not None:
        try:
            code_memory_matches = code_memory.find_error_fix(
                error_signature=symptom_text
            )
        except (
            Exception
        ):  # noqa: BLE001 - una ricerca in piu' non deve bloccare la proposta
            code_memory_matches = []
    return {
        "catalogMatches": catalog_matches,
        "codeMemoryMatches": code_memory_matches,
        "searchedBeforeFix": True,
    }
