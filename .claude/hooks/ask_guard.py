#!/usr/bin/env python3
"""Hook PreToolUse su AskUserQuestion: la domanda va fatta in chat, non con lo strumento.

AskUserQuestion blocca la sessione e il timer dell'ora (decisione del capo, 10/12/2026).
Uscita 2 = strumento bloccato, il motivo va all'assistente. Un guasto dell'hook lascia passare.
Vale solo in Claude Code: con un altro assistente la stessa regola si segue a mano.
"""

import json
import sys

MESSAGGIO = (
    "ask_guard: niente AskUserQuestion (blocca la sessione e il timer dell'ora, capo 10/12/2026): "
    "fai la domanda in chat con opzioni numerate, la consigliata per prima, poi CronCreate una tantum "
    "a +1 ora; vedi docs/ottimizzazione/regia.md"
)


def main() -> int:
    try:
        payload = json.load(sys.stdin)
        bloccato = payload.get("tool_name") == "AskUserQuestion"
    except Exception:  # un guasto dell'hook non ferma il lavoro
        return 0
    if not bloccato:
        return 0
    sys.stderr.write(MESSAGGIO + "\n")
    return 2


if __name__ == "__main__":
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    sys.exit(main())
