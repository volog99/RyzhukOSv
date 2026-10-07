"""API della nuova grafica (T-102): salute, pannello errori, modello attivo."""

from __future__ import annotations

import sys
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ryzhuk_os import ServerCase  # noqa: E402

from ryzhuk_os import alerts, grafica_api  # noqa: E402

ROUTES = ("/api/health", "/api/errors", "/api/models/active")


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def read(self) -> bytes:
        return self._body


class TestProbeOllama(unittest.TestCase):
    def setUp(self):
        grafica_api.clear_ollama_cache()
        self.addCleanup(grafica_api.clear_ollama_cache)

    def test_reachable_counts_models_and_is_cached_for_15_seconds(self):
        clock = [100.0]
        calls = []

        def opener(url, timeout):
            calls.append((url, timeout))
            return _FakeResponse(b'{"models": [{"name": "a"}, {"name": "b"}]}')

        first = grafica_api.probe_ollama(
            "http://x:1", now=lambda: clock[0], opener=opener
        )
        self.assertEqual(first[0], True)
        self.assertIn("2 modelli", first[1])
        clock[0] += 14.0
        grafica_api.probe_ollama("http://x:1", now=lambda: clock[0], opener=opener)
        self.assertEqual(len(calls), 1, "la cache dura 15 secondi")
        self.assertEqual(calls[0], ("http://x:1/api/tags", grafica_api.OLLAMA_TIMEOUT))
        clock[0] += 2.0
        grafica_api.probe_ollama("http://x:1", now=lambda: clock[0], opener=opener)
        self.assertEqual(len(calls), 2)

    def test_unreachable_is_reported_not_raised(self):
        def opener(url, timeout):
            raise urllib.error.URLError("rifiutata")

        ok, sentence = grafica_api.probe_ollama("http://x:2", opener=opener)
        self.assertFalse(ok)
        self.assertIn("non risponde", sentence)


class TestErrorsReport(unittest.TestCase):
    class Run:
        id = "abc123"
        nodes = {"n1": {"label": "Scrivi"}, "n2": {}}
        log = [
            {"node": "n1", "text": "fatto bene"},
            {"node": "n2", "error": "credenziale mancante"},
        ]

    def test_empty(self):
        report = grafica_api.errors_report({"items": []}, [], [])
        self.assertEqual(report, {"errors": [], "count": 0})

    def test_only_serious_alerts_and_unhealthy_components_and_failed_steps(self):
        health = {
            "items": [
                {
                    "component": "governor",
                    "label": "Governor",
                    "status": "healthy",
                    "detail": "ok",
                },
                {
                    "component": "ollama",
                    "label": "Ollama",
                    "status": "degraded",
                    "detail": "spento",
                },
                {
                    "component": "emergenza",
                    "label": "Arresto",
                    "status": "unavailable",
                    "detail": "x",
                },
            ]
        }
        alert_rows = [
            {
                "tipo": "budget",
                "testo": "Soglia superata\ndettaglio",
                "livello": "grave",
                "at": 1000.0,
            },
            {
                "tipo": "budget",
                "testo": "solo attenzione",
                "livello": "attenzione",
                "at": 2000.0,
            },
        ]
        report = grafica_api.errors_report(health, alert_rows, [self.Run()])
        by_id = {e["id"]: e for e in report["errors"]}
        self.assertEqual(report["count"], 4)
        self.assertEqual(
            [e["severity"] for e in report["errors"]],
            ["grave", "grave", "degradato", "flusso"],
        )
        alert = by_id["avviso-1000000-budget"]
        self.assertEqual(alert["title"], "Soglia superata")
        self.assertEqual(alert["log"], ["Soglia superata\ndettaglio"])
        self.assertEqual(alert["at"], "1970-01-01T00:16:40+00:00")
        self.assertEqual(alert["cause"], "")
        self.assertEqual(alert["impact"], "")
        self.assertEqual(by_id["salute-ollama"]["cause"], "spento")
        self.assertIn("Ollama", by_id["salute-ollama"]["suggestion"])
        self.assertEqual(by_id["salute-emergenza"]["severity"], "grave")
        flow = by_id["flusso-abc123-n2"]
        self.assertEqual(flow["cause"], "credenziale mancante")
        self.assertEqual(flow["log"], ["n1: fatto bene", "n2: credenziale mancante"])
        self.assertEqual(flow["suggestion"], "")
        for entry in report["errors"]:
            self.assertEqual(
                set(entry),
                {
                    "id",
                    "severity",
                    "source",
                    "title",
                    "cause",
                    "impact",
                    "suggestion",
                    "log",
                    "at",
                },
            )


class TestGraficaRoutes(ServerCase):
    def setUp(self):
        alerts.clear()
        self.addCleanup(alerts.clear)
        grafica_api.clear_ollama_cache()
        self.addCleanup(grafica_api.clear_ollama_cache)

    def test_every_new_route_needs_a_token(self):
        for route in ROUTES:
            status, _ = self.call("GET", route, token=False)
            self.assertEqual(status, 403, route)

    def test_health_with_a_degraded_component(self):
        with mock.patch.object(
            grafica_api,
            "probe_ollama",
            return_value=(False, "Ollama non risponde su x."),
        ):
            status, body = self.call("GET", "/api/health")
        self.assertEqual(status, 200)
        self.assertIn("ollama", body["components"]["degraded"])
        self.assertIn(body["status"], ("degraded", "unavailable"))
        self.assertEqual(body["details"]["ollama"], "Ollama non risponde su x.")
        self.assertTrue(
            {"registro_firmato", "governor", "tool", "emergenza"}
            <= set(body["details"])
        )
        self.assertTrue(
            all(row["detail"] for row in body["items"]),
            "ogni componente ha la sua frase",
        )
        self.assertTrue(
            all(
                row["status"] in ("healthy", "degraded", "unavailable")
                for row in body["items"]
            )
        )

    def test_health_with_ollama_up(self):
        with mock.patch.object(
            grafica_api, "probe_ollama", return_value=(True, "Ollama risponde.")
        ):
            _, body = self.call("GET", "/api/health")
        self.assertIn("ollama", body["components"]["healthy"])

    def test_errors_lists_serious_alerts_and_unhealthy_components(self):
        alerts.notify(lambda _a: None, "budget", "Spesa oltre la soglia", level="grave")
        alerts.notify(lambda _a: None, "budget", "Solo un avviso", level="attenzione")
        with mock.patch.object(
            grafica_api, "probe_ollama", return_value=(False, "spento")
        ):
            status, body = self.call("GET", "/api/errors")
        self.assertEqual(status, 200)
        titles = [e["title"] for e in body["errors"]]
        self.assertIn("Spesa oltre la soglia", titles)
        self.assertNotIn("Solo un avviso", titles)
        self.assertIn("Ollama degradato", titles)
        self.assertEqual(body["count"], len(body["errors"]))
        self.assertEqual(body["errors"][0]["severity"], "grave")

    def test_errors_include_failed_workflow_steps(self):
        class Run:
            id = "f00d"
            nodes = {"a": {"label": "Passo A"}}
            log = [{"node": "a", "error": "modello non raggiungibile"}]

        with self.server_module.RUNS_LOCK:
            self.server_module.RUNS["f00d"] = Run()  # type: ignore[assignment]
        self.addCleanup(self.server_module.RUNS.pop, "f00d", None)
        with mock.patch.object(grafica_api, "probe_ollama", return_value=(True, "ok")):
            _, body = self.call("GET", "/api/errors")
        flows = [e for e in body["errors"] if e["severity"] == "flusso"]
        self.assertEqual(len(flows), 1)
        self.assertEqual(flows[0]["cause"], "modello non raggiungibile")
        self.assertIn("Passo A", flows[0]["title"])

    def _ledger(self, provider: str, model: str, role: str, created: float) -> None:
        store = self.server_module.STORE
        store._write(  # noqa: SLF001
            "INSERT INTO cost_ledger (id, created_at, role, provider, model)"
            " VALUES (?, ?, ?, ?, ?)",
            (f"t102-{model}-{created}", created, role, provider, model),
        )

    def test_models_active_without_history_then_with_history(self):
        status, body = self.call("GET", "/api/models/active")
        self.assertEqual(status, 200)
        self.assertEqual(
            body,
            {
                "model": None,
                "provider": None,
                "role": None,
                "cost_hint": None,
                "source": "nessuno",
            },
        )
        now = time.time()
        self._ledger("deepseek", "vecchio", "", now - 100)
        self._ledger("ollama", "qwen3:8b", "programmatore", now)
        _, body = self.call("GET", "/api/models/active")
        self.assertEqual(body["model"], "qwen3:8b")
        self.assertEqual(body["provider"], "ollama")
        self.assertEqual(body["role"], "programmatore")
        self.assertEqual(body["cost_hint"], "€ 0,00")
        self.assertEqual(body["source"], "ultima_chiamata")
        self._ledger("deepseek", "deepseek-chat", "", now + 10)
        rates = {"in": 0.27, "out": 1.1, "cacheRead": 0.07, "cacheWrite": 0.27}
        with mock.patch.object(grafica_api.pricing, "rates", return_value=rates):
            _, body = self.call("GET", "/api/models/active")
        self.assertEqual(body["model"], "deepseek-chat")
        self.assertIsNone(body["role"])
        self.assertEqual(
            body["cost_hint"], "$ 0,27 / 1,10 per 1M token (ingresso / uscita)"
        )
        with mock.patch.object(grafica_api.pricing, "rates", return_value=None):
            _, body = self.call("GET", "/api/models/active")
        self.assertIsNone(body["cost_hint"], "senza prezzo noto non si inventa nulla")


if __name__ == "__main__":
    unittest.main()
