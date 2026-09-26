# Active Task

- Obiettivo: T-002 — evidenze pacchetti 7–9 e documentazione dopo la rinomina agenthub → ryzhuk_os.
- Stato: **completato, gate verde**. Risolti i 2 fallimenti residui (count 45→48 coerente col registro; index.html normalizzato a CRLF). Quality gate EXIT 0.
- Fissati: `tests/test_ryzhuk_os.py` riga 7810 (`45` → `48`, coerente col registro `surfaces.surfaces()`), `ryzhuk_os/web/index.html` (116 fine riga bare LF → CRLF, il proprietario aveva aggiunto 3 superfici `org/selfmgmt`, `org/cognitive`, `org/datacenter` già registrate in `surfaces.py`).
- Test eseguiti: `python -m scripts.quality_gate` → ruff/format/mypy verdi, unittest **Ran 1664 tests, OK (skipped=11)**, exit 0; `python -m scripts.verify_compute_control` → PASS 30 / FAIL 0.
- File modificati: documentazione (README, CHANGELOG, pyproject, .cline/memory/*) + ruff format su 17 file + le 2 correzioni sopra.
- Blocchi: nessuno.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi residui; poi azzerare i campi temporanei prima del task successivo.