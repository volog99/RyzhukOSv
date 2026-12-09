"""S02: le chiamate verso i modelli passano solo da moduli che usano la porta dei costi.

Prova d'architettura (AST, senza rete): ogni modulo di `ryzhuk_os/` che chiama
`providers.run`, `httpx.post`, `httpx.Client` o `urlopen` deve chiamare
`cost_governor.guard` o `Metered`, oppure stare in una delle due liste chiuse qui
sotto con il motivo. Le liste sono chiuse: una voce che non serve piu' fa fallire
il test, cosi' non restano eccezioni dimenticate.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "ryzhuk_os"

# Moduli che fanno chiamate di rete ma non verso un modello a pagamento.
EXEMPT = {
    "alerts.py": "avvisi verso webhook e ntfy, nessun modello",
    "assistant_proxy.py": "inoltra al Ryzhuk Assistant locale, che governa le proprie chiamate",
    "channels.py": "API dei bot Telegram, nessun modello",
    "connectors.py": "server MCP via HTTP, strumenti e non modelli",
    "local_team.py": "Ollama locale, gratuito",
    "marketplace_discovery.py": "catalogo del marketplace, nessun modello",
    "marketplace_installer.py": "scarica pacchetti del marketplace, nessun modello",
    "mirofish_tool.py": "servizio MiroFish esterno di simulazione, nessun modello",
    "model_lab/eval_golden.py": "valutazione su Ollama locale, gratuito",
    "providers.py": "il trasporto stesso: lo governa chi chiama providers.run",
    "remote_adapters.py": "calcolo remoto sotto RemoteComputeLease, nessun modello",
    "role_eval.py": "valutazione dei ruoli su Ollama locale, gratuito",
    "safe_http.py": "trasporto con controllo della destinazione: lo governa chi lo usa",
    "shell.py": "controllo che il server locale risponda",
    "sso.py": "scambio dei token SSO, nessun modello",
    "telemetry.py": "esporta le tracce OTLP, nessun modello",
}

# Buchi noti, con la tappa che li chiude. Restano visibili finche' non spariscono.
PENDING = {
    "assistant_adapter.py": "S03: providers.run dell'adattatore verso l'Assistant",
    "cloud_bridge.py": "S21: gateway LiteLLM opzionale, spento di base (oltre a Vault)",
}

GATE_NAMES = {"guard", "Metered"}


def _network_calls(tree: ast.AST) -> list[str]:
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            owner = func.value.id if isinstance(func.value, ast.Name) else ""
            if (owner, func.attr) in {
                ("providers", "run"),
                ("httpx", "post"),
                ("httpx", "Client"),
            }:
                found.append(owner + "." + func.attr)
            elif func.attr == "urlopen":
                found.append("urlopen")
        elif isinstance(func, ast.Name) and func.id == "urlopen":
            found.append("urlopen")
    return found


def _uses_the_gate(tree: ast.AST) -> bool:
    """Una chiamata a `cost_governor.guard` o `cost_governor.Metered`.

    Solo la forma qualificata: una funzione locale di nome `guard` (come il
    controllo della VRAM di `local_team`) non e' la porta dei costi.
    """
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in GATE_NAMES
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "cost_governor"
        ):
            return True
    return False


def _modules() -> dict[str, ast.AST]:
    return {
        path.relative_to(PACKAGE).as_posix(): ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(PACKAGE.rglob("*.py"))
    }


class CostArchitectureTests(unittest.TestCase):
    def setUp(self):
        self.modules = _modules()

    def test_every_call_to_a_model_passes_through_the_gate(self):
        ungoverned = {
            name: sorted(set(calls))
            for name, tree in self.modules.items()
            if (calls := _network_calls(tree))
            and not _uses_the_gate(tree)
            and name not in EXEMPT
            and name not in PENDING
        }
        self.assertEqual(ungoverned, {}, "chiamate di rete fuori dalla porta dei costi")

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
        )
        self.assertEqual(
            _network_calls(sample),
            ["providers.run", "httpx.post", "httpx.Client", "urlopen", "urlopen"],
        )
        self.assertTrue(_uses_the_gate(ast.parse("cost_governor.guard(s, r)")))
        self.assertTrue(_uses_the_gate(ast.parse("with cost_governor.Metered(s, r): pass")))
        self.assertFalse(_uses_the_gate(ast.parse("def guard(tag): pass\nguard('m')")))
        self.assertFalse(_uses_the_gate(ast.parse("x = 1")))


if __name__ == "__main__":
    unittest.main()
