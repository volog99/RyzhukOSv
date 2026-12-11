"""Semantic Fusion, livello 3: dipendenze (SPEC 005 §1, §2 `INTERFACE_DRIFT`, §8; S10a).

Dice se un candidato composto lascia chiamanti o import rotti, quali interfacce
pubbliche cambiano e quanto vanno rifatte le prove. Il grafo delle chiamate e'
**approssimato** (per nome): nel dubbio segnala, e una segnalazione ferma il
candidato. Non vede chiamate dinamiche (`getattr`, stringhe, riflessione): quelle
le coprono solo le prove del livello 5.

Python si legge con `ast`: un chiamante si segnala solo se i suoi argomenti si
legavano alla firma vecchia e non si legano alla nuova (un `dict.get` qualsiasi non
c'entra con `Registry.get`). Per JavaScript e TypeScript la «firma» e' la prima riga
del simbolo, si confrontano i parametri e un chiamante e' il testo `nome(`.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from .weave_fusion import _schema_key, changed_symbols, symbol_texts
from .weave_fusion_symbols import PYTHON_SUFFIXES, language_of

_BUILD_FILES = (
    "pyproject.toml", "setup.py", "setup.cfg", "package.json", "tsconfig.json", "dockerfile",
    "makefile", "requirements.txt", "docker-compose.yml",
)  # fmt: skip


@dataclass(frozen=True)
class DependencyFindings:
    public_api_changed: tuple[str, ...] = ()  # «percorso::simbolo»
    drifts: tuple[str, ...] = ()  # frasi per l'utente
    scope: str = "targeted"  # targeted | callers | project (§8)


def analyze(
    snapshot: Mapping[str, bytes],
    sides: tuple[Mapping[str, bytes | None], ...],
    candidate: Mapping[str, bytes | None],
) -> DependencyFindings:
    """`sides` sono i file di ogni proposta; `candidate` il risultato composto."""
    view = {**snapshot, **candidate}
    merged = {path: data for path, data in view.items() if data is not None}
    api: set[str] = set()
    drifts: set[str] = set()
    # il candidato si controlla come una proposta in piu': un mediatore puo' cambiare firme
    for number, files in enumerate((*sides, candidate)):
        others = [other for index, other in enumerate(sides) if index != number < len(sides)]
        for path, data in files.items():
            if not language_of(path) or path not in snapshot:
                continue
            for name, signature in _broken_api(path, snapshot[path], data):
                api.add(f"{path}::{name}")
                change = (_functions(snapshot[path]).get(name), signature)
                drifts |= _callers(path, name, change, merged, snapshot, files, others)
    for path, data in candidate.items():
        if data is not None and path.endswith(PYTHON_SUFFIXES):
            before = [snapshot.get(path)] + [side.get(path) for side in sides]
            drifts |= _lost_names(path, data, before)
    scope = "callers" if api else "targeted"
    paths = {path for files in (*sides, candidate) for path in files}
    if any(_whole_project(path) for path in paths):
        scope = "project"
    return DependencyFindings(tuple(sorted(api)), tuple(sorted(drifts)), scope)


def _whole_project(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return bool(_schema_key(path)) or name in _BUILD_FILES or name.endswith(".sql")


def _public(name: str) -> bool:
    return all(not part.startswith("_") or part == "__init__" for part in name.split("."))


def _tree(data: bytes | None) -> ast.Module | None:
    try:
        return ast.parse(data or b"")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def _functions(data: bytes | None) -> dict[str, ast.FunctionDef | ast.AsyncFunctionDef]:
    tree = _tree(data)
    found: dict = {}
    if tree is None:
        return found

    def visit(body, prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found[prefix + node.name] = node
            elif isinstance(node, ast.ClassDef):
                visit(node.body, prefix + node.name + ".")

    visit(tree.body, "")
    return found


def _shape(node) -> str:
    decorators = "".join(ast.dump(item) for item in node.decorator_list)
    return type(node).__name__ + ast.dump(node.args) + decorators


@dataclass(frozen=True)
class _JsSignature:
    same_params: bool  # cambia solo cio' che segue le parentesi (tipo di ritorno)


def _js_head(line: str) -> str:
    """Cio' che precede `(`: `export`, `async`, `static` cambiano chi e come chiama."""
    return " ".join(line.split("(", 1)[0].split())


def _js_params(line: str) -> str:
    start = line.find("(")
    end = line.rfind(")")
    return "".join(line[start : end + 1].split()) if 0 <= start < end else line.strip()


def _broken_api(path: str, before: bytes, after: bytes | None):
    """(nome, firma nuova o None se sparita) per ogni interfaccia pubblica cambiata."""
    if path.endswith(PYTHON_SUFFIXES):
        old, new = _functions(before), _functions(after)
        for name, node in old.items():
            if _public(name) and (name not in new or _shape(node) != _shape(new[name])):
                yield name, new.get(name)
        gone = changed_symbols(path, before, after or b"")
        for name in gone[0] if gone else ():  # classi e variabili tolte
            if name not in old and _public(name) and name not in symbol_texts(path, after):
                yield name, None
        return
    old_texts, new_texts = symbol_texts(path, before), symbol_texts(path, after)
    for name, text in old_texts.items():
        first = text.splitlines()[:1]
        if not _public(name):
            continue
        if name not in new_texts:
            yield name, None
            continue
        now = new_texts[name].splitlines()[:1]
        if now != first:
            same = _js_head("".join(now)) == _js_head("".join(first))
            same = same and _js_params("".join(now)) == _js_params("".join(first))
            yield name, _JsSignature(same)


def _binds(node, call: ast.Call, bound: bool) -> bool:
    """Vero se gli argomenti della chiamata stanno nella firma nuova."""
    args = node.args
    if any(isinstance(item, ast.Starred) for item in call.args):
        return False
    if any(item.arg is None for item in call.keywords):
        return False
    positional = [item.arg for item in (*args.posonlyargs, *args.args)]
    only = len(args.posonlyargs)
    required = positional[: len(positional) - len(args.defaults)]
    if bound and positional:
        positional, required, only = positional[1:], required[1:], max(0, only - 1)
    if len(call.args) > len(positional) and args.vararg is None:
        return False
    filled = set(positional[: len(call.args)])
    keyword_only = [item.arg for item in args.kwonlyargs]
    for keyword in call.keywords:
        name = keyword.arg or ""
        if name in filled:
            return False
        if name in positional[only:] or name in keyword_only:
            filled.add(name)
        elif args.kwarg is None:
            return False
    required += [a.arg for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is None]
    return all(name in filled for name in required)


def _module_name(path: str) -> str:
    pure = PurePosixPath(path)
    return pure.parent.name if pure.stem == "__init__" else pure.stem


def _python_calls(tree: ast.Module, here: bool, module: str, name: str):
    """Le chiamate che arrivano a `name` (funzione, `Classe.metodo` o costruttore)."""
    parts = name.split(".")
    if parts[-1] == "__init__" and len(parts) > 1:
        parts = parts[:-1]
    method = len(parts) > 1
    target = parts[-1]
    names = {target} if here and not method else set()
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            source = (node.module or "").split(".")[-1]
            for alias in node.names:
                if source == module and alias.name == parts[0]:
                    names.add(alias.asname or alias.name)
                if alias.name == module:
                    modules.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[-1] == module:
                    modules.add(alias.asname or alias.name)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and not method and func.id in names:
            yield node
        elif isinstance(func, ast.Attribute) and func.attr == target:
            owner = func.value
            dotted = ast.unparse(owner)
            if method or dotted in modules:
                yield node


def _bound(node) -> bool:
    """Vero se il primo parametro e' `self`/`cls` (metodo non statico)."""
    return not any(
        isinstance(item, ast.Name) and item.id == "staticmethod" for item in node.decorator_list
    )


def _breaks(old, new, call: ast.Call, method: bool) -> bool:
    """La chiamata si legava alla firma vecchia e non si lega piu' alla nuova (o sparita)."""
    if old is None:  # prima non era una funzione (classe o variabile tolta): nel dubbio si segnala
        return new is None or not _binds(new, call, method and _bound(new))
    if not _binds(old, call, method and _bound(old)):
        return False  # chiamata di un'altra cosa con lo stesso nome (`dict.get`)
    return new is None or not _binds(new, call, method and _bound(new))


def _callers(path, name, change, merged, snapshot, own, others) -> set[str]:
    """I chiamanti che il cambio di interfaccia di `path::name` lascia scoperti."""
    old, signature = change
    found: set[str] = set()
    short = name.split(".")[-2] if name.endswith(".__init__") else name.split(".")[-1]
    word = re.compile(rf"(?<![\w$]){re.escape(short)}\s*\(")
    python = path.endswith(PYTHON_SUFFIXES)
    what = f"`{name}` ({path}) cambia interfaccia"
    for caller, data in merged.items():
        if language_of(caller) == "" or (language_of(caller) == "python") != python:
            continue
        tree = _tree(data) if python else None
        if python:
            if tree is None:
                continue
            method = "." in name
            if signature is None and caller != path and _imports(tree, _module_name(path), name):
                found.add(f"`{name}` ({path}) sparisce ma {caller} la importa ancora.")
            for call in _python_calls(tree, caller == path, _module_name(path), name):
                if _breaks(old, signature, call, method):
                    found.add(f"{what} e {caller} la chiama ancora alla vecchia maniera.")
            # i chiamanti scritti dall'altra parte stanno gia' in `merged`: li giudica il legame
            continue
        if signature is not None and signature.same_params:
            continue  # stessi parametri: i chiamanti restano validi
        calls = len(word.findall(data.decode("utf-8", "replace")))
        declared = 1 if caller == path and name in symbol_texts(path, data) else 0
        if calls > declared and (caller not in own or signature is None):
            found.add(f"{what} e {caller} la usa senza essere aggiornato.")
        # chi sta dall'altra parte ha scritto il chiamante senza conoscere l'interfaccia nuova
        for other in others:
            if caller not in other or other[caller] is None:
                continue
            before = symbol_texts(caller, snapshot.get(caller))
            mine = symbol_texts(caller, own.get(caller))
            for symbol, text in symbol_texts(caller, other[caller]).items():
                if symbol == name or before.get(symbol) == text or mine.get(symbol) == text:
                    continue
                if word.search(text):
                    found.add(f"{what} mentre l'altra proposta la usa in {caller}.")
    return found


def _imports(tree: ast.Module, module: str, name: str) -> bool:
    return any(
        isinstance(node, ast.ImportFrom)
        and (node.module or "").split(".")[-1] == module
        and any(alias.name == name for alias in node.names)
        for node in ast.walk(tree)
    )


def _bound_names(tree: ast.Module) -> tuple[set[str], set[str]]:
    """(nomi di modulo: import, funzioni, classi e variabili; tutto cio' che il file definisce)."""
    top: set[str] = set()
    anywhere: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = {(a.asname or a.name).split(".")[0] for a in node.names}
            top |= names
            anywhere |= names
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            anywhere.add(node.name)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            anywhere.add(node.id)
        elif isinstance(node, ast.arg):
            anywhere.add(node.arg)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            top.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            top |= {
                n.id
                for n in ast.walk(node)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
            }
    return top, anywhere


def _lost_names(path: str, candidate: bytes, versions: list) -> set[str]:
    tree = _tree(candidate)
    if tree is None:
        return set()
    known: set[str] = set()
    for data in versions:
        old = _tree(data) if data is not None else None
        if old is not None:
            known |= _bound_names(old)[0]
    bound = _bound_names(tree)[1]
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    return {f"{path} usa `{name}` ma non c'e' piu'." for name in (used & known) - bound}
