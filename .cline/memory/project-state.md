# Project State

## Progetto
- Nome: Ryzhuk OS (package `ryzhuk_os`, ex AgentHub — ADR-059)
- Repository: `C:\Users\volob\Desktop\Ryzhuk OS`
- Branch: `master`
- Commit baseline: `a1628c9`
- Stack: Python 3.14.7 (`.venv`), setuptools, unittest (pytest non installato), ruff, mypy
- Comandi ufficiali: `python -m scripts.quality_gate`, `python -m scripts.benchmark_baseline --iterations 25`, `python -m ryzhuk_os.server`

## Stato
- Ultimo gate completato: quality gate EXIT 0 con il nuovo check `registry` (2026-09-27).
- Test baseline: 1678 test, 0 falliti / 0 errori / **0 skipped** (2026-09-27).
  Gli 11 skip precedenti sono stati eliminati: 9 erano `Playwright o Chromium non
  disponibili` (Playwright installato, extra `browser`) e 1 era `needs /proc`
  (`test_repeated_calls_do_not_leak_file_descriptors`, ora portabile e con controprova).
- Registro contratti: `.cline/memory/contract-registry.md` (T-004) — 190 rotte di
  `ryzhuk_os/server.py` e 36 contratti di `register_contract`, verificati da
  `python -m scripts.verify_contract_registry`.
- Problemi noti: nessuno. ResourceWarning su socket/file risolti (commit `fb0ee66`). Restano solo `ConnectionAbortedError` fisiologici allo shutdown del server di test.
- Da preservare: regole `.clinerules/00-09`, `.cline/memory/`. I documenti pacchetto `.cline/00-07*` sono stati chiusi ed eliminati il 2026-09-26 (stato riportato nei canonici).

## Vincoli permanenti
- Nessun segreto nei file.
- Nessun push/merge/deploy senza autorizzazione.
- Ogni funzione utente richiede frontend o comando vocale.

## Backlog (lavori da finire)
- **Connector Governance**: completato 2026-10-06 (`connector_governance.py`): discovery/quarantena, verifica sicurezza/licenza, approvazione, admission read-only in produzione, disable/update e snapshot/restore.
- **Router locale → GPU cloud**: resource estimator VRAM/RAM → se il job non sta negli 8GB della RTX 5060, delega a `RemoteExecutor` (RunPod/SSH) entro `RemoteComputeLease`. Adapter reali SSH/RunPod mancanti (ora fixture in `ryzhuk_os/remote_executor.py`).
- **Training locale reale**: sostituire i `FixtureAdapter` di `ryzhuk_os/training.py` con PEFT/TRL veri (fallback a fixture senza torch). Da fare dopo installazione librerie.
- **Weight Lab reale**: GGUF + quantizzazione via `llama-cpp-python`.
- **Ambiente**: RTX 5060 8GB (Blackwell) presente; driver 616.92, CUDA 13.4. Python 3.14 ha wheel `cp314` per torch 2.11.0+cu128 e stack HF. Installare: `torch` (indice cu128) + `transformers peft trl accelerate bitsandbytes safetensors datasets`.

## Documenti canonici
- Stato, roadmap, checklist e incarichi dell'ecosistema: `ryzhukai.net/docs/` (vedi `.clinerules/09-ryzhuk-method.md`).
