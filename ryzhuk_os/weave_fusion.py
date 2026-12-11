"""Semantic Fusion, livelli 1 e 2 (SPEC 005 §1-3, §10, §11; tappa S09).

Date due proposte A e B nate dalla stessa base, dice se si possono unire e in
che modo, in modo prudente e deterministico:

- livello 1 (testo): le modifiche a righe distinte di un file di testo semplice
  (`.md`, `.txt`, `.rst`) si uniscono se non si toccano;
- livello 2 (struttura): per i file con un parser (Python con `ast`;
  JavaScript, TypeScript e TSX con Tree-sitter, vedi `weave_fusion_symbols.py`)
  ogni modifica e' legata ai simboli che tocca. Simboli diversi e righe lontane
  danno un candidato; lo stesso simbolo da' un ticket di risoluzione e nessun
  candidato (il mediatore e i gate sono S10a); un file senza parser va in serie.

Non e' mai «fusione garantita»: il candidato nasce solo da modifiche disgiunte
e deve rileggersi con il parser. Le dipendenze (livello 3) sono in
`weave_fusion_deps.py`; intenti (4) in `weave_fusion_intent.py`, prove (5) in
`weave_fusion_gates.py`.

Idea da Ataraxy-Labs/weave `crates/weave-core/src/merge.rs` (unione a livello
di entita' invece che di righe), riscritta per Python senza copiare codice.
Weave resta un programma esterno (`weave_bridge.py`, sola lettura): qui non
si chiama, perche' non ha un comando di unione senza scrittura.
"""

from __future__ import annotations

import difflib
import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePosixPath

from .weave_fusion_symbols import Symbol, blank_comments, language_of, parse_symbols


class ConflictClass(str, Enum):
    """Le classi di SPEC 005 §2. I livelli 1-2 ne producono cinque."""

    NO_OVERLAP = "NO_OVERLAP"
    TEXT_OVERLAP = "TEXT_OVERLAP"
    SYMBOL_OVERLAP = "SYMBOL_OVERLAP"
    INTERFACE_DRIFT = "INTERFACE_DRIFT"
    INVARIANT_CONFLICT = "INVARIANT_CONFLICT"
    SCHEMA_CONFLICT = "SCHEMA_CONFLICT"
    POLICY_CONFLICT = "POLICY_CONFLICT"
    BINARY_UNMERGEABLE = "BINARY_UNMERGEABLE"
    UNKNOWN_PARSER = "UNKNOWN_PARSER"
    STALE_PROOF = "STALE_PROOF"


class Outcome(str, Enum):
    AUTO_CANDIDATE = "AUTO_CANDIDATE"  # c'e' un candidato, da provare con i gate
    HOLD = "HOLD"  # niente candidato: ticket di risoluzione
    SERIAL = "SERIAL"  # nessun parser: una proposta dopo l'altra
    REJECTED = "REJECTED"  # patch fuori dai percorsi dichiarati


PLAIN_TEXT_SUFFIXES = (".md", ".txt", ".rst")


def _hash(data: bytes | None) -> str:
    return hashlib.sha256(data).hexdigest() if data is not None else ""


@dataclass(frozen=True)
class FusionProposal:
    """Una proposta: i soli file che cambia (None = file cancellato) e dove puo' scrivere."""

    name: str
    files: Mapping[str, bytes | None]
    declared_paths: tuple[str, ...]


@dataclass(frozen=True)
class ResolutionTicket:
    ticket_id: str
    path: str
    conflict_class: ConflictClass
    symbols: tuple[str, ...]
    base_hash: str
    a_hash: str
    b_hash: str
    reason: str

    def to_dict(self) -> dict:
        return {
            "ticket_id": self.ticket_id,
            "path": self.path,
            "conflict_class": self.conflict_class.value,
            "symbols": list(self.symbols),
            "base_hash": self.base_hash,
            "a_hash": self.a_hash,
            "b_hash": self.b_hash,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class FileFusion:
    path: str
    conflict_class: ConflictClass
    outcome: Outcome
    level: int  # 0 = una sola proposta tocca il file, 1 = testo, 2 = struttura
    reason: str
    candidate: bytes | None = None
    deleted: bool = False
    candidate_hash: str = ""
    symbols_a: tuple[str, ...] = ()
    symbols_b: tuple[str, ...] = ()
    shared_symbols: tuple[str, ...] = ()
    ticket: ResolutionTicket | None = None

    def to_dict(self) -> dict:
        return {
            "path": self.path,
            "conflict_class": self.conflict_class.value,
            "outcome": self.outcome.value,
            "level": self.level,
            "reason": self.reason,
            "deleted": self.deleted,
            "candidate_hash": self.candidate_hash,
            "symbols_a": list(self.symbols_a),
            "symbols_b": list(self.symbols_b),
            "shared_symbols": list(self.shared_symbols),
            "ticket": self.ticket.to_dict() if self.ticket else None,
        }


@dataclass(frozen=True)
class FusionReport:
    outcome: Outcome
    files: tuple[FileFusion, ...] = ()
    rejected_paths: tuple[str, ...] = ()
    reason: str = ""
    tickets: tuple[ResolutionTicket, ...] = field(default=(), compare=False)

    def to_dict(self) -> dict:
        return {
            "outcome": self.outcome.value,
            "reason": self.reason,
            "rejected_paths": list(self.rejected_paths),
            "files": [item.to_dict() for item in self.files],
        }


def path_is_declared(path: str, declared: tuple[str, ...]) -> bool:
    """Vero se `path` sta sotto un percorso dichiarato (file esatto o cartella).

    Maiuscole e minuscole contano (revisione #33): `SRC/x` non e' sotto `src`, perche'
    su un filesystem che le distingue il candidato finirebbe altrove.
    """
    raw = path.replace("\\", "/")
    if raw.startswith("/"):
        return False
    clean = normalize_path(path)
    parts = PurePosixPath(clean).parts
    if not clean or ".." in parts or parts[0].endswith(":"):
        return False
    for entry in declared:
        base = normalize_path(entry)
        if not base or ".." in PurePosixPath(base).parts:
            continue
        if clean == base or clean.startswith(base + "/"):
            return True
    return False


def normalize_path(path: str) -> str:
    """Un solo modo di scrivere un percorso: barre dritte, niente `.` e `//`."""
    parts = [part for part in path.replace("\\", "/").split("/") if part not in ("", ".")]
    return "/".join(parts)


_CR_LINES = re.compile("[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
_LF_LINES = re.compile("[^\n]*\n|[^\n]+")


def _lines(text: str, path: str = "") -> list[str]:
    """Le righe con il loro a capo, contate come fa il parser del file.

    `ast` va a capo anche su CR da solo; Tree-sitter e il testo semplice solo su LF.
    Mai `str.splitlines`, che spezza anche su \\x0c, \\x85 e altri.
    """
    pattern = _CR_LINES if language_of(path) == "python" else _LF_LINES
    return pattern.findall(text)


_LOCKFILES = (
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "uv.lock", "pipfile.lock",
    "cargo.lock", "composer.lock", "go.sum", "gemfile.lock",
)  # fmt: skip
_MIGRATION_DIRS = ("migrations", "migration", "migrate", "alembic")


def _schema_key(path: str) -> str:
    """Chi tocca la stessa chiave non si unisce da solo: ordine e numerazione contano."""
    parts = path.lower().split("/")
    if parts[-1] in _LOCKFILES:
        return "lockfile"
    for index, part in enumerate(parts[:-1]):
        if part in _MIGRATION_DIRS:
            return "migrations:" + "/".join(parts[: index + 1])
    return ""


def _normalized(
    proposal: FusionProposal,
) -> tuple[dict[str, tuple[str, bytes | None]], tuple[str, ...]]:
    """I file per percorso normalizzato e senza distinzione fra maiuscole e minuscole."""
    files: dict[str, tuple[str, bytes | None]] = {}
    duplicated: list[str] = []
    for raw, data in proposal.files.items():
        path = normalize_path(raw)
        if path.casefold() in files:
            duplicated.append(path)
        files[path.casefold()] = (path, data)
    return files, tuple(duplicated)


def fuse(
    base: Mapping[str, bytes | None],
    proposal_a: FusionProposal,
    proposal_b: FusionProposal,
) -> FusionReport:
    """Unisce due proposte nate da `base` (contenuto dei file toccati; None = non esiste)."""
    outside = {
        path
        for proposal in (proposal_a, proposal_b)
        for path in proposal.files
        if not path_is_declared(path, proposal.declared_paths)
    }
    files_a, dup_a = _normalized(proposal_a)
    files_b, dup_b = _normalized(proposal_b)
    if outside or dup_a or dup_b:
        reason = "Una proposta modifica file fuori dai percorsi dichiarati: nessuna unione."
        if not outside:
            reason = "Una proposta nomina due volte lo stesso file: nessuna unione."
        paths = sorted(outside) if outside else sorted(set(dup_a) | set(dup_b))
        return FusionReport(Outcome.REJECTED, rejected_paths=tuple(paths), reason=reason)
    clean_base = {normalize_path(key).casefold(): value for key, value in base.items()}
    keys_a = {_schema_key(key) for key in files_a} - {""}
    keys_b = {_schema_key(key) for key in files_b} - {""}
    schema = keys_a & keys_b
    results = []
    for key in sorted(set(files_a) | set(files_b)):
        before = clean_base.get(key)
        entry_a, entry_b = files_a.get(key), files_b.get(key)
        path = (entry_a or entry_b)[0]  # type: ignore[index]
        # il lato che non tocca il file lo lascia com'era: la sua impronta e' quella della base
        data_a = entry_a[1] if entry_a else before
        data_b = entry_b[1] if entry_b else before
        if entry_a and entry_b and entry_a[0] != entry_b[0]:
            results.append(
                _hold(
                    path,
                    ConflictClass.TEXT_OVERLAP,
                    0,
                    "Lo stesso file scritto con maiuscole diverse: su Windows uno cancellerebbe l'altro.",
                    before,
                    data_a,
                    data_b,
                )  # fmt: skip
            )
        elif _schema_key(key) in schema and not (entry_a and entry_b and data_a == data_b):
            results.append(
                _hold(
                    path,
                    ConflictClass.SCHEMA_CONFLICT,
                    0,
                    "Migrazioni o lockfile toccati da entrambe le proposte: ordine e numerazione da decidere.",
                    before,
                    data_a,
                    data_b,
                )  # fmt: skip
            )
        elif entry_a and not entry_b:
            results.append(_single(path, before, data_a, "a"))
        elif entry_b and not entry_a:
            results.append(_single(path, before, data_b, "b"))
        else:
            results.append(_fuse_file(path, before, data_a, data_b))
    return _report(tuple(results))


def _report(files: tuple[FileFusion, ...]) -> FusionReport:
    tickets = tuple(item.ticket for item in files if item.ticket)
    for outcome in (Outcome.HOLD, Outcome.SERIAL):
        if any(item.outcome == outcome for item in files):
            reason = {
                Outcome.HOLD: "Almeno un file ha bisogno di una decisione: nessun candidato per quel file.",
                Outcome.SERIAL: "Almeno un file non ha un parser: le proposte vanno una dopo l'altra.",
            }[outcome]
            return FusionReport(outcome, files, reason=reason, tickets=tickets)
    return FusionReport(
        Outcome.AUTO_CANDIDATE, files, reason="Candidato da provare con i gate.", tickets=tickets
    )


def _single(path: str, before: bytes | None, after: bytes | None, who: str) -> FileFusion:
    return FileFusion(
        path,
        ConflictClass.NO_OVERLAP,
        Outcome.AUTO_CANDIDATE,
        0,
        f"Solo la proposta {who.upper()} tocca questo file.",
        candidate=after,
        deleted=after is None,
        candidate_hash=_hash(after),
    )


def _ticket(path, conflict, symbols, base, a, b, reason) -> ResolutionTicket:
    digest = hashlib.sha256(
        "|".join([path, conflict.value, _hash(base), _hash(a), _hash(b)]).encode()
    ).hexdigest()
    return ResolutionTicket(
        f"fus-{digest[:16]}",
        path,
        conflict,
        tuple(symbols),
        _hash(base),
        _hash(a),
        _hash(b),
        reason,
    )


def _hold(
    path, conflict, level, reason, base, a, b, *, sym_a=(), sym_b=(), shared=()
) -> FileFusion:
    ticket = _ticket(path, conflict, shared or sym_a + sym_b, base, a, b, reason)
    return FileFusion(
        path,
        conflict,
        Outcome.HOLD,
        level,
        reason,
        symbols_a=tuple(sym_a),
        symbols_b=tuple(sym_b),
        shared_symbols=tuple(shared),
        ticket=ticket,
    )


def _serial(path, reason) -> FileFusion:
    return FileFusion(path, ConflictClass.UNKNOWN_PARSER, Outcome.SERIAL, 0, reason)


def _text(data: bytes | None) -> str | None:
    if data is None:
        return ""
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _fuse_file(path: str, base: bytes | None, a: bytes | None, b: bytes | None) -> FileFusion:
    if a == b:
        return FileFusion(
            path, ConflictClass.NO_OVERLAP, Outcome.AUTO_CANDIDATE, 0,
            "Le due proposte danno lo stesso risultato.", candidate=a, deleted=a is None, candidate_hash=_hash(a),
        )  # fmt: skip
    if a == base:
        return _single(path, base, b, "b")
    if b == base:
        return _single(path, base, a, "a")
    texts = [_text(item) for item in (base, a, b)]
    if any(item is None for item in texts):
        return _hold(
            path, ConflictClass.BINARY_UNMERGEABLE, 0,
            "File non di testo: si sceglie una versione, niente unione.", base, a, b,
        )  # fmt: skip
    if base is None or a is None or b is None:
        return _hold(
            path, ConflictClass.TEXT_OVERLAP, 0,
            "Un file creato o cancellato da una parte e cambiato dall'altra: serve una scelta.", base, a, b,
        )  # fmt: skip
    base_text, a_text, b_text = (item or "" for item in texts)
    language = language_of(path)
    if language:
        parsed = [parse_symbols(path, item) for item in (base_text, a_text, b_text)]
        if any(item.symbols is None for item in parsed):
            return _serial(
                path, f"Il file {language} non si legge con il parser: si procede in serie."
            )
        return _fuse_structure(path, base, a, b, base_text, a_text, b_text, parsed)
    if path.lower().endswith(PLAIN_TEXT_SUFFIXES):
        return _fuse_text(path, base, a, b, base_text, a_text, b_text)
    return _serial(path, "Nessun parser affidabile per questo tipo di file: si procede in serie.")


Hunk = tuple[int, int, list[str]]  # righe [start, end) della base sostituite da queste


def _hunks(base_lines: list[str], other_lines: list[str]) -> list[Hunk]:
    matcher = difflib.SequenceMatcher(None, base_lines, other_lines, autojunk=False)
    return [
        (i1, i2, other_lines[j1:j2])
        for tag, i1, i2, j1, j2 in matcher.get_opcodes()
        if tag != "equal"
    ]


def _touch(h1: Hunk, h2: Hunk) -> bool:
    """Due blocchi che si sfiorano contano come sovrapposti: l'ordine sarebbe ambiguo."""
    return h1[0] <= h2[1] and h2[0] <= h1[1]


def _overlap(hunks_a: list[Hunk], hunks_b: list[Hunk]) -> bool:
    return any(_touch(x, y) for x in hunks_a for y in hunks_b)


def _compose(base_lines: list[str], hunks: list[Hunk]) -> str:
    lines = list(base_lines)
    for start, end, new in sorted(hunks, key=lambda item: (item[0], item[1]), reverse=True):
        lines[start:end] = new
    return "".join(lines)


def _encode(text: str) -> bytes:
    return text.encode("utf-8")


def _candidate(path, level, reason, text: str) -> FileFusion:
    data = _encode(text)
    return FileFusion(
        path, ConflictClass.NO_OVERLAP, Outcome.AUTO_CANDIDATE, level, reason,
        candidate=data, candidate_hash=_hash(data),
    )  # fmt: skip


def _fuse_text(path, base, a, b, base_text, a_text, b_text) -> FileFusion:
    base_lines = _lines(base_text)
    hunks_a = _hunks(base_lines, _lines(a_text))
    hunks_b = _hunks(base_lines, _lines(b_text))
    if _overlap(hunks_a, hunks_b):
        return _hold(
            path,
            ConflictClass.TEXT_OVERLAP,
            1,
            "Le due proposte toccano le stesse righe o righe vicine.",
            base,
            a,
            b,
        )
    merged = _compose(base_lines, hunks_a + hunks_b)
    return _candidate(path, 1, "Righe distinte in un file di testo semplice.", merged)


def _own_text(sym: Symbol, symbols: tuple[Symbol, ...], lines: list[str]) -> str:
    """Il testo del simbolo senza i suoi figli (una classe senza i metodi)."""
    skip: set[int] = set()
    for other in symbols:
        if (
            other.qualname.startswith(sym.qualname + ".")
            and other.qualname.count(".") == sym.qualname.count(".") + 1
        ):
            skip.update(range(other.start, other.end))
    return "".join(
        line for i, line in enumerate(lines[sym.start : sym.end], sym.start) if i not in skip
    )


def _changed(sym_base, lines_base, sym_other, lines_other) -> tuple[str, ...]:
    """I simboli della base che l'altra versione cambia o toglie (testo proprio, decoratori inclusi)."""
    now = _texts_by_name(sym_other, lines_other)
    before = _texts_by_name(sym_base, lines_base)
    return tuple(sorted(name for name, text in before.items() if now.get(name) != text))


def _texts_by_name(symbols: tuple[Symbol, ...], lines: list[str]) -> dict[str, str]:
    """Una voce per nome: le occorrenze ripetute (`def f` in if/else) si uniscono in ordine."""
    texts: dict[str, str] = {}
    for sym in symbols:
        texts[sym.qualname] = texts.get(sym.qualname, "") + _own_text(sym, symbols, lines)
    return texts


def _related(name_a: str, name_b: str) -> bool:
    return name_a == name_b or name_a.startswith(name_b + ".") or name_b.startswith(name_a + ".")


def changed_symbols(path: str, before: bytes, after: bytes) -> tuple[tuple[str, ...], ...] | None:
    """(cambiati o tolti, aggiunti) fra due versioni; None se non c'e' un parser che le legga."""
    texts = [_text(before), _text(after)]
    if not language_of(path) or any(item is None for item in texts):
        return None
    old, new = (item or "" for item in texts)
    parsed_old, parsed_new = parse_symbols(path, old), parse_symbols(path, new)
    if parsed_old.symbols is None or parsed_new.symbols is None:
        return None
    changed = _changed(parsed_old.symbols, _lines(old, path), parsed_new.symbols, _lines(new, path))
    added = {s.qualname for s in parsed_new.symbols} - {s.qualname for s in parsed_old.symbols}
    return changed, tuple(sorted(added))


def symbol_texts(path: str, data: bytes | None) -> dict[str, str]:
    """Il testo di ogni simbolo (senza i figli); vuoto se il file non si legge."""
    text = _text(data)
    if not text or not language_of(path):
        return {}
    parsed = parse_symbols(path, text)
    return _texts_by_name(parsed.symbols or (), _lines(text, path))


def outside_symbols(path: str, data: bytes | None) -> tuple[str, ...] | None:
    """Le righe non vuote fuori da ogni simbolo (import, chiamate di modulo); None se non si legge."""
    text = _text(data)
    if text is None or not language_of(path):
        return None
    symbols = parse_symbols(path, text).symbols
    if symbols is None:
        return None
    inside = {line for sym in symbols for line in range(sym.start, sym.end)}
    python = language_of(path) == "python"
    clean = text if python else blank_comments(path, text)  # JS/TS: via solo il testo di commento
    if clean is None:
        return None
    marks = ("#",) if python else ()  # Python: la riga che inizia con # e' tutta commento
    kept = (line.strip() for i, line in enumerate(_lines(clean, path)) if i not in inside)
    return tuple(line for line in kept if line and not line.startswith(marks))


def _fuse_structure(path, base, a, b, base_text, a_text, b_text, parsed) -> FileFusion:
    base_lines = _lines(base_text, path)
    lines_a, lines_b = _lines(a_text, path), _lines(b_text, path)
    hunks_a = _hunks(base_lines, lines_a)
    hunks_b = _hunks(base_lines, lines_b)
    sym_base, sym_a, sym_b = (item.symbols or () for item in parsed)
    touched_a = _changed(sym_base, base_lines, sym_a, lines_a)
    touched_b = _changed(sym_base, base_lines, sym_b, lines_b)
    added_a = {s.qualname for s in sym_a} - {s.qualname for s in sym_base}
    added_b = {s.qualname for s in sym_b} - {s.qualname for s in sym_base}
    shared = sorted(
        {x for x in touched_a for y in touched_b if _related(x, y)}
        | {x for x in touched_b for y in touched_a if _related(x, y)}
        | (added_a & added_b)
    )
    common = dict(
        sym_a=touched_a + tuple(sorted(added_a)), sym_b=touched_b + tuple(sorted(added_b))
    )
    if shared:
        return _hold(
            path, ConflictClass.SYMBOL_OVERLAP, 2,
            "Le due proposte cambiano lo stesso simbolo: serve una decisione.", base, a, b, shared=tuple(shared), **common,
        )  # fmt: skip
    if _overlap(hunks_a, hunks_b):
        return _hold(
            path, ConflictClass.TEXT_OVERLAP, 2,
            "Simboli diversi, ma le modifiche si toccano nelle righe: l'ordine e' ambiguo.", base, a, b, **common,
        )  # fmt: skip
    merged = _compose(base_lines, hunks_a + hunks_b)
    if parse_symbols(path, merged).symbols is None:
        return _hold(
            path, ConflictClass.UNKNOWN_PARSER, 2,
            "Il risultato dell'unione non si legge piu' con il parser: nessun candidato.", base, a, b, **common,
        )  # fmt: skip
    data = _encode(merged)
    return FileFusion(
        path, ConflictClass.NO_OVERLAP, Outcome.AUTO_CANDIDATE, 2,
        "Simboli distinti e righe lontane: candidato da provare con i gate.",
        candidate=data, candidate_hash=_hash(data), symbols_a=common["sym_a"], symbols_b=common["sym_b"],
    )  # fmt: skip
