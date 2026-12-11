"""S16a, riga 5 della tabella privacy: nessun test apre la cartella `data/` del repo.

`data/` tiene l'archivio vero, il token della plancia, la chiave del vault e i
dati dell'utente. Un test che la apre (o che crea uno `Store()` senza percorso,
cioe' su `data/hub.sqlite3`) puo' leggere dati veri o sporcarli. La regola e'
un controllo sull'AST dei test: la cartella si raggiunge solo da una radice del
repo (`Path(__file__)...`, un `ROOT`/`PLANCIA` di un modulo, o un nome del
modulo di test legato a queste) unita a `"data"`. Le eccezioni sono un elenco
chiuso, `file:funzione` con il motivo; una voce che non serve piu' fa fallire il
test, cosi' l'elenco non cresce da solo.

Il secondo controllo guarda `server.py`: il token della plancia sta nella
cartella dati dell'istanza (quella dell'archivio), non in `data/` del repo.
"""

from __future__ import annotations

import ast
from pathlib import Path

TESTS = Path(__file__).resolve().parent
SERVER = TESTS.parent / "ryzhuk_os" / "server.py"

ROOT_ATTRIBUTES = {"ROOT", "PLANCIA", "REPO", "REPO_ROOT", "PROJECT_ROOT"}
# Chiamate che aprono o costruiscono un percorso: un argomento `"data/..."` relativo e'
# `data/` del repo (la suite gira dalla radice). `get("data")` e simili non contano.
PATH_CALLS = {
    "Path",
    "PurePath",
    "PosixPath",
    "WindowsPath",
    "PurePosixPath",
    "PureWindowsPath",
    "open",
    "connect",
    "join",
    "exists",
    "isdir",
    "isfile",
    "listdir",
    "scandir",
    "walk",
    "glob",
    "rmtree",
    "makedirs",
    "mkdir",
    "remove",
    "unlink",
    "copy",
    "copy2",
    "copyfile",
    "copytree",
    "move",
    "rename",
    "Store",
}

# Elenco chiuso: «file:funzione» (o «file:Classe» per il corpo di una classe)
# -> perche' e' accettabile.
EXCEPTIONS: dict[str, str] = {
    "test_ryzhuk_os.py:TestServerCaseDataIsolation": (
        "solo confronto: verifica che i file delle prove stiano fuori da data/, senza aprirla"
    ),
    "contracts/test_egress_forma.py:test_la_suite_non_guarda_il_repo_ne_la_sua_data": (
        "solo confronto: verifica che il filtro d'uscita dei test non punti a data/ vera"
    ),
    "test_guscio_browser.py:_golden_file_reale": (
        "debito: il server legge i golden file da division_bundle.ROOT/data; il file e' finto "
        "e addCleanup lo cancella. Si toglie quando division_bundle segue la cartella dati"
    ),
    "test_guscio_browser.py:_out_path_bundle": (
        "debito: l'export dei bundle va in division_bundle.ROOT/data; file finto cancellato "
        "da addCleanup. Si toglie quando division_bundle segue la cartella dati"
    ),
}


def _mentions_file(node: ast.AST) -> bool:
    return any(isinstance(n, ast.Name) and n.id == "__file__" for n in ast.walk(node))


def _is_root(node: ast.AST, names: set[str]) -> bool:
    if isinstance(node, ast.Name):
        return node.id in names or node.id in ROOT_ATTRIBUTES
    if isinstance(node, ast.Attribute) and node.attr in ROOT_ATTRIBUTES:
        return True
    return isinstance(node, (ast.Call, ast.Attribute, ast.Subscript)) and _mentions_file(node)


def _names_bound_to_roots(tree: ast.Module) -> set[str]:
    names: set[str] = set()
    changed = True
    while changed:
        changed = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and _is_root(node.value, names):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id not in names:
                        names.add(target.id)
                        changed = True
    return names


def _data_constants(tree: ast.Module) -> set[str]:
    """Costanti del modulo con un percorso relativo `data/...` (`DATA = "data"`): S16b, LOW di
    S16a, `BASE / DATA` o `open(DB)` sfuggivano al controllo, che guardava solo i letterali."""
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if _is_relative_data(value):
            names.update(t.id for t in targets if isinstance(t, ast.Name))
    return names


def _is_data(node: ast.AST, constants: frozenset[str] | set[str] = frozenset()) -> bool:
    if isinstance(node, ast.Name):
        return node.id in constants
    if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
        return False
    first = node.value.replace("\\", "/").lstrip("/").split("/")[0]
    return first.casefold() == "data"


def _is_relative_data(node: ast.AST, constants: frozenset[str] | set[str] = frozenset()) -> bool:
    """`"data"`, `"data/x"` o `f"data/{x}"`: relativo, quindi `data/` del repo se la cartella
    corrente e' il repo (come nella suite). `"/data"` e' un altro percorso."""
    if isinstance(node, ast.Name):
        return node.id in constants
    if isinstance(node, ast.JoinedStr) and node.values:
        node = node.values[0]
    if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
        return False
    text = node.value.replace("\\", "/")
    return not text.startswith("/") and text.split("/")[0].casefold() == "data"


def _relative_data_call(node: ast.Call, constants: frozenset[str] | set[str] = frozenset()) -> bool:
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    if name not in PATH_CALLS:
        return False
    values = [*node.args, *(k.value for k in node.keywords)]
    if name == "join":  # `join(radice, "data")` e' gia' l'altra regola; qui conta la testa
        values = values[:1]
    return any(_is_relative_data(value, constants) for value in values)


def _is_default_store(node: ast.Call) -> bool:
    func = node.func
    name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
    return name == "Store" and not node.args and not node.keywords


def _hits(path: Path) -> list[tuple[str, int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names = _names_bound_to_roots(tree)
    constants = _data_constants(tree)
    found: list[tuple[str, int, str]] = []

    def visit(node: ast.AST, function: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            function = node.name
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            if _is_data(node.right, constants) and _is_root(node.left, names):
                found.append((function, node.lineno, "radice del repo / 'data'"))
        if isinstance(node, ast.Call):
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "join"
                and len(node.args) >= 2
                and _is_root(node.args[0], names)
                and _is_data(node.args[1], constants)
            ):
                found.append((function, node.lineno, "os.path.join(radice, 'data')"))
            if _is_default_store(node):
                found.append((function, node.lineno, "Store() senza percorso"))
            elif _relative_data_call(node, constants):
                found.append((function, node.lineno, "percorso relativo 'data/...'"))
        for child in ast.iter_child_nodes(node):
            visit(child, function)

    visit(tree, "<modulo>")
    return found


def _all_hits() -> dict[str, list[str]]:
    hits: dict[str, list[str]] = {}
    for path in sorted(TESTS.rglob("*.py")):
        relative = path.relative_to(TESTS).as_posix()
        for function, line, what in _hits(path):
            hits.setdefault(f"{relative}:{function}", []).append(f"riga {line}: {what}")
    return hits


def test_nessun_test_apre_data_del_repo():
    hits = _all_hits()
    unexpected = {key: where for key, where in hits.items() if key not in EXCEPTIONS}
    assert not unexpected, (
        "test che aprono data/ del repo (usa tmp_path, o aggiungi un'eccezione con il motivo): "
        f"{unexpected}"
    )


def test_le_eccezioni_servono_ancora_e_hanno_un_motivo():
    hits = _all_hits()
    stale = [key for key in EXCEPTIONS if key not in hits]
    assert not stale, f"eccezioni che non servono piu': togli {stale}"
    assert all(reason.strip() for reason in EXCEPTIONS.values())


def test_la_regola_riconosce_i_casi(tmp_path: Path):
    sample = tmp_path / "test_finto.py"
    sample.write_text(
        "from pathlib import Path\n"
        "import os\n"
        "BASE = Path(__file__).resolve().parents[1]\n"
        "def test_a():\n"
        "    return BASE / 'data' / 'hub.sqlite3'\n"
        "def test_b(egress):\n"
        "    return egress.PLANCIA / 'data'\n"
        "def test_c():\n"
        "    return os.path.join(BASE, 'data/x.db')\n"
        "def test_d(Store):\n"
        "    return Store()\n"
        "def test_e(tmp_path):\n"
        "    return tmp_path / 'data', BASE / 'docs', Store(tmp_path / 'h.db')\n"
        "def test_f():\n"
        "    return Path('data') / 'behavior' / 'x.json'\n"
        "def test_g():\n"
        "    return open('data/hub.sqlite3')\n"
        "def test_h(sqlite3, x):\n"
        "    return sqlite3.connect(f'data/{x}.db')\n"
        "def test_i():\n"
        "    return os.path.join('data', 'x'), os.path.exists('data\\\\x')\n"
        "def test_l(body, Path):\n"
        "    return body.get('data'), Path('/data/x'), Path('docs/data'), open('dati.txt')\n"
        "DATA = 'data'\n"
        "DB: str = 'data/hub.sqlite3'\n"
        "DOCS = 'docs'\n"
        "def test_m():\n"
        "    return BASE / DATA\n"
        "def test_n():\n"
        "    return open(DB)\n"
        "def test_o(tmp_path):\n"
        "    return tmp_path / DATA, BASE / DOCS, open(DOCS)\n",
        encoding="utf-8",
    )
    assert [function for function, _, _ in _hits(sample)] == [
        "test_a",
        "test_b",
        "test_c",
        "test_d",
        "test_f",
        "test_g",
        "test_h",
        "test_i",
        "test_i",
        "test_m",
        "test_n",
    ]


def _module_assignments(tree: ast.Module) -> dict[str, tuple[int, ast.AST]]:
    found: dict[str, tuple[int, ast.AST]] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id not in found:
                    found[target.id] = (node.lineno, node.value)
    return found


def test_il_token_segue_la_cartella_dati_dell_istanza():
    tree = ast.parse(SERVER.read_text(encoding="utf-8"))
    assigned = _module_assignments(tree)
    store_line, _ = assigned["STORE"]
    token_file_line, token_file = assigned["TOKEN_FILE"]
    token_line, _ = assigned["TOKEN"]
    assert store_line < token_file_line < token_line
    assert not any(_is_data(n) for n in ast.walk(token_file))
    assert any(
        isinstance(n, ast.Name) and n.id in {"STORE", "DATA_DIR"} for n in ast.walk(token_file)
    )
