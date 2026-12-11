"""Una `codex` finta per i test della regola del contatore (S17).

Nessuna rete e nessun modello: legge il prompt da stdin, scrive due righe di testo semplice
(come `codex exec`, che non da' un contatore di spesa in tempo reale) ed esce con 0. Dice solo
se ha ricevuto una chiave, mai il suo valore.
"""

from __future__ import annotations

import os
import sys


def main() -> int:
    prompt = sys.stdin.read()
    chiave = "si" if os.environ.get("OPENAI_API_KEY") else "no"
    sys.stdout.write(f"codex finta: ricevuto {len(prompt)} caratteri\n")
    sys.stdout.write(f"chiave ricevuta: {chiave}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
