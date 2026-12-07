# Verified Commands

Su Python 3.12.16 il 7 dicembre 2026: `python -m scripts.verify_contract_registry` conferma 63 contratti e 303 rotte. `python -m unittest tests.test_native_edit tests.test_external_engines` passa tutti i 21 casi. [Stato, prove e priorità](../../docs/STATO-SVILUPPO.md)

## Risultati storici

Registrare solo comandi eseguiti con risultato osservato.

| Scopo | Comando | Ambiente | Ultimo risultato | Data |
|---|---|---|---|---|
| Quality gate completo | `python -m scripts.quality_gate` | `.venv` Python 3.14.7 | EXIT 0 (ruff/format/mypy/unittest verdi) | 2026-09-23 |
| Baseline test | `python -m unittest discover -s tests` | `.venv` Python 3.14.7 | 1048 test OK (skipped=8) | 2026-09-23 |
| Integrità del componente `SecretBroker` | `grep -rIl "SecretBroker\|SecretLease\|SecretHandle" --exclude-dir=.git --exclude-dir=.cline-home .` | repository @ `d7456e2` | 0 file: il componente non esiste | 2026-10-08 |
| Sintassi con l'interprete di sistema | `python3 -m compileall -q ryzhuk_os` | Python 3.11.2 | 81 errori di sintassi (f-string multi-riga, PEP 701): serve ≥ 3.12 | 2026-10-08 |
| Suite completa | `python -m unittest discover -s tests -t .` | CPython 3.12.15 (venv temporaneo, dipendenze da PyPI) | 2376 test: 6 falliti, 131 errori, 147 skipped — **rosso preesistente** (119 errori `ryzhuk_os.codec` assente) | 2026-10-08 |
| Test mirati sui moduli di sicurezza | `python -m unittest tests.test_vault_persistence tests.test_security_controls` | CPython 3.12.15 | 16 test OK | 2026-10-08 |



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
`test_every_page_key_lives_in_a_section`) erano stati risolti normalizzando
`index.html` a CRLF, ma la dipendenza restava implicita: la fine riga seguiva
`core.autocrlf` della macchina. Chiusa in modo esplicito il 2026-09-27 con
`ryzhuk_os/web/index.html text eol=crlf` in `.gitattributes` (vedi sotto).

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

## Chiusura skip e igiene dei test (2026-09-27)

| Scopo | Comando | Esito |
|---|---|---|
| Playwright + Chromium | `pip install playwright` + `python -m playwright install chromium` | `CHROMIUM_OK = True` |
| Test del guscio nel browser | `python -m unittest discover -s tests -p test_guscio_browser.py` | **10 test OK**, 0 processi residui (3 run) |
| Controprova leak descrittori | guasto su `providers.run` (chiusura del `with` disattivata) | **10 not less than or equal to 1** → il test fallisce davvero |
| Controprova CRLF | clone con `core.autocrlf=false` senza la riga `eol=crlf` | 5295 LF nudi, `test_no_bare_newlines` **FAILED**; con la riga: 0 LF nudi, **passed** |
| Quality gate finale | `python -m scripts.quality_gate` | ruff ok, format 329 file, mypy 191 file, registry 36/36 + 190/190, unittest **1678 test → OK (skipped=0)**, exit 0 |

Correzioni applicate, tutte con controprova:

1. `.gitattributes` — `ryzhuk_os/web/index.html text eol=crlf`. Senza questa riga la
   fine riga dipendeva da `core.autocrlf` della macchina e `test_no_bare_newlines`
   falliva su un clone senza conversione (i "2 fallimenti su index.html" dichiarati
   risolti erano invece latenti, non riproducibili sulla macchina del proprietario).
2. `tests/test_guscio_browser.py` — `tearDownClass` chiude il contesto, poi il
   browser, poi ferma il driver, ognuno in `try/except`. L'ordine precedente lasciava
   il driver in attesa e faceva morire la connessione, lasciando 8 processi vivi.
   **Non** va aggiunto `server_close()` qui: chiudere la socket di ascolto mentre
   Chromium ha connessioni keep-alive uccide la connessione al driver (osservato:
   4 errori su B7/B8/B9 + `tearDownClass`).
3. `tests/test_ryzhuk_os.py` — `test_repeated_calls_do_not_leak_file_descriptors`
   non è più `skipUnless(linux)`: su Windows conta le pipe ancora aperte dei Popen
   registrati via `register`. `FakeService.stop()` (6 call site) chiude la socket
   (`shutdown()` da solo la lasciava aperta); `HTTPError` chiuso nel test 403.

Nota residua: a fine suite può restare **1** `ResourceWarning: unclosed socket`
intermittente, emesso dopo il riepilogo (finalizzazione dell'interprete). È
preesistente (osservato anche su HEAD pulito con `skipped=1`) e non fa fallire il
gate, che passa `-W error::ResourceWarning` solo sui test. Sorgente non ancora
individuata: un probe con `gc.get_referrers()` si è bloccato ed è stato scartato.
