"""Scansione meccanica delle uscite di ryzhuk_os/ (solo stdlib, ast).

Uso: python -I scansione_uscite.py <radice ryzhuk_os> [--md] [--web]
Una riga per ogni chiamata (o riferimento a windll) che, risolti gli alias degli
import e le assegnazioni semplici (x = primitiva(...), self.x = ...), cade in una
primitiva dell'elenco PRIMITIVE. La stessa lista e' quella del test AST di PG0.
Limiti (dichiarati, non risolti): oggetti che passano tra moduli o tra funzioni
(valore di ritorno, argomento), getattr/stringhe come nomi, codice eseguito da
eval/exec, estensioni C e programmi lanciati da altri programmi. Vedi i limiti in docs/superpowers/specs/2026-12-09-progetti-uscite.md.
"""

import ast
import os
import re
import sys

# Primitive di uscita: prefisso del nome risolto (con punti). Chi lo estende lo fa qui.
PRIMITIVE = (
    "subprocess",
    "os.system",
    "os.startfile",
    "os.popen",
    "os.exec*",
    "os.spawn*",
    "os.posix_spawn*",
    "asyncio.create_subprocess_*",
    "asyncio.subprocess.create_subprocess_*",
    "asyncio.open_connection",
    "multiprocessing.connection",
    "logging.handlers.SMTPHandler",
    "logging.handlers.HTTPHandler",
    "logging.handlers.SocketHandler",
    "logging.handlers.DatagramHandler",
    "logging.handlers.SysLogHandler",
    "pty",
    "winpty",
    "pexpect",
    "urllib",
    "http.client",
    "socket",
    "ssl",
    "smtplib",
    "imaplib",
    "poplib",
    "ftplib",
    "telnetlib",
    "xmlrpc",
    "webbrowser",
    "requests",
    "httpx",
    "aiohttp",
    "urllib3",
    "websockets",
    "websocket",
    "paramiko",
    "grpc",
    "ctypes",
    "windll",
    "win32api",
    "win32gui",
    "win32clipboard",
    "win32con",
    "pyautogui",
    "pyperclip",
    "pynput",
    "keyboard",
    "mouse",
    "win32com",
    "pythoncom",
    "comtypes",
    "openai",
    "anthropic",
    "litellm",
    "ollama",
    "google.generativeai",
    "google.genai",
    "mistralai",
    "cohere",
    "groq",
    "together",
    "boto3",
    "playwright",
    "importlib.import_module",
    "__import__",
)
# Metodi che mandano dati a un processo, riconosciuti per nome sul percorso
SUFFISSI = (".stdin.write", ".stdin.writelines", ".communicate")


def dotted(n):
    parts = []
    while isinstance(n, ast.Attribute):
        parts.append(n.attr)
        n = n.value
    if isinstance(n, ast.Name):
        parts.append(n.id)
    elif isinstance(n, ast.Call):
        inner = dotted(n.func)
        if inner is None:
            return None
        parts.append(inner + "()")
    else:
        return None
    return ".".join(reversed(parts))


# Escluse perche' solo stringhe, senza rete: urllib.parse, urllib.error
ESCLUSE = ("urllib.parse", "urllib.error", "ctypes.wintypes")
# ctypes conta solo se si arriva a una libreria nativa
CTYPES_NATIVO = (
    "windll",
    "oledll",
    "WinDLL",
    "OleDLL",
    "CDLL",
    "PyDLL",
    "cdll",
    "pydll",
    "LoadLibrary",
)
# Metodi che, chiamati su un oggetto nato da una primitiva, mandano o eseguono
INVIO = {
    "write",
    "writelines",
    "send",
    "sendall",
    "sendto",
    "send_message",
    "sendmail",
    "post",
    "put",
    "patch",
    "request",
    "stream",
    "communicate",
    "exec_command",
    "fill",
    "type",
    "press",
    "click",
    "goto",
    "evaluate",
    "spawn",
    "run",
    "start",
}


# Costanti ed eccezioni: riferimenti che non mandano nulla
PASSIVI = {
    "PIPE",
    "DEVNULL",
    "STDOUT",
    "TimeoutExpired",
    "SubprocessError",
    "CalledProcessError",
    "HTTPError",
    "ConnectError",
    "Response",
    "Timeout",
    "TimeoutException",
    "SOCK_STREAM",
    "gaierror",
    "HTTPStatusError",
    "RequestError",
    "user32",
    "gdi32",
    "kernel32",
    "crypt32",
    "shcore",
    "Request",
    "DecodeError",
}


# Per questi moduli un oggetto nato da una primitiva conta solo con un metodo di invio;
# per ctypes e per le librerie dei provider conta ogni metodo
FILTRA_CODA = {
    "subprocess",
    "httpx",
    "requests",
    "urllib",
    "urllib3",
    "aiohttp",
    "socket",
    "ssl",
    "smtplib",
    "playwright",
    "pty",
    "winpty",
    "asyncio",
}


def match(name):
    if not name:
        return None
    base = name.replace("()", "")
    if any(base == e or base.startswith(e + ".") for e in ESCLUSE):
        return None
    for p in PRIMITIVE:
        hit = (
            base.startswith(p[:-1]) if p.endswith("*") else (base == p or base.startswith(p + "."))
        )
        if not hit:
            continue
        if p == "ctypes" and not any(x in base.split(".") for x in CTYPES_NATIVO):
            return None
        # oggetto nato da una primitiva: conta solo il metodo di invio o la primitiva stessa
        if "()" in name and base.split(".")[0] in FILTRA_CODA:
            tail = name.rsplit("()", 1)[1]
            if (
                tail
                and tail.lstrip(".").split(".")[-1] not in INVIO
                and not any(tail.endswith(s) for s in SUFFISSI)
            ):
                return None
        return p
    return None


class Scan(ast.NodeVisitor):
    def __init__(self, path, modname):
        self.path = path
        self.modname = modname
        self.defs = set()
        self.interne = []  # (riga, nome risolto, funzione) di chiamate dentro ryzhuk_os
        self.alias = {}  # import: nome locale -> nome canonico
        self.local = [{}]  # assegnazioni, una per funzione
        self.attr = {}  # self.x per classe
        self.stack = []
        self.klass = []
        self.rows = []
        self.imports = []  # (riga, modulo assoluto, funzione): anche quelli dentro una funzione

    def lookup(self, head):
        if head.startswith("self.") and self.klass:
            return self.attr.get((self.klass[-1], head))
        for d in reversed(self.local):
            if head in d:
                return d[head]
        return self.alias.get(head)

    def resolve(self, name):
        if not name:
            return None
        parts = name.split(".")
        for i in range(len(parts), 0, -1):
            head = ".".join(parts[:i]).replace("()", "")
            hit = self.lookup(head)
            if hit:
                return ".".join([hit] + parts[i:])
        return name

    def where(self):
        return ".".join(self.stack) or "<modulo>"

    def add(self, node, canon, kind):
        self.rows.append((self.path, node.lineno, canon.replace("()", "(...)"), self.where(), kind))

    def setalias(self, key, canon):
        if key.startswith("self.") and self.klass:
            self.attr[(self.klass[-1], key)] = canon
        else:
            self.local[-1][key] = canon

    def visit_Import(self, node):
        for a in node.names:
            self.imports.append((node.lineno, a.name, self.where()))
            self.alias[a.asname or a.name.split(".")[0]] = (
                a.name if a.asname else a.name.split(".")[0]
            )
            if match(a.name):
                self.add(node, a.name + (" as " + a.asname if a.asname else ""), "import")

    def visit_ImportFrom(self, node):
        if node.level:
            pkg = self.modname.split(".")
            if not self.path.endswith("__init__.py"):
                pkg = pkg[:-1]
            pkg = pkg[: len(pkg) - (node.level - 1)]
            base = ".".join(pkg + ([node.module] if node.module else []))
            for a in node.names:
                self.alias[a.asname or a.name] = base + "." + a.name
            return
        self.imports.append((node.lineno, node.module or "", self.where()))
        for a in node.names:
            canon = (node.module or "") + "." + a.name
            self.alias[a.asname or a.name] = canon
            if match(canon):
                self.add(node, canon + (" as " + a.asname if a.asname else ""), "import")

    def visit_FunctionDef(self, node):
        self.stack.append(node.name)
        self.local.append({})
        self.generic_visit(node)
        self.local.pop()
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        self.stack.append(node.name)
        self.klass.append(node.name)
        self.generic_visit(node)
        self.klass.pop()
        self.stack.pop()

    def bind(self, target, value):
        key = dotted(target)
        if not key:
            return
        is_call = isinstance(value, ast.Call)
        val = self.resolve(dotted(value.func if is_call else value))
        if val and match(val):
            self.setalias(key, val + ("()" if is_call else ""))

    def visit_Assign(self, node):
        for t in node.targets:
            self.bind(t, node.value)
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.bind(node.target, node.value)
        self.generic_visit(node)

    def visit_With(self, node):
        for it in node.items:
            if it.optional_vars is not None:
                self.bind(it.optional_vars, it.context_expr)
        self.generic_visit(node)

    visit_AsyncWith = visit_With

    def visit_Call(self, node):
        name = self.resolve(dotted(node.func))
        reported = False
        if name in ("importlib.import_module", "__import__") and node.args:
            arg = node.args[0]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                self.imports.append((node.lineno, arg.value, self.where()))
        if name and match(name):
            self.add(node, name, "chiamata")
            reported = True
        elif name and any(s in name for s in SUFFISSI) and "()" in name:
            self.add(node, name, "metodo su processo")
            reported = True
        if name and not reported:
            if name.startswith("ryzhuk_os."):
                self.interne.append((node.lineno, name, self.where()))
            elif name.split(".")[0] in self.defs and self.lookup(name.split(".")[0]) is None:
                self.interne.append((node.lineno, self.modname + "." + name, self.where()))
        f = node.func
        if reported and dotted(f) is not None and "()" not in dotted(f):
            pass  # il nome e' una catena pura: niente da visitare dentro
        else:
            self.visit(f)
        for a in node.args:
            self.visit(a)
        for k in node.keywords:
            self.visit(k.value)

    def visit_Attribute(self, node):
        name = self.resolve(dotted(node))
        if name and match(name) and "()" not in name:
            if name.split(".")[-1] not in PASSIVI:
                self.add(node, name, "riferimento")
            return
        self.generic_visit(node)

    def visit_Name(self, node):
        name = self.resolve(node.id)
        if name != node.id and match(name) and "()" not in name:
            self.add(node, name, "riferimento")


def scan_file(path, rel, modname):
    """Scansione di un solo file: l'oggetto `Scan` (righe, chiamate interne, import)."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    s = Scan(rel, modname)
    s.defs = {
        n.name
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    s.visit(tree)
    return s


def analizza(root):
    """Righe, file illeggibili, chiamate interne (rel, mod, riga, nome, funzione) e import
    (rel, riga, modulo, funzione) di tutto `root`."""
    rows, errors, interne, imports = [], [], [], []
    for d, _, fs in os.walk(root):
        if "__pycache__" in d:
            continue
        for f in sorted(fs):
            if not f.endswith(".py"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, os.path.dirname(root)).replace(os.sep, "/")
            mod = rel[:-3].replace("/", ".")
            if mod.endswith(".__init__"):
                mod = mod[:-9]
            try:
                s = scan_file(p, rel, mod)
            except (SyntaxError, UnicodeDecodeError) as e:
                errors.append((rel, str(e)))
                continue
            rows.extend(s.rows)
            interne.extend((rel, mod) + i for i in s.interne)
            imports.extend((rel,) + i for i in s.imports)
    rows.extend(righe_indirette(interne, wrapper_pubblici(rows, interne)))
    rows = sorted(set(rows), key=lambda r: (r[0], r[1], r[2]))
    return rows, errors, interne, imports


def wrapper_pubblici(rows, interne):
    """Funzioni o classi di primo livello, senza underscore, che contengono (anche
    attraverso altri nomi dello stesso modulo) una chiamata a primitiva."""
    tutti = set()
    for r in rows:
        if r[4] == "chiamata":
            top = r[3].split(".")[0]
            if top != "<modulo>":
                tutti.add(os.path.splitext(r[0])[0].replace("/", ".") + "." + top)
    cresciuto = True
    while (
        cresciuto
    ):  # un nome di primo livello che ne chiama un altro con primitiva lo e' a sua volta
        cresciuto = False
        for rel, mod, line, name, fn in interne:
            top = fn.split(".")[0]
            if top == "<modulo>":
                continue
            for w in list(tutti):
                if (
                    (name == w or name.startswith(w + "."))
                    and name.rsplit(".", 1)[0].startswith(mod)
                    and (mod + "." + top) not in tutti
                    and w.startswith(mod + ".")
                ):
                    tutti.add(mod + "." + top)
                    cresciuto = True
    return {w for w in tutti if not w.rsplit(".", 1)[1].startswith("_")}


def righe_indirette(interne, wrapper):
    """Le chiamate da un altro modulo a un wrapper pubblico: righe di tipo «indiretta»."""
    out = []
    for rel, mod, line, name, fn in interne:
        for w in wrapper:
            if (name == w or name.startswith(w + ".")) and not w.startswith(mod + "."):
                out.append((rel, line, w, fn, "indiretta"))
    return out


def scan(root):
    rows, errors, _, _ = analizza(root)
    return rows, errors


# web/: uscite del navigatore verso host esterni (risorse caricate, fetch, EventSource, WebSocket con URL assoluto)
WEB_EST = re.compile(
    r"""(?:(?:href|src|action)\s*=\s*["']|url\(\s*["']?|@import\s+["']?|fetch\(\s*["'`]|EventSource\(\s*["'`]|WebSocket\(\s*["'`]|\.open\(\s*["'][A-Z]+["']\s*,\s*["'`])(?:https?:|wss?:)?//([A-Za-z0-9.-]+)"""
)
WEB_LOCALI = ("localhost", "127.0.0.1", "[::1]")
WEB_ESTENSIONI = (".html", ".htm", ".js", ".css", ".svg")


def scan_web(webdir):
    """Righe (file:riga, host, testo) di web/ che caricano o chiamano un host non locale. vendor/ incluso."""
    out = []
    for d, _, fs in os.walk(webdir):
        for f in sorted(fs):
            if not f.endswith(WEB_ESTENSIONI):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, os.path.dirname(os.path.dirname(webdir))).replace(os.sep, "/")
            for n, riga in enumerate(
                open(p, encoding="utf-8", errors="replace").read().splitlines(), 1
            ):
                for m in WEB_EST.finditer(riga):
                    host = m.group(1)
                    if host not in WEB_LOCALI and host != "w3.org" and not host.endswith(".w3.org"):
                        out.append((rel + ":%d" % n, host, riga.strip()[:100]))
    return out


def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else "ryzhuk_os")
    rows, errors = scan(root)
    md = "--md" in sys.argv
    for r in rows:
        print(
            ("| %s:%d | %s | %s | %s |" if md else "%s:%d\t%s\t%s\t%s")
            % (r[0], r[1], r[2], r[3], r[4])
        )
    print(
        "# righe: %d, file con righe: %d, file illeggibili: %d"
        % (len(rows), len({r[0] for r in rows}), len(errors))
    )
    for e in errors:
        print("# ILLEGGIBILE", *e)
    wd = os.path.join(root, "web")
    if os.path.isdir(wd) and "--web" in sys.argv:
        w = scan_web(wd)
        for r in w:
            print("WEB	%s	%s	%s" % r)
        print("# web: %d righe verso host esterni" % len(w))


if __name__ == "__main__":
    main()
