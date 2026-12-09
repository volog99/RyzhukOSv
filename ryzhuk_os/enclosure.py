"""Recinto degli agenti (PG0a, spec progetti 7.1 e 7.4, A2b e B11).

Gli agenti `terminal` e il terminale degli agenti girano con l'utente del capo:
una cartella di lavoro vuota non basta, un percorso assoluto arriva comunque a
`data/fernet.key`. Qui stanno le tre difese, in ordine di forza:

- **barriera vera:** i comandi scelti da un modello girano in Docker
  (`sandbox.wrap`), con montata solo la cartella di lavoro e mai `data/`;
- **gate:** con Docker spento ogni comando passa da `gate.check` sul permesso
  `fuori_recinto` (di base «chiede»): mai esecuzione libera, mai rifiuto muto;
- **regole della CLI:** a Claude Code si passano con `--settings` i deny su
  `data/` e sulla radice della plancia (limite: un sottoprocesso li aggira).

La cartella di lavoro non e' mai la radice della plancia, un suo genitore o
`data/`; se manca, e' una cartella vuota per agente nella cartella temporanea.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable
from pathlib import Path

from . import sandbox

ROOT = Path(__file__).resolve().parents[1]
OUTSIDE_KEY = "fuori_recinto"
DETAIL_MAX = 300
CLAUDE_NAMES = {"claude", "claude.exe", "claude.cmd", "claude.bat"}

# Agganci registrati da `Hub.__init__`: il gate per «fuori dal recinto» e la
# cartella del progetto scelta dal capo. Senza gate il recinto fallisce chiuso.
_guard: Callable[[dict, str, str], None] | None = None
_project: Callable[[], str] | None = None


class Refused(RuntimeError):
    """Il recinto non lascia partire il comando: il motivo e' per il capo."""


def install(
    guard: Callable[[dict, str, str], None] | None = None,
    project: Callable[[], str] | None = None,
) -> None:
    global _guard, _project
    _guard = guard
    _project = project


def _norm(path: str | Path) -> str:
    return os.path.normcase(os.path.realpath(str(path)))


def _within(child: str, parent: str) -> bool:
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:  # drive diversi su Windows
        return False


def cwd_problem(cwd: str | Path) -> str:
    """Il motivo per cui la cartella non e' ammessa, o "" se va bene."""
    if not str(cwd or "").strip():
        return "cartella vuota"
    here, root = _norm(cwd), _norm(ROOT)
    if here == root:
        return "e' la radice della plancia"
    if _within(root, here):
        return "contiene la radice della plancia"
    if _within(here, _norm(Path(ROOT) / "data")):
        return "e' dentro data/ della plancia"
    return ""


def empty_workdir(agent_id: str) -> str:
    """Una cartella vuota per agente, fuori dalla plancia."""
    name = re.sub(r"[^A-Za-z0-9_-]", "_", str(agent_id or ""))[:64] or "agente"
    path = Path(tempfile.gettempdir()) / "ryzhuk-recinto" / name
    problem = cwd_problem(path)
    if problem:
        raise Refused(f"cartella temporanea non ammessa: {problem}")
    path.mkdir(parents=True, exist_ok=True)
    return str(path)


def model_chosen(agent: dict) -> bool:
    """Comando e cartella li ha scelti un modello (agente creato da una missione)."""
    return bool(((agent or {}).get("params") or {}).get("createdBy"))


def project_dir() -> str:
    """La cartella del progetto, se scelta, esistente e ammessa; altrimenti ""."""
    wanted = ""
    if _project is not None:
        try:
            wanted = str(_project() or "").strip()
        except Exception:
            wanted = ""
    if wanted and os.path.isdir(wanted) and not cwd_problem(wanted):
        return wanted
    return ""


def choose_cwd(agent: dict, wanted: str | None, project: bool = True) -> str:
    """La cartella di lavoro dell'agente: chiesta e controllata, o il ripiego.

    Il ripiego e' la cartella del progetto (solo se `project`), altrimenti una
    cartella vuota per agente. Una cartella chiesta e non ammessa alza Refused.
    """
    wanted = str(wanted or "").strip()
    if wanted:
        problem = cwd_problem(wanted)
        if problem:
            raise Refused(f"cartella di lavoro «{wanted}» non ammessa: {problem}")
        return wanted
    if project:
        chosen = project_dir()
        if chosen:
            return chosen
    return empty_workdir((agent or {}).get("id") or "")


def outside(agent: dict, detail: str) -> None:
    """Un comando fuori dal recinto passa solo dal gate `fuori_recinto`."""
    if _guard is None:
        raise Refused("fuori dal recinto: Docker e' spento e nessun gate puo' approvare il comando")
    from .gate import Denied

    text = f"fuori dal recinto (Docker spento): {detail}"
    if len(text) > DETAIL_MAX:
        text = text[: DETAIL_MAX - 1] + "…"
    try:
        _guard(agent, OUTSIDE_KEY, text)
    except Denied as denied:
        raise Refused(f"fuori dal recinto: {denied}") from denied


def is_claude_code(parts: list[str]) -> bool:
    return bool(parts) and Path(parts[0]).name.lower() in CLAUDE_NAMES


def _rule_path(path: str | Path) -> str:
    """Il percorso assoluto nella sintassi delle regole di Claude Code.

    Fonte: https://code.claude.com/docs/en/permissions.md (Read and Edit):
    `//path` e' assoluto dalla radice; su Windows `C:\\Users\\a` diventa
    `//c/Users/a`. La sintassi e' quella di gitignore: `*`, `?` e `[` si
    proteggono con la barra rovescia.
    """
    posix = Path(os.path.realpath(str(path))).as_posix()
    drive = re.match(r"^([A-Za-z]):/?(.*)$", posix)
    if drive:
        posix = f"/{drive.group(1).lower()}/{drive.group(2)}"
    posix = re.sub(r"([*?\[\]])", r"\\\1", posix.rstrip("/"))
    return "/" + posix


def claude_settings(cwd: str) -> dict:
    """I deny per Claude Code: `data/` della plancia e, se fuori, la radice."""
    targets = [Path(ROOT) / "data"]
    if not _within(_norm(cwd), _norm(ROOT)):
        targets.append(Path(ROOT))
    deny = []
    for target in targets:
        rule = _rule_path(target) + "/**"
        deny += [f"Read({rule})", f"Edit({rule})"]
    return {"permissions": {"deny": deny}}


def with_claude_deny(parts: list[str], cwd: str) -> list[str]:
    """`claude ...` con `--settings <file>` che nega `data/` e la plancia.

    Fonte: https://code.claude.com/docs/en/cli-reference.md (`--settings`
    accetta il percorso di un file JSON; le liste si sommano alle altre fonti).
    Il file sta nella cartella temporanea: il JSON in linea dentro `cmd /c` e'
    fragile.
    """
    if not is_claude_code(parts):
        return list(parts)
    body = json.dumps(claude_settings(cwd), ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:8]
    folder = Path(tempfile.gettempdir()) / "ryzhuk-recinto"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"claude-settings-{digest}.json"
    target.write_text(body, encoding="utf-8")
    return [parts[0], "--settings", str(target), *parts[1:]]


def prepare(agent: dict, parts: list[str], label: str = "") -> tuple[list[str], str, bool]:
    """Comando, cartella e «dentro il contenitore» per un agente `terminal`.

    Agente scelto da un modello: Docker se c'e', altrimenti il gate
    `fuori_recinto`. Agente del capo: cartella del progetto e deny di Claude
    Code. `label` e' il comando come lo legge il capo nella richiesta di
    approvazione (senza il prompt gia' sostituito). Alza Refused con il motivo.
    """
    model = model_chosen(agent)
    params = (agent or {}).get("params") or {}
    cwd = choose_cwd(agent, params.get("cwd"), project=not model)
    if model:
        wrapped = sandbox.wrap(list(parts), cwd, interactive=True)
        if wrapped:
            return wrapped, cwd, True
        outside(agent, f"{label or ' '.join(parts)} (cartella {cwd})")
    return with_claude_deny(list(parts), cwd), cwd, False
