# Verified Commands

Registrare solo comandi eseguiti con risultato osservato.

| Scopo | Comando | Ambiente | Ultimo risultato | Data |
|---|---|---|---|---|
| Quality gate completo | `python -m scripts.quality_gate` | `.venv` Python 3.14.7 | EXIT 0 (ruff/format/mypy/unittest verdi) | 2026-09-23 |
| Baseline test | `python -m unittest discover -s tests` | `.venv` Python 3.14.7 | 1048 test OK (skipped=8) | 2026-09-23 |

## Note

- Non memorizzare token, chiavi, password o URL firmati.
- Aggiornare se il comando cambia o smette di funzionare.
- pytest NON è installato nel venv: il runner ufficiale è `unittest`.
- Aggiornamento 2026-09-23: `pytest 9.1.1` installato nel venv (era una dipendenza dev dichiarata in `pyproject.toml`); il runner canonico del gate resta comunque `unittest`.

## Pacchetto 6 (2026-09-24)

| Scopo | Comando | Esito |
|---|---|---|
| Compute suite | `python -m unittest discover -s tests/compute -p test_*.py` | 82 test OK |
| Desktop suite | `python -m unittest discover -s tests/desktop -p test_*.py` | 49 test OK |
| Performance suite | `python -m unittest discover -s tests/performance -p test_*.py` | 17 test OK |
| Suite completa | `python -m unittest discover -s tests` | **1559 test OK (skip=8)** |
| Lint/format/typecheck | `ruff check` / `ruff format --check` / `mypy ryzhuk_os scripts` | verdi |

## Pacchetto 6 — chiusura gap (2026-09-26)

| Scopo | Comando | Esito |
|---|---|---|
| Servizio di controllo | `python -m unittest tests.compute.test_control_service` | 20 test OK |
| API di controllo | `python -m unittest tests.api.test_compute_desktop_api` | 10 test OK |
| Control Center frontend | `python -m unittest tests.test_compute_control_center` | 17 test OK |
| Shell/registro superfici | `python -m unittest tests.test_surfaces tests.test_ryzhuk_os.TestShellStructure tests.test_ryzhuk_os.TestShellCrlf` | 13 test OK |
| Suite completa | `python -m unittest discover -s tests` | **1612 test OK (skip=8)**, anche con `-W error::ResourceWarning` |
| Lint | `python -m ruff check ryzhuk_os scripts tests` | All checks passed |
| Format | `python -m ruff format --check ryzhuk_os scripts tests` | 307 file già formattati |
| Typecheck | `python -m mypy ryzhuk_os scripts` | Success (176 file) |
| Journey di controllo E2E | `python -m scripts.verify_compute_control` | **PASS 19 — FAIL 0**, exit 0 |

## T-002 — pacchetti 7–9 e rinomina (2026-09-26)

| Scopo | Comando | Esito |
|---|---|---|
| Install dev | `python -m pip install -e .[dev]` | Successfully installed ryzhuk-os 1.16.0 |
| Quality gate | `python -m scripts.quality_gate` | ruff ok, format 327 file, mypy 190 file, unittest **1664 test → OK (skipped=11)**, exit 0 |
| Suite completa | `python -m unittest discover -s tests` | Ran 1664 tests, OK (skipped=11) |
| Overhead di controllo | `python -m scripts.verify_compute_control` | **PASS 30 — FAIL 0**, exit 0 |
| Pacchetto 7 — Project Intelligence | `pytest tests/project_intelligence` | 5 passed |
| Pacchetto 8 — Model Lab | `pytest tests/model_lab` | 4 passed |
| Pacchetto 9 — superfici API | `pytest tests/api/test_package_789_api.py` | 3 passed |
| Pacchetto 9 — Remote Agency | `pytest tests/remote_agency` | 4 passed |

I 2 fallimenti iniziali (`test_no_bare_newlines` e
`test_every_page_key_lives_in_a_section`) sono stati risolti: il conteggio delle
pagine è passato da 45 a 48 (coerente con il registro `surfaces.surfaces()` che
il proprietario aveva esteso con `org/selfmgmt`, `org/cognitive`,
`org/datacenter`) e `index.html` è stato normalizzato a CRLF.

Nota d'ambiente: in PowerShell `python -m unittest … | Select-Object` perde lo
stdout di unittest (finisce su stderr). Per catturare l'esito serve
`cmd /c "… 2>&1"` oppure la redirezione `Start-Process -RedirectStandardError`.

## T-004 — registro contratti (2026-09-27)

| Scopo | Comando | Esito |
|---|---|---|
| Registro contratti | `python -m scripts.verify_contract_registry` | **36/36 contratti, 190/190 rotte**, exit 0 |
| Quality gate (con il nuovo check `registry`) | `python -m scripts.quality_gate` | ruff ok, format 329 file, mypy 191 file, registry 36/36 + 190/190, unittest **1678 test → OK (skipped=11)**, exit 0 |

Il conteggio `1664` registrato il 2026-09-27 era la baseline al momento di T-004; dopo
l'atterraggio di T-005b (fixture golden e `test_cloudevent_parity.py`) la baseline è
**1678 test**, riverificata lo stesso giorno. Aggiornato qui per non lasciare un numero
superato nel registro dei comandi.

Il check `registry` è stato aggiunto a `scripts/quality_gate.py` (dopo `mypy`, prima di
`unittest`) e a `tests/test_quality_gate.py`: fallisce se il registro
`.cline/memory/contract-registry.md` omette una rotta di `ryzhuk_os/server.py`, un tipo
di `register_contract`, se un ID è fuori formato `rz.<tipo>.<nome>` o se due righe API
condividono l'ID.
