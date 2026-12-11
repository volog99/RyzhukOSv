"""S02: le chiamate verso i modelli passano solo da moduli che usano la porta dei costi.

Prova d'architettura (AST, senza rete): ogni funzione di `ryzhuk_os/` che chiama
`providers.run`, `httpx` (post, get, request, stream, Client...), `safe_http` o
`urlopen`, anche sotto un altro nome, deve aprire la porta dei costi
(`cost_governor.guard`, `Metered`, `_metered_run`), oppure stare in una delle
liste chiuse qui sotto con il motivo. Le liste sono chiuse: una voce che non serve piu' fa fallire
il test, cosi' non restano eccezioni dimenticate.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "ryzhuk_os"

# Moduli che fanno chiamate di rete ma non verso un modello a pagamento.
EXEMPT = {
    "a2a.py": "agente esterno A2A: gira sui suoi conti, nessuna chiave nostra",
    "alerts.py": "avvisi verso webhook e ntfy, nessun modello",
    "assistant_proxy.py": "inoltra al Ryzhuk Assistant locale, che governa le proprie chiamate",
    "channels.py": "API dei bot Telegram, nessun modello",
    "cli.py": "la riga di comando parla con la plancia locale",
    "connectors.py": "server MCP via HTTP, strumenti e non modelli",
    "local_team.py": "Ollama locale, gratuito",
    "marketplace_discovery.py": "catalogo del marketplace, nessun modello",
    "marketplace_installer.py": "scarica pacchetti del marketplace, nessun modello",
    "mirofish_tool.py": "servizio MiroFish esterno di simulazione, nessun modello",
    "model_lab/eval_golden.py": "valutazione su Ollama locale, gratuito",
    "openapi.py": "scarica la specifica OpenAPI di uno strumento",
    "openrouter_sync.py": "legge il catalogo dei modelli, nessuna chiamata a pagamento",
    "parsers.py": "scarica una pagina da leggere, nessun modello",
    "pricing.py": "aggiorna il listino dei prezzi, nessun modello",
    "providers.py": "il trasporto stesso: lo governa chi chiama providers.run",
    "remote_adapters.py": "calcolo remoto sotto RemoteComputeLease, nessun modello",
    "role_eval.py": "valutazione dei ruoli su Ollama locale, gratuito",
    "safe_http.py": "trasporto con controllo della destinazione: lo governa chi lo usa",
    "shell.py": "controllo che il server locale risponda",
    "sso.py": "scambio dei token SSO, nessun modello",
    "telemetry.py": "esporta le tracce OTLP, nessun modello",
}

# Funzioni senza porta in moduli governati, con il motivo.
FUNCTION_EXEMPT = {
    "embeddings.py:ollama_embedder.embed": "Ollama locale, gratuito",
    "provider_executor.py:ProviderExecutor._post": (
        "trasporto: lo chiamano solo _openai_compatible e _anthropic, dentro il Metered di _request"
    ),
}

# Buchi noti, con la tappa che li chiude. Restano visibili finche' non spariscono.
PENDING = {
    "assistant_adapter.py": "S03: providers.run dell'adattatore verso l'Assistant",
    "cloud_bridge.py": "S21: gateway LiteLLM opzionale, spento di base (oltre a Vault)",
}

GATE_NAMES = {"guard", "Metered"}
# `hub._metered_run` apre la porta per la chiamata che riceve (una lambda).
# `hub._governor_check` chiama `cost_governor.guard` e tiene la riserva.
GATE_HELPERS = {"_metered_run", "_governor_check"}
HTTPX_CALLS = {
    "post",
    "get",
    "put",
    "patch",
    "delete",
    "request",
    "stream",
    "Client",
    "AsyncClient",
}
SAFE_HTTP_CALLS = {"post", "get", "request", "stream"}


def _aliases(tree: ast.AST) -> dict[str, set[str]]:
    """I nomi locali di httpx, safe_http e providers (`import httpx as h`, `from httpx import post`)."""
    modules = {"httpx": {"httpx"}, "safe_http": {"safe_http"}, "providers": {"providers"}}
    functions: dict[str, set[str]] = {"httpx": set(), "safe_http": set(), "providers": set()}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in modules:
                    modules[alias.name].add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom):
            source = (node.module or "").rsplit(".", 1)[-1]
            for alias in node.names:
                if alias.name in modules:  # from . import safe_http as s
                    modules[alias.name].add(alias.asname or alias.name)
                elif source in functions:  # from httpx import post
                    functions[source].add(alias.asname or alias.name)
    return {**{key + ".": names for key, names in modules.items()}, **functions}


def _network_call(node: ast.Call, names: dict[str, set[str]]) -> str:
    func = node.func
    if isinstance(func, ast.Attribute):
        owner = func.value.id if isinstance(func.value, ast.Name) else ""
        if owner in names["providers."] and func.attr == "run":
            return "providers.run"
        if owner in names["httpx."] and func.attr in HTTPX_CALLS:
            return "httpx." + func.attr
        if owner in names["safe_http."] and func.attr in SAFE_HTTP_CALLS:
            return "safe_http." + func.attr
        if func.attr == "urlopen":
            return "urlopen"
    elif isinstance(func, ast.Name):
        if func.id == "urlopen":
            return "urlopen"
        for source in ("httpx", "safe_http", "providers"):
            if func.id in names[source]:
                return f"{source}.{func.id}"
    return ""


def _network_calls(tree: ast.AST) -> list[str]:
    names = _aliases(tree)
    return [
        call
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and (call := _network_call(node, names))
    ]


def _is_gate(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    func = node.func
    if func.attr in GATE_HELPERS:
        return True
    return (
        func.attr in GATE_NAMES
        and isinstance(func.value, ast.Name)
        and func.value.id == "cost_governor"
    )


def _uses_the_gate(tree: ast.AST) -> bool:
    """Una chiamata a `cost_governor.guard`, `cost_governor.Metered` o `_metered_run`.

    Solo la forma qualificata: una funzione locale di nome `guard` (come il
    controllo della VRAM di `local_team`) non e' la porta dei costi.
    """
    return any(_is_gate(node) for node in ast.walk(tree))


def _ungoverned_functions(tree: ast.AST) -> dict[str, list[str]]:
    """Funzione -> chiamate di rete, per ogni funzione che chiama la rete senza porta.

    Conta la funzione con nome piu' interna che contiene la chiamata (una
    lambda conta come la funzione che la scrive): la porta deve stare li'.
    Le chiamate fuori da ogni funzione valgono per `<modulo>`.
    """
    names = _aliases(tree)
    found: dict[str, list[str]] = {}

    def visit(node: ast.AST, scope: str, scope_node: ast.AST) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = child.name if scope == "<modulo>" else f"{scope}.{child.name}"
                visit(child, inner, child if not isinstance(child, ast.ClassDef) else scope_node)
                continue
            if isinstance(child, ast.Call) and (call := _network_call(child, names)):
                if scope == "<modulo>" or not _uses_the_gate(scope_node):
                    found.setdefault(scope, []).append(call)
            visit(child, scope, scope_node)

    visit(tree, "<modulo>", tree)
    return found


def _modules() -> dict[str, ast.AST]:
    return {
        path.relative_to(PACKAGE).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(PACKAGE.rglob("*.py"))
    }


# S16a: le CLI degli agenti esterni (abbonamenti o chiavi di terzi) si avviano
# solo dal driver S16b, che apre la porta dei costi. Un avvio diretto altrove,
# con il nome della CLI scritto nel codice, salterebbe contatore, ambiente
# minimo e freno.
EXTERNAL_CLIS = {"claude", "codex", "gemini", "copilot"}
EXTERNAL_CLI_DRIVER = "external_agent_driver.py"
PROCESS_CALLS = {
    "subprocess": {"run", "Popen", "call", "check_call", "check_output", "getoutput"},
    "os": {
        "system",
        "popen",
        "startfile",
        "spawnl",
        "spawnlp",
        "spawnv",
        "spawnvp",
        "execv",
        "execvp",
        "execl",
        "execlp",
    },
    "asyncio": {"create_subprocess_exec", "create_subprocess_shell"},
}


def _names_a_cli(text: str) -> bool:
    for token in text.replace('"', " ").replace("'", " ").split():
        stem = token.replace("\\", "/").rsplit("/", 1)[-1].split(".", 1)[0].casefold()
        if stem in EXTERNAL_CLIS:
            return True
    return False


def _process_aliases(tree: ast.AST) -> tuple[dict[str, str], dict[str, str]]:
    """Nomi locali dei moduli di processo e delle loro funzioni di avvio.

    `import subprocess as sp` -> {"sp": "subprocess"}; `from subprocess import Popen as P`
    -> {"P": "subprocess.Popen"}. Stessa idea di `_aliases`, per i moduli di processo.
    """
    modules = {name: name for name in PROCESS_CALLS}
    functions: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name in PROCESS_CALLS:
                    modules[alias.asname or alias.name] = alias.name
        elif isinstance(node, ast.ImportFrom) and (node.module or "") in PROCESS_CALLS:
            for alias in node.names:
                if alias.name in PROCESS_CALLS[node.module or ""]:
                    functions[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return modules, functions


def _starts_a_process(node: ast.Call, modules: dict[str, str], functions: dict[str, str]) -> bool:
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in functions
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        module = modules.get(func.value.id, "")
        return func.attr in PROCESS_CALLS.get(module, set())
    return False


def _scopes(tree: ast.AST):
    """(nome, nodi propri): il modulo e ogni funzione, senza le funzioni annidate."""
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)

    def own(body: list, prefix: str):
        mine: list[ast.AST] = []
        nested: list = []
        stack = [(node, prefix) for node in body]
        while stack:
            node, where = stack.pop()
            if isinstance(node, functions):
                nested.append((where + node.name, node))
                continue
            if isinstance(node, ast.ClassDef):
                stack.extend((child, f"{where}{node.name}.") for child in node.body)
                continue
            mine.append(node)
            stack.extend((child, where) for child in ast.iter_child_nodes(node))
        return mine, nested

    pending = [("<modulo>", getattr(tree, "body", []))]
    while pending:
        name, body = pending.pop()
        # la docstring non e' codice: «lancia Claude Code» in una spiegazione non conta
        if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        mine, nested = own(body, "" if name == "<modulo>" else name + ".")
        yield name, mine
        pending.extend((child, node.body) for child, node in nested)


def _cli_constants(tree: ast.AST) -> set[str]:
    """Costanti del modulo con il nome di una CLI nel valore (`CLI = ["codex"]`, `NOME = "claude"`).

    S16b, LOW di S16a: una funzione che avvia un processo con una costante del modulo
    sfuggiva al controllo, che guardava solo i letterali dentro la funzione.
    """
    names: set[str] = set()
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if not any(
            isinstance(n, ast.Constant) and isinstance(n.value, str) and _names_a_cli(n.value)
            for n in ast.walk(value)
        ):
            continue
        for target in targets:
            names.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
    return names


def _cli_launches(tree: ast.AST) -> list[str]:
    """Funzioni (o il corpo del modulo) con un avvio di processo e un letterale con una CLI.

    Il letterale puo' stare ovunque nella funzione (`argv = ["codex"]` e poi `Popen(argv)`)
    o in una costante del modulo letta dalla funzione (`CLI = ["codex"]`); l'avvio si
    riconosce anche con alias (`import subprocess as sp`, `from subprocess import Popen`).
    """
    modules, functions = _process_aliases(tree)
    constants = _cli_constants(tree)
    found = []
    for name, nodes in _scopes(tree):
        starts = any(
            isinstance(n, ast.Call) and _starts_a_process(n, modules, functions) for n in nodes
        )
        if not starts:
            continue
        if any(
            (isinstance(n, ast.Constant) and isinstance(n.value, str) and _names_a_cli(n.value))
            or (isinstance(n, ast.Name) and n.id in constants)
            for n in nodes
        ):
            found.append(name)
    return sorted(found)


class CostArchitectureTests(unittest.TestCase):
    def setUp(self):
        self.modules = _modules()

    def test_every_call_to_a_model_passes_through_the_gate(self):
        """Per funzione: quella che chiama la rete apre anche la porta dei costi."""
        ungoverned = {}
        for name, tree in self.modules.items():
            if name in EXEMPT or name in PENDING:
                continue
            for function, calls in _ungoverned_functions(tree).items():
                if f"{name}:{function}" not in FUNCTION_EXEMPT:
                    ungoverned[f"{name}:{function}"] = sorted(set(calls))
        self.assertEqual(ungoverned, {}, "chiamate di rete fuori dalla porta dei costi")

    def test_the_function_list_is_closed(self):
        for key in FUNCTION_EXEMPT:
            with self.subTest(function=key):
                module, function = key.split(":", 1)
                self.assertNotIn(module, {**EXEMPT, **PENDING})
                self.assertIn(module, self.modules, "voce per un modulo che non esiste piu'")
                self.assertIn(
                    function,
                    _ungoverned_functions(self.modules[module]),
                    "funzione senza chiamate o gia' governata: togli la voce",
                )

    def test_the_lists_are_closed(self):
        for name in {**EXEMPT, **PENDING}:
            with self.subTest(module=name):
                self.assertIn(name, self.modules, "voce per un modulo che non esiste piu'")
                tree = self.modules[name]
                self.assertTrue(_network_calls(tree), "voce per un modulo senza chiamate")
                self.assertFalse(_uses_the_gate(tree), "modulo gia' governato: togli la voce")
        self.assertFalse(set(EXEMPT) & set(PENDING))

    def test_nobody_imports_run_around_the_providers_module(self):
        """Un `from .providers import run` sfuggirebbe al controllo sopra."""
        for name, tree in self.modules.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("providers"):
                    with self.subTest(module=name):
                        self.assertNotIn("run", {alias.name for alias in node.names})

    def test_the_governed_callers_are_the_expected_ones(self):
        """I cinque buchi di S02 e l'hub chiamano davvero la porta dei costi."""
        for name in (
            "server.py",
            "hub.py",
            "mission.py",
            "completion.py",
            "embeddings.py",
            "external_engines.py",
            "provider_executor.py",
        ):
            with self.subTest(module=name):
                self.assertTrue(_uses_the_gate(self.modules[name]))

    def test_the_scanner_sees_the_patterns(self):
        sample = ast.parse(
            "providers.run(a)\nhttpx.post(u)\nhttpx.Client()\n"
            "urllib.request.urlopen(r)\nurlopen(r)\nother.run(x)\n"
            "httpx.request('GET', u)\nhttpx.stream('GET', u)\nhttpx.get(u)\n"
            "safe_http.post(u)\nsafe_http.get(u)\nhttpx.HTTPError\n"
        )
        self.assertEqual(
            _network_calls(sample),
            [
                "providers.run",
                "httpx.post",
                "httpx.Client",
                "urlopen",
                "urlopen",
                "httpx.request",
                "httpx.stream",
                "httpx.get",
                "safe_http.post",
                "safe_http.get",
            ],
        )
        aliased = ast.parse(
            "import httpx as h\nfrom httpx import post as send\n"
            "from . import safe_http as sh\nfrom . import providers as pv\n"
            "h.get(u)\nsend(u)\nsh.post(u)\npv.run(a)\n"
        )
        self.assertEqual(
            _network_calls(aliased),
            ["httpx.get", "httpx.send", "safe_http.post", "providers.run"],
        )
        self.assertTrue(_uses_the_gate(ast.parse("cost_governor.guard(s, r)")))
        self.assertTrue(_uses_the_gate(ast.parse("with cost_governor.Metered(s, r): pass")))
        self.assertFalse(_uses_the_gate(ast.parse("def guard(tag): pass\nguard('m')")))
        self.assertFalse(_uses_the_gate(ast.parse("x = 1")))

    def test_the_gate_counts_in_the_function_that_calls(self):
        """Una porta in un'altra funzione dello stesso modulo non basta."""
        tree = ast.parse(
            "def governed():\n"
            "    with cost_governor.Metered(s, r) as m:\n"
            "        m.usage = providers.run(a)\n"
            "def loose():\n"
            "    return httpx.post(u)\n"
            "class C:\n"
            "    def m(self):\n"
            "        return self._metered_run(w, t, lambda: providers.run(a))\n"
            "    def n(self):\n"
            "        return providers.run(a)\n"
            "httpx.get(u)\n"
        )
        self.assertEqual(
            _ungoverned_functions(tree),
            {"loose": ["httpx.post"], "C.n": ["providers.run"], "<modulo>": ["httpx.get"]},
        )

    def test_external_clis_start_only_from_the_driver(self):
        """S16a: `claude`, `codex`, `gemini` o `copilot` in un avvio di processo solo nel driver."""
        found = {
            name: lines
            for name, tree in self.modules.items()
            if name != EXTERNAL_CLI_DRIVER and (lines := _cli_launches(tree))
        }
        self.assertEqual(found, {}, "avvio diretto di una CLI esterna fuori dal driver")

    def test_the_external_cli_driver_uses_the_cost_gate(self):
        driver = self.modules.get(EXTERNAL_CLI_DRIVER)
        if driver is None:
            self.skipTest("il driver arriva con S16b")
        self.assertTrue(
            _uses_the_gate(driver), "il driver delle CLI esterne apre la porta dei costi"
        )

    def test_the_cli_scanner_sees_the_patterns(self):
        sample = ast.parse(
            "import subprocess as sp\n"
            "from subprocess import Popen\n"
            "from os import system as sistema\n"
            "def a():\n"
            "    subprocess.run(['claude', '-p'])\n"
            "def b():\n"
            "    subprocess.Popen('codex exec', shell=True)\n"
            "def c():\n"
            "    os.system('C:/tools/gemini.cmd --x')\n"
            "def d():\n"
            "    asyncio.create_subprocess_exec('npx', '@github/copilot')\n"
            "def e():\n"
            "    subprocess.run(args=['claude'])\n"
            "def f():\n"
            "    argv = ['codex', 'exec']\n"
            "    return sp.run(argv)\n"
            "def g():\n"
            "    return Popen(['gemini'])\n"
            "def h():\n"
            "    sistema('copilot -p')\n"
            "class K:\n"
            "    def m(self):\n"
            "        cli = 'claude'\n"
            "        def inner():\n"
            "            return 1\n"
            "        return sp.Popen([cli])\n"
            "def ok_git():\n"
            "    '''Lancia Claude Code? No: questa e' solo la docstring.'''\n"
            "    subprocess.run(['git', 'status'])\n"
            "def ok_variabile(command):\n"
            "    subprocess.run(command)\n"
            "def ok_altro():\n"
            "    other.run(['claude'])\n"
            "def ok_nome_simile():\n"
            "    subprocess.run(['claudette'])\n"
            "def ok_separati():\n"
            "    nome = 'codex'\n"
            "    def lancia():\n"
            "        subprocess.run(['git'])\n"
            "    return nome, lancia\n"
            "def p():\n"
            "    pass\n"
            "sp.run(['codex'])\n"
        )
        self.assertEqual(
            _cli_launches(sample),
            ["<modulo>", "K.m", "a", "b", "c", "d", "e", "f", "g", "h"],
        )


class TestCliCostCounters(unittest.TestCase):
    """S17 (criteri 3 e 4): Codex, Gemini CLI e Copilot CLI in modo chiave API.

    Solo con un contatore in tempo reale; senza, la CLI e' bloccata, oppure parte dopo un
    `ask` del capo e paga tutta la riserva. Una `codex` finta (`tests/fakes/fake_codex.py`).
    """

    SECRET = "sk-finta-openai-333333333333333333333333"

    def setUp(self):
        import os
        import sys
        import tempfile
        from unittest import mock

        from ryzhuk_os import enclosure, external_agent_driver, sandbox
        from ryzhuk_os.gate import Gate
        from ryzhuk_os.store import Store

        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.project = base / "progetto"
        self.project.mkdir()
        (self.project / "leggimi.txt").write_text("progetto finto\n", encoding="utf-8")
        bin_dir = base / "bin"
        bin_dir.mkdir()
        fake = Path(__file__).parent / "fakes" / "fake_codex.py"
        if os.name == "nt":
            (bin_dir / "codex.bat").write_text(f'@"{sys.executable}" "{fake}" %*\r\n')
        else:
            launcher = bin_dir / "codex"
            launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n')
            launcher.chmod(0o755)
        keep = os.path.join(os.environ.get("SystemRoot", ""), "System32") if os.name == "nt" else ""
        path = os.pathsep.join(p for p in [str(bin_dir), keep, "/usr/bin", "/bin"] if p)
        patches = [
            mock.patch.object(enclosure, "ROOT", base / "plancia"),
            mock.patch.object(enclosure, "_base", lambda: base / "recinto"),
            mock.patch.object(sandbox, "available", lambda: False),
            mock.patch.dict(os.environ, {"PATH": path}),
        ]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        self.store = Store(base / "archivio" / "hub.sqlite3")
        self.gate = Gate(self.store, lambda _event: None)
        self.driver = external_agent_driver
        self.driver.install(approvals_url="")
        enclosure.install()
        self.addCleanup(enclosure.install)
        self.addCleanup(self.store.close)
        self.addCleanup(self.tmp.cleanup)

    def agent(self, **external) -> dict:
        options = {"accessMode": "api_key", "costCounter": "ccusage", "budgetUsd": 0.5}
        options.update(external)
        params = {"command": "codex", "cwd": str(self.project), "timeoutSeconds": 30}
        params["external"] = options
        return {"id": "c1", "name": "Codex", "kind": "terminal", "params": params}

    def run_cli(self, agent: dict, reservation=None):
        chunks: list = []
        with self.driver.working(self.gate, reservation):
            usage = self.driver.run_cli(
                agent, self.SECRET, "fai una prova", ["codex"], lambda t, *_: chunks.append(t)
            )
        return usage, "".join(chunks)

    def answer(self, approved: bool):
        import threading
        import time

        def respond() -> None:
            end = time.monotonic() + 20
            while time.monotonic() < end:
                waiting = self.gate.waiting()
                if waiting:
                    self.gate.answer(waiting[0]["id"], approved)
                    return
                time.sleep(0.02)

        thread = threading.Thread(target=respond, daemon=True)
        thread.start()
        return thread

    def assert_released(self, reservation) -> None:
        """La CLI non e' partita: la riserva e' chiusa senza spesa, il saldo non paga la stima."""
        from ryzhuk_os import cost_governor

        with self.assertRaises(cost_governor.CostGateError):
            cost_governor.settle(reservation, {})

    def test_no_cli_but_claude_code_has_a_real_time_counter(self):
        from ryzhuk_os.contracts.external_agent import ExternalCli

        for cli in (ExternalCli.CODEX, ExternalCli.GEMINI_CLI, ExternalCli.COPILOT_CLI):
            with self.subTest(cli=cli):
                self.assertEqual(self.driver.REALTIME_COUNTERS[cli], frozenset())

    def test_a_cli_without_real_time_counter_in_api_key_is_blocked(self):
        from unittest import mock

        agent = self.agent()
        reservation = self.driver.reserve(self.store, agent)
        self.assertEqual(reservation.decision, "allow")
        with mock.patch("subprocess.Popen") as spawn:
            with self.assertRaises(self.driver.DriverError) as raised:
                self.run_cli(agent, reservation)
        spawn.assert_not_called()
        self.assertIn("contatore in tempo reale", str(raised.exception))
        self.assert_released(reservation)

    def test_blocked_even_without_a_reservation(self):
        with self.assertRaises(self.driver.DriverError) as raised:
            self.run_cli(self.agent())
        self.assertIn("contatore in tempo reale", str(raised.exception))

    def test_pessimistic_charge_needs_the_owner_and_a_no_stops_it(self):
        agent = self.agent(pessimisticCharge=True)
        reservation = self.driver.reserve(self.store, agent)
        thread = self.answer(False)
        with self.assertRaises(self.driver.DriverError) as raised:
            self.run_cli(agent, reservation)
        thread.join(timeout=5)
        self.assertIn("addebito pessimistico", str(raised.exception))
        rows = [r for r in self.store.ledger.read(limit=50) if r.get("action") == "agenti_esterni"]
        self.assertIn("negato", [r["outcome"] for r in rows])
        self.assertFalse(list(Path(self.tmp.name).glob("recinto/**/leggimi.txt")))
        self.assert_released(reservation)

    def test_pessimistic_charge_approved_pays_the_whole_reservation(self):
        agent = self.agent(pessimisticCharge=True)
        reservation = self.driver.reserve(self.store, agent)
        thread = self.answer(True)
        usage, text = self.run_cli(agent, reservation)
        thread.join(timeout=5)
        self.assertIn("codex finta", text)
        self.assertNotIn(self.SECRET, text)
        self.assertGreater(usage["costUsd"], 0)
        self.assertEqual(usage["costUsd"], round(float(reservation.estimated_cost_usd), 6))
        self.assertTrue(usage["costDeclared"])
        rows = [r for r in self.store.ledger.read(limit=50) if r.get("action") == "agenti_esterni"]
        self.assertIn("approvato", [r["outcome"] for r in rows])

    def test_the_subscription_is_unchanged(self):
        agent = self.agent(accessMode="subscription", costCounter="none", budgetUsd=0)
        usage, text = self.run_cli(agent)
        self.assertIn("chiave ricevuta: no", text)
        self.assertNotIn("costUsd", usage)


if __name__ == "__main__":
    unittest.main()
