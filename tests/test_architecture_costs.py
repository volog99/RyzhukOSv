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


def _cli_launches(tree: ast.AST) -> list[int]:
    """Righe con un avvio di processo che nomina una CLI esterna in un letterale."""
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        owner = node.func.value
        owner_name = owner.id if isinstance(owner, ast.Name) else ""
        if node.func.attr not in PROCESS_CALLS.get(owner_name, set()):
            continue
        literals = [
            n.value
            for arg in [*node.args, *(k.value for k in node.keywords)]
            for n in ast.walk(arg)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        ]
        if any(_names_a_cli(text) for text in literals):
            lines.append(node.lineno)
    return lines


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
            "subprocess.run(['claude', '-p'])\n"
            "subprocess.Popen('codex exec', shell=True)\n"
            "os.system('C:/tools/gemini.cmd --x')\n"
            "asyncio.create_subprocess_exec('npx', '@github/copilot')\n"
            "subprocess.run(args=['claude'])\n"
            "subprocess.run(['git', 'status'])\n"
            "subprocess.run(command)\n"
            "other.run(['claude'])\n"
            "subprocess.run(['claudette'])\n"
        )
        self.assertEqual(_cli_launches(sample), [1, 2, 3, 4, 5])


if __name__ == "__main__":
    unittest.main()
