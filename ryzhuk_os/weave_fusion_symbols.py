"""Simboli di un file sorgente: il livello 2 «struttura» di SPEC 005 (S09).

Un simbolo e' un pezzo con nome (funzione, classe, metodo) e un intervallo di
righe `[start, end)` contate da 0. Chi chiama non sa quale parser c'e' sotto:

- Python: `ast` della libreria standard, sempre disponibile;
- JavaScript, TypeScript e TSX: Tree-sitter (`tree-sitter` +
  `tree-sitter-language-pack`, MIT, approvati dal capo l'08/12/2026);
- ogni altro linguaggio: nessun parser, quindi nessun simbolo (SPEC 005 §10:
  «`unsupported` porta a comportamento seriale»).

Tree-sitter qui non scarica niente: il language-pack prende le grammatiche
dalla rete alla prima richiesta, e una fusione non deve avere rete nascosta.
Si usa solo la grammatica gia' nella cache; se manca, il file e' «senza
parser» e il chiamante torna al comportamento seriale.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import PurePosixPath

# Estensione -> nome della grammatica del language-pack.
TREE_SITTER_LANGUAGES = {
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
}
PYTHON_SUFFIXES = (".py", ".pyi")
# Nodi con nome di primo livello (o dentro `export`) per JS/TS.
_JS_NAMED = {
    "function_declaration",
    "generator_function_declaration",
    "class_declaration",
    "abstract_class_declaration",
    "interface_declaration",
    "type_alias_declaration",
    "enum_declaration",
}
_JS_MEMBERS = {"method_definition", "method_signature", "public_field_definition"}


@dataclass(frozen=True)
class Symbol:
    qualname: str  # «f», «Classe», «Classe.metodo»
    start: int  # prima riga (0-based), decoratori compresi
    end: int  # riga dopo l'ultima (esclusa)


@dataclass(frozen=True)
class ParsedFile:
    """`symbols` e' None quando il file non si legge: serve il ripiego seriale."""

    language: str
    symbols: tuple[Symbol, ...] | None


def language_of(path: str) -> str:
    suffix = PurePosixPath(path.replace("\\", "/")).suffix.lower()
    if suffix in PYTHON_SUFFIXES:
        return "python"
    return TREE_SITTER_LANGUAGES.get(suffix, "")


def parse_symbols(path: str, text: str) -> ParsedFile:
    language = language_of(path)
    if language == "python":
        return ParsedFile(language, _python_symbols(text))
    if language:
        return ParsedFile(language, _tree_sitter_symbols(language, text))
    return ParsedFile("", None)


def parses_cleanly(path: str, text: str) -> bool:
    """Vero se il file e' leggibile dal suo parser (nessun errore di sintassi)."""
    return parse_symbols(path, text).symbols is not None


_BLOCKS = ("body", "orelse", "finalbody", "handlers")


def _target_names(node) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        return [name for item in node.elts for name in _target_names(item)]
    return []


def _python_symbols(text: str) -> tuple[Symbol, ...] | None:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    found: list[Symbol] = []

    def visit(body, prefix: str, module: bool) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                first = min([node.lineno] + [d.lineno for d in node.decorator_list])
                name = prefix + node.name
                found.append(Symbol(name, first - 1, node.end_lineno or node.lineno))
                if isinstance(node, ast.ClassDef):
                    visit(node.body, name + ".", False)
            elif module and isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    for name in _target_names(target):
                        found.append(
                            Symbol(prefix + name, node.lineno - 1, node.end_lineno or node.lineno)
                        )
            elif isinstance(node, (ast.If, ast.Try, ast.With, ast.AsyncWith, ast.For, ast.While)):
                for field in _BLOCKS:
                    for part in getattr(node, field, []):
                        visit(
                            part.body if isinstance(part, ast.ExceptHandler) else [part],
                            prefix,
                            module,
                        )

    visit(tree.body, "", True)
    return tuple(found)


def _tree_sitter_symbols(grammar: str, text: str) -> tuple[Symbol, ...] | None:
    parser = _cached_parser(grammar)
    if parser is None:
        return None
    root = parser.parse(text.encode("utf-8")).root_node
    if root.has_error:
        return None
    found: list[Symbol] = []
    for child in root.children:
        _js_collect(child, "", found, outer=child)
    return tuple(found)


def blank_comments(path: str, text: str) -> str | None:
    """Il testo JS/TS con i soli commenti (nodi del parser) fatti spazi, a capo tenuti; None se non si legge.

    Tiene il codice dopo `*/` e i `//` o `/*` dentro stringhe e template: li vede il parser, non un prefisso.
    """
    language = language_of(path)
    parser = _cached_parser(language) if language and language != "python" else None
    if parser is None:
        return None
    data = bytearray(text.encode("utf-8"))
    root = parser.parse(bytes(data)).root_node
    if root.has_error:
        return None
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type in ("comment", "html_comment"):
            for index in range(node.start_byte, node.end_byte):
                if data[index] not in (10, 13):
                    data[index] = 32
        else:
            stack.extend(node.children)
    return data.decode("utf-8")


_PARSERS: dict = {}


def _cached_parser(grammar: str):
    """Il parser dalla cache locale del language-pack; None se manca (mai rete)."""
    if grammar in _PARSERS:
        return _PARSERS[grammar]
    parser = None
    try:
        import tree_sitter
        import tree_sitter_language_pack as pack

        # getattr: nelle versioni del pack senza questa funzione il file va in serie, mai in rete
        cache_only = getattr(pack, "get_language_cache_only", None)
        if cache_only is not None:
            parser = tree_sitter.Parser(cache_only(grammar))
    except Exception:  # noqa: BLE001  libreria assente, grammatica non in cache o API diversa
        parser = None
    _PARSERS[grammar] = parser
    return parser


def _name(node) -> str:
    named = node.child_by_field_name("name")
    return named.text.decode("utf-8", "replace") if named is not None else ""


def _js_collect(node, prefix: str, found: list[Symbol], outer) -> None:
    kind = node.type
    if kind == "export_statement":
        inner = node.child_by_field_name("declaration")
        if inner is not None:
            _js_collect(inner, prefix, found, outer=node)
        return
    span = Symbol("", outer.start_point[0], outer.end_point[0] + 1)
    if kind in _JS_NAMED or (prefix and kind in _JS_MEMBERS):
        name = _name(node)
        if not name:
            return
        qual = prefix + name
        found.append(Symbol(qual, span.start, span.end))
        body = node.child_by_field_name("body")
        if kind in ("class_declaration", "abstract_class_declaration") and body is not None:
            for member in body.children:
                _js_collect(member, qual + ".", found, outer=member)
    elif kind in ("lexical_declaration", "variable_declaration") and not prefix:
        for declarator in node.children:
            if declarator.type == "variable_declarator":
                name = _name(declarator)
                if name:
                    found.append(Symbol(name, span.start, span.end))
