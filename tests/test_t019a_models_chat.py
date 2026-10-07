"""`POST /api/assistant-adapter/v1/models/chat` (T-019a, RFC-008 §3/§5; ADR-097):
una missione dell'Assistant fa parlare un modello SOLO tramite Ryzhuk OS.

Verifica i 4 requisiti del contratto (`docs/10_NEXT_TASKS_FOR_CLINE.md`,
sezione T-019a): tool call andata/ritorno con Ollama finto e con un provider
compatibile OpenAI finto (requisito 2, forma OpenAI Chat Completions), 402
oltre il tetto della missione (requisito 3), costi registrati con
`mission_id` nello stesso registro di `/api/costs` (requisito 3), nessuna
chiave nella risposta ne' nel registro firmato (requisito 1), capacita'
`missioni` come le altre rotte di routing dell'Adapter (requisito 4)."""

from __future__ import annotations

import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_assistant_adapter_routes import VALID_ORIGIN, AdapterRouteCase  # noqa: E402


class FakeOllama(ThreadingHTTPServer):
    """Un `/api/chat` di Ollama finto: righe NDJSON grezze (mai "data:", a
    differenza degli endpoint SSE) - la stessa forma che `_ollama` legge
    davvero. Risponde sempre con la stessa sequenza di righe passate al
    costruttore."""

    def __init__(self, lines: list[dict]):
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                service.payload = json.loads(self.rfile.read(length).decode("utf-8"))
                body = "".join(json.dumps(line) + "\n" for line in lines)
                raw = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        super().__init__(("127.0.0.1", 0), Handler)
        self.daemon_threads = True
        self.payload: dict = {}
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


class FakeOpenAICompat(ThreadingHTTPServer):
    """Un `/chat/completions` compatibile OpenAI finto: SSE `data: <riga>`,
    la stessa forma che `_openai_compat` legge davvero (DeepSeek/OpenRouter)."""

    def __init__(self, lines: list[dict]):
        service = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args):
                pass

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                service.payload = json.loads(self.rfile.read(length).decode("utf-8"))
                service.headers_seen = dict(self.headers)
                body = "".join("data: " + json.dumps(line) + "\n\n" for line in lines)
                raw = body.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        super().__init__(("127.0.0.1", 0), Handler)
        self.daemon_threads = True
        self.payload: dict = {}
        self.headers_seen: dict = {}
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


WEATHER_TOOL = {
    "type": "function",
    "function": {
        "name": "get_weather",
        "description": "Il meteo in una citta'",
        "parameters": {
            "type": "object",
            "properties": {"city": {"type": "string"}},
            "required": ["city"],
        },
    },
}


class ModelsChatCase(AdapterRouteCase):
    """Base comune: concede `missioni` (OFF di default, B3) e ripristina a
    fine test - stesso schema di `TestModelsRouteAndContextBuild`."""

    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(self.server_module.STORE.delete_setting, "cap.missioni")
        self.server_module.STORE.set_setting("cap.missioni", "on")
        self.server_module.permissions.set_assistant_levels(
            self.server_module.STORE, {"missioni": "on"}
        )

    def chat(self, payload: dict):
        return self.adapter_call(
            "POST",
            "/api/assistant-adapter/v1/models/chat",
            payload,
            origin=VALID_ORIGIN,
        )


class TestOllamaToolCallRoundTrip(ModelsChatCase):
    """Requisito 2: chiamata nativa agli strumenti per Ollama, forma OpenAI
    Chat Completions in andata (payload["tools"]) e in ritorno (tool_calls)."""

    def test_tool_call_round_trip(self):
        fake = FakeOllama(
            [
                {
                    "message": {
                        "role": "assistant",
                        "content": "",
                        "tool_calls": [
                            {
                                "function": {
                                    "name": "get_weather",
                                    "arguments": {"city": "Roma"},
                                }
                            }
                        ],
                    },
                    "done": False,
                },
                {"done": True, "prompt_eval_count": 12, "eval_count": 5},
            ]
        )
        self.addCleanup(fake.stop)
        store = self.server_module.STORE
        agent = store.add_agent(
            name="Locale",
            kind="api",
            provider="ollama",
            model="llama3-t019a",
            baseUrl=fake.base,
        )

        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "che tempo fa a Roma?"}],
                "tools": [WEATHER_TOOL],
                "model": agent["model"],
                "mission_id": "missione-ollama-1",
                "budget_eur": 0,
            }
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["model"], "llama3-t019a")
        self.assertEqual(body["message"]["role"], "assistant")
        calls = body["message"]["tool_calls"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["type"], "function")
        self.assertEqual(calls[0]["function"]["name"], "get_weather")
        self.assertTrue(calls[0]["id"])
        # Le arguments sono sempre una stringa JSON (forma OpenAI), anche se
        # Ollama le manda come oggetto.
        self.assertEqual(
            json.loads(calls[0]["function"]["arguments"]), {"city": "Roma"}
        )
        self.assertEqual(body["usage"]["promptTokens"], 12)
        self.assertEqual(body["usage"]["completionTokens"], 5)

        # Il payload verso Ollama ha portato gli strumenti cosi' come sono.
        self.assertEqual(fake.payload["tools"], [WEATHER_TOOL])

        # Requisito 3: ogni chiamata e' registrata col mission_id, anche a
        # costo zero (nessuna tariffa nota per un modello locale).
        rows = store._rows(
            "SELECT provider, model, task_id, actual_cost FROM cost_ledger WHERE task_id = ?",
            ("missione-ollama-1",),
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["provider"], "ollama")
        self.assertEqual(rows[0]["model"], "llama3-t019a")
        self.assertEqual(float(rows[0]["actual_cost"]), 0.0)


class TestOpenAICompatToolCallRoundTrip(ModelsChatCase):
    """Requisito 2: chiamata nativa agli strumenti per un provider compatibile
    OpenAI (qui: DeepSeek), tool_calls a frammenti (delta) come manda
    davvero un endpoint Chat Completions in streaming."""

    def test_tool_call_round_trip(self):
        fake = FakeOpenAICompat(
            [
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call_abc123",
                                        "type": "function",
                                        "function": {
                                            "name": "get_weather",
                                            "arguments": "",
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {"index": 0, "function": {"arguments": '{"city":'}}
                                ]
                            }
                        }
                    ]
                },
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {"index": 0, "function": {"arguments": ' "Roma"}'}}
                                ]
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 8},
                },
            ]
        )
        self.addCleanup(fake.stop)
        store = self.server_module.STORE
        secret = "sk-segreto-mai-esposto"
        cred = store.add_credential("deepseek", "test", secret)
        agent = store.add_agent(
            name="DS",
            kind="api",
            provider="deepseek",
            model="deepseek-v4-pro",
            baseUrl=fake.base,
            credentialId=cred["id"],
        )

        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "che tempo fa a Roma?"}],
                "tools": [WEATHER_TOOL],
                "model": agent["model"],
                "mission_id": "missione-ds-1",
                "budget_eur": 0,
            }
        )
        self.assertEqual(status, 200, body)
        calls = body["message"]["tool_calls"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["id"], "call_abc123")
        self.assertEqual(calls[0]["function"]["name"], "get_weather")
        self.assertEqual(
            json.loads(calls[0]["function"]["arguments"]), {"city": "Roma"}
        )
        self.assertEqual(fake.payload["tools"], [WEATHER_TOOL])

        # Requisito 1: nessuna chiave nella risposta.
        self.assertNotIn(secret, json.dumps(body))
        # Requisito 1: nessuna chiave nel registro firmato.
        self.assertNotIn(secret, json.dumps(store.audit(50)))
        # E nemmeno nell'intestazione mandata al servizio finto (deve essere
        # "Bearer <segreto>", non altro - solo lo si verifica qui, non lo si
        # stampa da nessuna parte).
        self.assertEqual(fake.headers_seen.get("Authorization"), "Bearer " + secret)

        rows = store._rows(
            "SELECT task_id, actual_cost FROM cost_ledger WHERE task_id = ?",
            ("missione-ds-1",),
        )
        self.assertEqual(len(rows), 1)


SECOND_TURN = [
    {"role": "system", "content": "Sei l'esecutore della missione."},
    {"role": "user", "content": "che tempo fa a Roma?"},
    # Forma reale mandata dall'Assistant (.NET, Chat Completions): content null
    # quando il messaggio porta solo tool_calls.
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "get_weather", "arguments": '{"city": "Roma"}'},
            }
        ],
    },
    {"role": "tool", "tool_call_id": "call_1", "content": "sereno, 21 gradi"},
]


class TestSecondTurnKeepsToolCycle(ModelsChatCase):
    """Collaudo reale del 28/09: il secondo giro di una missione (dopo la prima
    tool call) finiva in 500 (`text_of(None)`), e il ciclo strumento veniva
    perso verso il provider (tool_calls e tool_call_id scartati). Nomi di
    modello propri: gli agenti dei test precedenti restano nello STORE condiviso."""

    def test_ollama_second_turn(self):
        fake = FakeOllama(
            [
                {
                    "message": {"role": "assistant", "content": "A Roma e' sereno."},
                    "done": False,
                },
                {"done": True, "prompt_eval_count": 30, "eval_count": 6},
            ]
        )
        self.addCleanup(fake.stop)
        agent = self.server_module.STORE.add_agent(
            name="Locale",
            kind="api",
            provider="ollama",
            model="llama3-secondo-giro",
            baseUrl=fake.base,
        )

        status, body = self.chat(
            {
                "messages": SECOND_TURN,
                "tools": [WEATHER_TOOL],
                "model": agent["model"],
                "mission_id": "missione-ollama-2",
            }
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["message"]["content"], "A Roma e' sereno.")
        sent = fake.payload["messages"]
        self.assertEqual(
            [m["role"] for m in sent], ["system", "user", "assistant", "tool"]
        )
        self.assertEqual(sent[2]["content"], "")
        # Ollama vuole arguments come oggetto e la risposta con tool_name.
        self.assertEqual(
            sent[2]["tool_calls"],
            [{"function": {"name": "get_weather", "arguments": {"city": "Roma"}}}],
        )
        self.assertEqual(sent[3]["tool_name"], "get_weather")
        self.assertEqual(sent[3]["content"], "sereno, 21 gradi")

    def test_openai_compat_second_turn(self):
        fake = FakeOpenAICompat(
            [
                {
                    "choices": [
                        {
                            "delta": {"content": "A Roma e' sereno."},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 30, "completion_tokens": 6},
                }
            ]
        )
        self.addCleanup(fake.stop)
        store = self.server_module.STORE
        cred = store.add_credential("deepseek", "test", "sk-segreto-mai-esposto")
        agent = store.add_agent(
            name="DS",
            kind="api",
            provider="deepseek",
            model="deepseek-v4-pro-secondo-giro",
            baseUrl=fake.base,
            credentialId=cred["id"],
        )

        status, body = self.chat(
            {
                "messages": SECOND_TURN,
                "tools": [WEATHER_TOOL],
                "model": agent["model"],
                "mission_id": "missione-ds-2",
            }
        )
        self.assertEqual(status, 200, body)
        sent = fake.payload["messages"]
        self.assertEqual(
            [m["role"] for m in sent], ["system", "user", "assistant", "tool"]
        )
        self.assertEqual(
            sent[2]["tool_calls"],
            [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": "get_weather",
                        "arguments": '{"city": "Roma"}',
                    },
                }
            ],
        )
        self.assertEqual(sent[3]["tool_call_id"], "call_1")
        self.assertEqual(sent[3]["content"], "sereno, 21 gradi")


class TestToolNamesSafeForStrictProviders(ModelsChatCase):
    """Collaudo reale del 29/09: DeepSeek rifiuta `fs.write` (nomi solo
    ^[a-zA-Z0-9_-]+$). Verso il provider i nomi diventano sicuri (strumenti e
    storia), nella risposta tornano quelli originali."""

    def test_dotted_tool_names_are_renamed_on_the_wire_and_restored(self):
        fake = FakeOpenAICompat(
            [
                {
                    "choices": [
                        {
                            "delta": {
                                "tool_calls": [
                                    {
                                        "index": 0,
                                        "id": "call_9",
                                        "type": "function",
                                        "function": {
                                            "name": "fs_read",
                                            "arguments": '{"path": "a.txt"}',
                                        },
                                    }
                                ]
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": 10, "completion_tokens": 3},
                }
            ]
        )
        self.addCleanup(fake.stop)
        store = self.server_module.STORE
        cred = store.add_credential("deepseek", "test", "sk-segreto-mai-esposto")
        agent = store.add_agent(
            name="DS nomi",
            kind="api",
            provider="deepseek",
            model="deepseek-v4-pro-nomi-sicuri",
            baseUrl=fake.base,
            credentialId=cred["id"],
        )
        tools = [
            {
                "type": "function",
                "function": {"name": "fs.read", "parameters": {"type": "object"}},
            },
            {
                "type": "function",
                "function": {"name": "fs.write", "parameters": {"type": "object"}},
            },
        ]
        history = [
            {"role": "user", "content": "leggi a.txt"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "fs.write", "arguments": "{}"},
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "name": "fs.write",
                "content": "ok",
            },
        ]
        status, body = self.chat(
            {
                "messages": history,
                "tools": tools,
                "model": agent["model"],
                "mission_id": "missione-nomi",
            }
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(
            [t["function"]["name"] for t in fake.payload["tools"]],
            ["fs_read", "fs_write"],
        )
        sent = fake.payload["messages"]
        self.assertEqual(sent[1]["tool_calls"][0]["function"]["name"], "fs_write")
        self.assertEqual(sent[2]["name"], "fs_write")
        self.assertEqual(
            body["message"]["tool_calls"][0]["function"]["name"], "fs.read"
        )


class TestMissionBudgetCap(ModelsChatCase):
    """Requisito 3: tetto di spesa della missione dal registro costi -> 402
    con il totale, quando gia' raggiunto."""

    def test_402_when_budget_already_reached(self):
        fake = FakeOpenAICompat(
            [
                {
                    "choices": [{"delta": {"content": "ciao"}}],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 2,
                        "cost": 0.05,
                    },
                }
            ]
        )
        self.addCleanup(fake.stop)
        store = self.server_module.STORE
        cred = store.add_credential("openrouter", "test", "sk-or-test")
        agent = store.add_agent(
            name="OR",
            kind="api",
            provider="openrouter",
            model="anthropic/claude-sonnet-5",
            baseUrl=fake.base,
            credentialId=cred["id"],
        )

        # Prima chiamata: dichiara un costo di 0.05 (campo "cost" del provider),
        # registrato con mission_id.
        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "ciao"}],
                "model": agent["model"],
                "mission_id": "missione-budget-1",
                "budget_eur": 0.10,
            }
        )
        self.assertEqual(status, 200, body)
        self.assertEqual(body["cost_eur"], 0.05)
        self.assertEqual(store.mission_spent("missione-budget-1"), 0.05)

        # Seconda chiamata: il tetto (0.05 EUR) e' gia' raggiunto dalla spesa
        # sopra -> 402, nessuna nuova chiamata al modello (il servizio finto
        # non viene nemmeno interrogato una seconda volta per il testo).
        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "ancora ciao"}],
                "model": agent["model"],
                "mission_id": "missione-budget-1",
                "budget_eur": 0.05,
            }
        )
        self.assertEqual(status, 402, body)
        self.assertEqual(body["missionId"], "missione-budget-1")
        self.assertEqual(body["spentEur"], 0.05)
        self.assertEqual(body["budgetEur"], 0.05)
        self.assertIn("tetto", body["error"])

        # La spesa non e' cambiata: il 402 e' scattato PRIMA della chiamata.
        self.assertEqual(store.mission_spent("missione-budget-1"), 0.05)


class TestModelsChatValidationAndAuth(ModelsChatCase):
    def test_403_when_missioni_is_off(self):
        self.server_module.STORE.set_setting("cap.missioni", "off")
        self.server_module.permissions.set_assistant_levels(
            self.server_module.STORE, {"missioni": "off"}
        )
        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "ciao"}],
                "model": "x",
                "mission_id": "m",
            }
        )
        self.assertEqual(status, 403)
        self.assertEqual(body["capability"], "missioni")

    def test_missing_mission_id_is_400(self):
        status, body = self.chat(
            {"messages": [{"role": "user", "content": "ciao"}], "model": "x"}
        )
        self.assertEqual(status, 400)

    def test_missing_messages_is_400(self):
        status, body = self.chat({"model": "x", "mission_id": "m"})
        self.assertEqual(status, 400)

    def test_unknown_model_and_role_is_400(self):
        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "ciao"}],
                "model": "modello-che-non-esiste",
                "mission_id": "m",
            }
        )
        self.assertEqual(status, 400)

    def test_tools_on_a_provider_without_native_tool_calls_is_explicit_not_silent(self):
        store = self.server_module.STORE
        cred = store.add_credential("anthropic", "test", "sk-ant-test")
        agent = store.add_agent(
            name="Claude",
            kind="api",
            provider="anthropic",
            model="claude-sonnet-5",
            credentialId=cred["id"],
        )
        status, body = self.chat(
            {
                "messages": [{"role": "user", "content": "ciao"}],
                "tools": [WEATHER_TOOL],
                "model": agent["model"],
                "mission_id": "missione-anthropic-1",
            }
        )
        self.assertEqual(status, 502, body)
        self.assertIn("strumenti non supportati", body["error"])
