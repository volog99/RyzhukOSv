"""Gli agenti che mettono le mani su Ryzhuk OS stesso.

Un programma che non si puo' modificare invecchia alla velocita' di chi lo ha
scritto. Qui gli agenti leggono il proprio sorgente, propongono una modifica,
lanciano i test e — se l'operatore acconsente — la applicano.

La sicurezza non sta nel vietare: sta nel rendere ogni passo reversibile e
visibile.

    perimetro   solo i file del progetto, mai `data/`, mai fuori dalla cartella
    proposta    una modifica non tocca niente finche' non viene applicata
    differenza  si vede riga per riga prima di dire di si'
    test        si applica solo se la suite passa; se non passa, si torna indietro
    copia       l'originale viene messo da parte prima di essere sostituito
    ritorno     una modifica applicata si annulla con un comando

L'ordine conta: prima i test, poi la scrittura, poi di nuovo i test. Una
modifica che rompe il programma viene annullata da sola, senza che nessuno
debba accorgersene.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from . import failure_memory
from . import files as project_files

ROOT = Path(__file__).resolve().parents[1]
EDITABLE = (".py", ".html", ".md", ".cmd", ".txt")
# Cartelle che un agente non legge ne' modifica: dati, git, cache e ambienti
# Python (una .venv dentro il progetto porterebbe migliaia di file di terzi
# nell'elenco e renderebbe modificabili le dipendenze installate).
FORBIDDEN = (
    "data",
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
    "node_modules",
    ".ryzhuk-native-edits",
)


def _forbidden(part: str) -> bool:
    return part in FORBIDDEN or part.endswith(".egg-info")


TEST_TIMEOUT = 600.0
READ_LIMIT = 20000  # caratteri di file riportati a un agente in una volta

PROTOCOL = """Puoi modificare il codice di Ryzhuk OS, cioe' il programma in cui
vivi. Si lavora per piani e proposte, non a colpi di mano:

```codice
{"azione": "piano", "testo": "cosa farai e perche'"}
{"azione": "elenco"}
{"azione": "leggi", "file": "ryzhuk_os/hub.py", "da": 1, "a": 120}
{"azione": "proponi", "file": "ryzhuk_os/hub.py", "cerca": "<testo esatto>", "sostituisci": "<nuovo testo>", "perche": "...", "occorrenze": 1}
{"azione": "proponi", "file": "ryzhuk_os/hub.py", "da": 10, "a": 14, "sostituisci": "<nuove righe>", "perche": "..."}
{"azione": "prova"}
{"azione": "diagnostica"}
{"azione": "applica", "proposta": "<id>"}
```

Regole che non puoi aggirare:
- Prima di proporre o applicare, scrivi un `piano` e fallo approvare.
- `cerca` compare un numero di volte pari a `occorrenze` (default 1); in
  alternativa indica un intervallo di righe con `da` e `a`.
- Una proposta non cambia niente finche' non viene applicata, e l'applicazione
  puo' richiedere l'approvazione di una persona.
- Si applica solo se i test passano. Se dopo la modifica non passano, la
  modifica viene annullata da sola.
- Scrivi anche il test di cio' che aggiungi: una modifica senza prova non e'
  finita."""


class EditError(RuntimeError):
    """Qualcosa che l'agente deve leggere e correggere."""


class Editor:
    """Le operazioni sul sorgente, dentro una cartella e non oltre."""

    def __init__(self, store, root: Path | None = None) -> None:
        self.store = store
        self.root = Path(root or ROOT).resolve()

    # -- perimetro -----------------------------------------------------

    def resolve(self, relative: str) -> Path:
        """Il file, se e' davvero uno dei nostri."""
        wanted = (relative or "").strip().replace("\\", "/")
        if not wanted:
            raise EditError("manca il nome del file")
        path = (self.root / wanted).resolve()
        try:
            path.relative_to(self.root)
        except ValueError:
            raise EditError(f"«{wanted}» e' fuori dal progetto") from None
        parts = path.relative_to(self.root).parts
        if any(_forbidden(part) for part in parts):
            raise EditError(
                f"«{wanted}» e' in una cartella che non si tocca ({', '.join(FORBIDDEN)})"
            )
        if path.suffix not in EDITABLE:
            raise EditError(
                f"«{path.suffix or 'senza estensione'}» non e' un"
                f" tipo modificabile ({', '.join(EDITABLE)})"
            )
        return path

    def listing(self) -> list[str]:
        """I file che un agente puo' leggere e proporre di cambiare."""
        out = []
        for path in sorted(self.root.rglob("*")):
            if not path.is_file() or path.suffix not in EDITABLE:
                continue
            relative = path.relative_to(self.root)
            if any(_forbidden(part) for part in relative.parts):
                continue
            out.append(str(relative).replace("\\", "/"))
        return out

    def read(self, relative: str, start: int = 1, end: int = 0) -> str:
        path = self.resolve(relative)
        if not path.exists():
            raise EditError(f"«{relative}» non esiste")
        lines = self._text(path).splitlines()
        start = max(1, int(start or 1))
        end = int(end or len(lines))
        chunk = lines[start - 1 : end]
        body = "\n".join(f"{start + index:5d}  {line}" for index, line in enumerate(chunk))
        return body[:READ_LIMIT]

    # -- proposte ------------------------------------------------------

    def propose(
        self,
        agent: dict,
        relative: str,
        search: str,
        replace: str,
        why: str = "",
        occorrenze: int = 1,
        da: int = 0,
        a: int = 0,
    ) -> dict:
        """Prepara una modifica e ne mostra la differenza. Non scrive niente.

        Con `da`/`a` si indica un intervallo di righe al posto del testo da
        cercare: il contenuto di quelle righe diventa il `search`, cosi' il
        resto del flusso resta identico. `occorrenze` permette di sostituire
        un testo che compare piu' di una volta.
        """
        path = self.resolve(relative)
        if not path.exists():
            raise EditError(f"«{relative}» non esiste")
        search, replace = self._norm(search or ""), self._norm(replace or "")
        if da > 0:
            lines = self._text(path).splitlines()
            start = max(1, int(da))
            end = min(len(lines), int(a or start))
            if start > end:
                raise EditError("intervallo di righe vuoto o rovesciato")
            search = "\n".join(lines[start - 1 : end])
            if not search.strip():
                raise EditError("l'intervallo indicato e' vuoto")
        if not search:
            raise EditError("manca il testo da cercare")
        current = self._text(path)
        occorrenze = max(1, int(occorrenze or 1))
        found = current.count(search)
        if found == 0:
            raise EditError("il testo cercato non compare nel file")
        if found != occorrenze:
            raise EditError(
                f"il testo cercato compare {found} volte, non le {occorrenze} richieste"
            )
        updated = current.replace(search, replace, occorrenze)
        if updated == current:
            raise EditError("la modifica non cambierebbe niente")
        diff = "\n".join(
            difflib.unified_diff(
                current.splitlines(),
                updated.splitlines(),
                fromfile=relative,
                tofile=relative + " (proposto)",
                lineterm="",
                n=3,
            )
        )
        proposal = self.store.add_proposal(
            agent_id=agent.get("id", ""),
            agent_name=agent.get("name", ""),
            path=relative,
            search=search,
            replace=replace,
            why=why,
            diff=diff,
            occorrenze=occorrenze,
        )
        proposal["failureMemory"] = self._search_failure_memory(why, relative)
        return proposal

    def _search_failure_memory(self, why: str, relative: str) -> dict:
        """T-018c2 (RFC-009 §3.7, spec §8: "cerca cause prima nel catalogo
        errori" prima di proporre). Punto di aggancio: qui, non prima - una
        proposta nasce solo quando il diff e' gia' valido (sopra), mai una
        ricerca su un intervento che poi non si fa. Non persistita nella
        proposta salvata (nessuna migrazione dello schema `proposals`): e'
        contesto per chi guarda/approva la proposta appena creata, come il
        `diff` stesso; se serve di nuovo, si richiama
        `failure_memory.lookup_before_fix` direttamente."""
        catalog = self.store.failure_memory_catalog()
        if catalog is None:
            return {
                "searchedBeforeFix": False,
                "catalogMatches": [],
                "codeMemoryMatches": [],
            }
        try:
            return failure_memory.lookup_before_fix(
                catalog, why, [relative], code_memory=self.store.code_memory
            )
        except Exception as error:  # noqa: BLE001 - la ricerca non deve mai bloccare la proposta
            return {
                "searchedBeforeFix": False,
                "catalogMatches": [],
                "codeMemoryMatches": [],
                "error": "ricerca nel catalogo errori non riuscita: " + str(error),
            }

    def _checkpoint(self) -> str:
        """Un checkpoint git dell'intero albero, o '' se non e' un repo git.

        `git stash create` costruisce un oggetto commit senza toccare lo stash
        ne' la history: un punto a cui tornare senza sporcare nulla.
        """
        if not (self.root / ".git").exists():
            return ""
        try:
            done = subprocess.run(
                ["git", "stash", "create"],
                cwd=str(self.root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            sha = (done.stdout or "").strip()
            return sha if done.returncode == 0 and sha else ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    @staticmethod
    def _fingerprint(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    @staticmethod
    def _read(path: Path) -> tuple:
        """(testo normalizzato, testo esatto del disco, sha256 dei byte letti).

        L'impronta viene dai byte letti una volta sola: coincide con quella che
        controlla la scrittura anche con fine riga misti.
        """
        data = path.read_bytes()
        raw = data.decode("utf-8")
        return raw.replace("\r\n", "\n"), raw, hashlib.sha256(data).hexdigest()

    def _text(self, path: Path) -> str:
        return self._read(path)[0]

    @staticmethod
    def _norm(text: str) -> str:
        return text.replace("\r\n", "\n")

    @staticmethod
    def _disk(raw: str, text: str) -> str:
        """Il testo con i CRLF se il file li usava, cosi' mantiene i suoi fine riga."""
        return text.replace("\n", "\r\n") if "\r\n" in raw else text

    def _commit_checked(
        self, proposal_id: str, relative: str, raw: str, sha: str, after: str
    ) -> str:
        """Scrive sotto lock condiviso: nessun overwrite di revisioni concorrenti.

        Restituisce l'impronta di cio' che ha scritto.
        """
        data = self._disk(raw, after)
        try:
            project_files.write(self.root, relative, data, expected_sha256=sha)
        except project_files.FileError as error:
            self.store.update_proposal(proposal_id, state="scaduta")
            raise EditError("il file e' cambiato: " + str(error)) from error
        return self._fingerprint(data)

    def _rollback_failed_test(
        self,
        proposal_id: str,
        relative: str,
        updated_sha: str,
        original_raw: str,
        output: str,
        checkpoint: str,
        backup: Path,
    ) -> bool:
        """Se il file ha gia' altre modifiche, non sovrascrive il nuovo lavoro."""
        try:
            project_files.write(
                self.root,
                relative,
                original_raw,
                expected_sha256=updated_sha,
            )
        except project_files.FileError as error:
            self.store.update_proposal(
                proposal_id,
                state="conflitto",
                result=(output + "\n" + str(error))[-2000:],
                checkpoint=checkpoint,
                backup=str(backup),
            )
            return False
        self.store.update_proposal(
            proposal_id,
            state="annullata",
            result=output[-2000:],
            checkpoint=checkpoint,
            backup=str(backup),
        )
        return True

    def apply(self, proposal_id: str) -> dict:
        """Applica, prova, e se non regge torna indietro da sola."""
        proposal = self.store.proposal(proposal_id)
        if not proposal:
            raise EditError("proposta sconosciuta")
        if proposal["state"] != "proposta":
            raise EditError(f"questa proposta e' gia' «{proposal['state']}»")
        path = self.resolve(proposal["path"])
        current, raw, sha = self._read(path)
        occorrenze = int(proposal.get("occorrenze") or 1)
        if current.count(proposal["search"]) != occorrenze:
            self.store.update_proposal(proposal_id, state="scaduta")
            raise EditError(
                "il file e' cambiato da quando la proposta e' stata"
                " scritta: rifalla sul testo di adesso"
            )

        checkpoint = self._checkpoint()
        backup = self.root / "data" / "backup" / f"{int(time.time())}-{proposal_id}"
        backup.mkdir(parents=True, exist_ok=True)
        target = backup / Path(proposal["path"]).name
        target.write_bytes(raw.encode("utf-8"))
        (backup / "dove.json").write_text(
            json.dumps({"path": proposal["path"], "proposal": proposal_id}, ensure_ascii=False),
            encoding="utf-8",
        )

        updated = current.replace(proposal["search"], proposal["replace"], occorrenze)
        updated_sha = self._commit_checked(proposal_id, proposal["path"], raw, sha, updated)
        passed, output = self.run_tests()
        if not passed:
            rolled_back = self._rollback_failed_test(
                proposal_id,
                proposal["path"],
                updated_sha,
                raw,
                output,
                checkpoint,
                backup,
            )
            return {
                "applied": False,
                "rolledBack": rolled_back,
                "output": output[-2000:],
                "backup": str(backup),
                "warning": ""
                if rolled_back
                else ("Rollback bloccato: un altro processo ha modificato il file durante i test."),
            }
        self.store.update_proposal(
            proposal_id,
            state="applicata",
            result=output[-1000:],
            backup=str(backup),
            checkpoint=checkpoint,
        )
        return {
            "applied": True,
            "rolledBack": False,
            "output": output[-1000:],
            "backup": str(backup),
        }

    def rollback(self, proposal_id: str) -> dict:
        """Ripristina SOLO il file originale se nessun altro lo ha cambiato."""
        proposal = self.store.proposal(proposal_id)
        if not proposal or not proposal.get("backup"):
            raise EditError("di questa proposta non esiste una copia")
        if proposal["state"] != "applicata":
            raise EditError("solo una proposta applicata puo' essere ripristinata")
        backup = Path(proposal["backup"])
        saved = backup / Path(proposal["path"]).name
        if not saved.is_file():
            raise EditError("la copia non c'e' piu'")
        original, original_raw, _ = self._read(saved)
        path = self.resolve(proposal["path"])
        if not path.is_file():
            raise EditError("il file non esiste piu'")
        current, _, current_sha = self._read(path)

        # I vecchi backup possono avere hunks selezionati: ricostruire
        # esattamente il risultato, non usare git checkout su tutto l'albero.
        metadata = backup / "dove.json"
        selected = ()
        if metadata.exists():
            try:
                selected = tuple(
                    json.loads(metadata.read_text(encoding="utf-8")).get("hunks") or ()
                )
            except (OSError, ValueError, TypeError):
                raise EditError("metadati del backup non validi") from None
        if selected:
            hunks = parse_hunks(proposal["diff"])
            chosen = [hunk for index, hunk in enumerate(hunks) if index in set(selected)]
            if len(chosen) != len(selected):
                raise EditError("hunks del backup non validi")
            expected = self.apply_selected(original, chosen)
        else:
            count = int(proposal.get("occorrenze") or 1)
            expected = original.replace(proposal["search"], proposal["replace"], count)
        if current != expected:
            raise EditError("il file e' cambiato dopo la modifica: rollback rifiutato")

        try:
            project_files.write(
                self.root,
                proposal["path"],
                original_raw,
                expected_sha256=current_sha,
            )
        except project_files.FileError as error:
            raise EditError("rollback rifiutato: " + str(error)) from error
        self.store.update_proposal(proposal_id, state="ritirata")
        return {"restored": proposal["path"]}

    # -- hunk -----------------------------------------------------------

    def apply_hunks(self, proposal_id: str, keep: list[int]) -> dict:
        """Applica solo gli hunk scelti; i test decidono come sempre."""
        proposal = self.store.proposal(proposal_id)
        if not proposal:
            raise EditError("proposta sconosciuta")
        if proposal["state"] != "proposta":
            raise EditError(f"questa proposta e' gia' «{proposal['state']}»")
        path = self.resolve(proposal["path"])
        current, raw, sha = self._read(path)
        hunks = parse_hunks(proposal["diff"])
        chosen = [h for index, h in enumerate(hunks) if index in set(keep)]
        if not chosen:
            raise EditError("nessun hunk scelto")
        updated = self.apply_selected(current, chosen)
        if updated == current:
            raise EditError("i cambi scelti non modificano il file")

        checkpoint = self._checkpoint()
        backup = self.root / "data" / "backup" / f"{int(time.time())}-{proposal_id}"
        backup.mkdir(parents=True, exist_ok=True)
        (backup / Path(proposal["path"]).name).write_bytes(raw.encode("utf-8"))
        (backup / "dove.json").write_text(
            json.dumps(
                {
                    "path": proposal["path"],
                    "proposal": proposal_id,
                    "hunks": sorted(set(keep)),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        updated_sha = self._commit_checked(proposal_id, proposal["path"], raw, sha, updated)
        passed, output = self.run_tests()
        if not passed:
            rolled_back = self._rollback_failed_test(
                proposal_id,
                proposal["path"],
                updated_sha,
                raw,
                output,
                checkpoint,
                backup,
            )
            return {
                "applied": False,
                "rolledBack": rolled_back,
                "output": output[-2000:],
                "backup": str(backup),
                "warning": ""
                if rolled_back
                else ("Rollback bloccato: un altro processo ha modificato il file durante i test."),
            }
        self.store.update_proposal(
            proposal_id,
            state="applicata",
            result=output[-1000:],
            backup=str(backup),
            checkpoint=checkpoint,
        )
        return {
            "applied": True,
            "rolledBack": False,
            "output": output[-1000:],
            "backup": str(backup),
            "hunks": sorted(set(keep)),
        }

    @staticmethod
    def apply_selected(text: str, hunks: list[dict]) -> str:
        """Il testo con dentro solo gli hunk passati, in ordine di riga."""
        nl = _newline(text)
        lines = text.splitlines(keepends=True)
        for hunk in sorted(hunks, key=lambda h: h["oldStart"]):
            before, after = hunk_parts(hunk)
            index = Editor._find(lines, before, hunk["oldStart"] - 1)
            if index is None:
                raise EditError(
                    f"l'hunk alla riga {hunk['oldStart']} non si trova piu':"
                    " il file e' cambiato da quando la proposta e' stata scritta"
                )
            lines[index : index + len(before)] = [content + nl for content in after]
        return "".join(lines)

    @staticmethod
    def _find(lines: list[str], before: list[str], hint: int) -> int | None:
        stripped = [line.rstrip("\r\n") for line in lines]
        wanted = len(before)
        for start in Editor._candidates(hint, len(stripped)):
            if stripped[start : start + wanted] == before:
                return start
        return None

    @staticmethod
    def _candidates(hint: int, total: int):
        seen: set[int] = set()
        order = [hint] + list(range(max(0, hint - 6), min(total, hint + 6))) + list(range(total))
        for position in order:
            if 0 <= position < total and position not in seen:
                seen.add(position)
                yield position

    # -- prova ---------------------------------------------------------

    def run_tests(self) -> tuple[bool, str]:
        """La suite del progetto, e basta: nessun comando arbitrario passa di qui."""
        try:
            done = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                cwd=str(self.root),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=TEST_TIMEOUT,
            )
            return done.returncode == 0, (done.stdout or "").strip()
        except subprocess.TimeoutExpired:
            return False, f"i test non hanno finito entro {int(TEST_TIMEOUT)}s"
        except OSError as error:
            return False, f"non e' stato possibile lanciare i test: {error}"

    def diagnostics(self) -> str:
        """Errori di lint e di tipo, se gli strumenti ci sono. Niente rete."""
        parts = []
        for tool in ("ruff", "mypy"):
            argv = [tool, "check", "."] if tool == "ruff" else [tool, "."]
            try:
                done = subprocess.run(
                    argv,
                    cwd=str(self.root),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=120,
                )
            except (OSError, subprocess.TimeoutExpired) as error:
                parts.append(f"{tool}: non eseguito ({error})")
                continue
            if done.returncode == 0:
                parts.append(f"{tool}: nessun problema")
            else:
                parts.append(f"{tool}:\n" + (done.stdout or "").strip()[:1500])
        return "\n\n".join(parts)


def parse_hunks(diff: str) -> list[dict]:
    """Un diff unificato ridotto a hunk: ognuno con le sue righe di prima e dopo."""
    hunks: list[dict] = []
    current: dict | None = None
    for line in (diff or "").splitlines():
        if line.startswith("@@"):
            current = {
                "header": line,
                "lines": [],
                "oldStart": 0,
                "oldCount": 0,
                "newStart": 0,
                "newCount": 0,
            }
            match = re.search(r"-(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))?", line)
            if match:
                current["oldStart"] = int(match.group(1))
                current["oldCount"] = int(match.group(2) or 1)
                current["newStart"] = int(match.group(3))
                current["newCount"] = int(match.group(4) or 1)
            hunks.append(current)
        elif current is not None:
            if line[:1] in ("+", "-", " "):
                kind = {"+": "add", "-": "del", " ": "context"}[line[0]]
                current["lines"].append({"kind": kind, "text": line[1:]})
    return hunks


def hunk_parts(hunk: dict) -> tuple[list[str], list[str]]:
    """Le righe di prima (contesto + tolte) e di dopo (contesto + aggiunte)."""
    before: list[str] = []
    after: list[str] = []
    for line in hunk["lines"]:
        if line["kind"] in ("context", "del"):
            before.append(line["text"])
        if line["kind"] in ("context", "add"):
            after.append(line["text"])
    return before, after


def _newline(text: str) -> str:
    if "\r\n" in text:
        return "\r\n"
    if "\n" in text:
        return "\n"
    return "\r" if "\r" in text else "\n"


def parse(text: str) -> list[dict]:
    """Le operazioni sul codice scritte in una risposta."""
    import re

    found = []
    for match in re.finditer(r"```(?:codice|code)\s*\n(.*?)```", text or "", re.S):
        for line in match.group(1).strip().splitlines():
            line = line.strip().rstrip(",")
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and row.get("azione"):
                found.append(row)
    return found[:4]


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def clean_backups(root: Path | None = None, keep: int = 20) -> int:
    """Tiene le ultime copie e butta le piu' vecchie."""
    folder = Path(root or ROOT) / "data" / "backup"
    if not folder.exists():
        return 0
    kept = sorted(folder.iterdir(), reverse=True)[keep:]
    for old in kept:
        shutil.rmtree(old, ignore_errors=True)
    return len(kept)
