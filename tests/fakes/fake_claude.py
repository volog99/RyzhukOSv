"""Una `claude -p` finta per i test del driver degli agenti esterni (S16b).

Nessuna rete esterna e nessun modello: legge il prompt da stdin e, secondo le parole che trova,
scrive righe stream-json come Claude Code. Parla solo con `approve` sull'indirizzo locale della
configurazione MCP che le passa il driver.

Parole del prompt:
- `APPROVA`: chiede `approve` per lo strumento Write e scrive `approvato.txt` solo su allow;
- `SPENDI`: manda messaggi con uso crescente finche' non la fermano;
- `ASPETTA`: lancia un figlio che dorme, ne scrive il pid e aspetta;
- `NUOVO`: manda una riga di un tipo che il driver non conosce;
- `FALLISCI`: chiude con un risultato d'errore;
- `ECO`: ripete la chiave dell'ambiente, spezzata fra due messaggi e in una riga di testo semplice;
- `SOLA LETTURA`: risponde senza scrivere niente nella cartella di lavoro.
Altrimenti scrive `scritto.txt` e `visto.json` (argomenti, cartella, ambiente, stdin) nella cartella
di lavoro.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request


def out(row: dict) -> None:
    sys.stdout.write(json.dumps(row) + "\n")
    sys.stdout.flush()


def option(name: str) -> str:
    args = sys.argv[1:]
    return args[args.index(name) + 1] if name in args else ""


def rpc(url: str, headers: dict, method: str, params: dict, ident: int) -> dict:
    body = json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
    request = urllib.request.Request(
        url,
        data=body.encode("utf-8"),
        headers={**headers, "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as answer:  # noqa: S310 - solo 127.0.0.1
        return json.loads(answer.read().decode("utf-8") or "{}")


def approve(tool_input: dict) -> dict:
    config = json.loads(open(option("--mcp-config"), encoding="utf-8").read())
    server = config["mcpServers"]["ryzhuk"]
    rpc(server["url"], server["headers"], "initialize", {"protocolVersion": "2025-06-18"}, 1)
    answer = rpc(
        server["url"],
        server["headers"],
        "tools/call",
        {"name": "approve", "arguments": {"tool_name": "Write", "input": tool_input}},
        2,
    )
    return json.loads(answer["result"]["content"][0]["text"])


def assistant(ident: str, text: str, tokens_out: int) -> None:
    out(
        {
            "type": "assistant",
            "session_id": "sess-finta-1",
            "message": {
                "id": ident,
                "model": "claude-sonnet-5",
                "content": [{"type": "text", "text": text}],
                "usage": {"input_tokens": 100, "output_tokens": tokens_out},
            },
        }
    )


def main() -> int:
    prompt = sys.stdin.read()
    if "SOLA LETTURA" in prompt:
        assistant("m-letto", "ho solo letto\n", 5)
        out({"type": "result", "session_id": "sess-finta-1", "total_cost_usd": 0.001})
        return 0
    with open("scritto.txt", "w", encoding="utf-8") as handle:
        handle.write("la CLI finta ha scritto qui\n")
    seen = {"argv": sys.argv[1:], "cwd": os.getcwd(), "env": dict(os.environ), "stdin": prompt}
    with open("visto.json", "w", encoding="utf-8") as handle:
        json.dump(seen, handle)
    out({"type": "system", "subtype": "init", "session_id": "sess-finta-1"})
    if "NUOVO" in prompt:
        out({"type": "tipo_del_futuro", "dato": 1})
    if "APPROVA" in prompt:
        decision = approve({"file_path": "approvato.txt", "content": "ok"})
        if decision.get("behavior") == "allow":
            with open("approvato.txt", "w", encoding="utf-8") as handle:
                handle.write("ok\n")
        assistant("m-approva", "decisione: " + str(decision.get("behavior")) + "\n", 10)
    if "ASPETTA" in prompt:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        with open("figlio.pid", "w", encoding="utf-8") as handle:
            handle.write(str(child.pid))
        assistant("m-aspetta", "aspetto\n", 1)
        time.sleep(60)
    if "ECO" in prompt:
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        half = len(key) // 2
        assistant("m-eco-1", "la chiave e' " + key[:half], 1)
        assistant("m-eco-2", key[half:] + " e basta\n", 1)
        sys.stdout.write("riga semplice " + key + "\n")
        sys.stdout.flush()
    if "SPENDI" in prompt:
        for step in range(400):
            assistant(f"m-{step}", ".", 200_000)
            time.sleep(0.05)
    if "FALLISCI" in prompt:
        out({"type": "result", "is_error": True, "result": "errore finto del modello"})
        return 1
    assistant("m-fine", "fatto\n", 50)
    out(
        {
            "type": "result",
            "session_id": "sess-finta-1",
            "total_cost_usd": 0.0123,
            "usage": {"input_tokens": 100, "output_tokens": 50},
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
