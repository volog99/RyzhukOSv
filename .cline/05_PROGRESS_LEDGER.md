# Progress Ledger — Pacchetto 6

Aggiornare una riga al termine di ogni task. Stato ammesso: `pending`, `in_progress`, `passed`, `blocked`.

| Task | Stato | Commit/checkpoint | Test e comandi | Evidenze | Rischi/blocchi |
|---|---|---|---|---|---|
| 0 — preflight e mappa integrazione | passed | `b39a841` | `ruff check`, `ruff format --check`, `mypy`, `unittest discover -s tests` | 1401 test OK (skip=8); ruff/format/mypy verdi; `tests/test_architecture.py` 2 test OK; mappa in `docs/implementation/compute-desktop-integration-map.md` | nessuno |
| 1 — contratti capability/rischio/approvazione | passed | `980b5ea` | `unittest tests.desktop.test_action_policy tests.compute.test_contracts` | 31 test OK; ruff/format/mypy verdi; contratti `DesktopAction`, `ComputeRequest/Offer/Lease`, `RiskDecision`, `ApprovalReceipt`; `permissions.compute/performance` (ready=False) | nessuno |
| 2 — sessioni terminale persistenti | passed | `3bf5ce0` | `unittest tests.desktop.test_terminal_sessions tests.desktop.test_terminal_sessions_api` | 17 test OK; `terminal_sessions.py` (profili PS/CMD/Bash/WSL/SSH, riuso `terminal.py` + `guardrails.redact`); route REST `/api/terminal-sessions` | nessuno |
| 3 — osservazione desktop scoped | passed | `0623228` | `unittest tests.desktop.test_observation_scope` | 9 test OK; `contracts/observation.py` + `desktop_observers.py`; nega finestre nascoste/protette/fuori scope; frame con hash+timestamp; adapter assente → `ObservationError` | nessuno |
| 4 — executor azioni + arbitro umano | passed | `521f17b` | `unittest tests.desktop.test_action_executor` | 10 test OK (incl. Review Focus 1/5: secure desktop → PAUSED, input umano → preempt); `human_arbiter.py` + `action_executor.py` | nessuno |
| 5 — inventario hardware + benchmark | passed | `89e47ff` | `unittest tests.performance.test_inventory tests.performance.test_benchmarks` | 11 test OK; `performance/inventory.py` (unknown≠zero) + `performance/benchmarks.py` (versionati, ripetibili, non distruttivi) | nessuno |
| 6 — profili prestazionali transazionali | passed | `1011fbb` | `unittest tests.performance.test_profile_rollback` | 6 test OK; `profiles.py` (Quiet..Maximum, unsafe esclusi) + `profile_transaction.py` (snapshot/apply/health/rollback); rollback regressione dimostrato | nessuno |
| 7 — Compute Broker core | passed | `b60e156` | `unittest tests.compute.test_broker` | 8 test OK; `providers.py`/`broker.py`/`lease_manager.py`; discovery/quote/select/provision, lease idempotente, backend indisponibile non quota | nessuno |
| 8 — backend locali + mount | passed | `7cbe4ad` | `unittest tests.compute.test_local_backends` | 9 test OK (incl. Review Focus 3: `test_mount_rejects_symlink_escape`); `adapters/mounts.py` (authorize/validate inside, rilevazione host/docker/wsl/sandbox) | nessuno |
| 9 — VM + Proxmox | passed | `7b90736` | `unittest tests.compute.test_vm_backends` | 7 test OK (incl. Review Focus 4: `test_unavailable_backend_is_explicit`); `adapters/vm_backends.py` (probe iniettabile, template, snapshot/pause/resume/terminate, niente risorse residue) | nessuno |
| 10 — cloud, GPU e IaC | passed | `6f6af80` | `unittest tests.compute.test_remote_backends` | 9 test OK; `adapters/cloud_backends.py` (quote normalizzata, quota→UNAVAILABLE, IaC plan richiede review, distruzione verificata) | nessuno |
| 11 — Ryzhuk Agent Daemon | passed | `daa3179` | `unittest tests.compute.test_daemon_protocol` | 9 test OK; `agent_daemon.py` (autenticazione mutua, negoziazione versione, heartbeat, log redatti, checksum, checkpoint, self-stop; mismatch rifiutato) | nessuno |
| 12 — isolamento multi-agente + scheduling | passed | `7fcda28` | `unittest tests.compute.test_isolation` | 7 test OK; `compute/isolation.py` (bind agente→missione→workspace→lease, lock per workspace, coda FIFO equa) | nessuno |
| 13 — budget, watchdog, residue | passed | `46730c2` | `unittest tests.compute.test_watchdog` | 9 test OK (incl. Review Focus 2: `test_cloud_watchdog_survives_client_disconnect`); `compute/watchdog.py` (CostTracker, Watchdog indipendente dal client, ResidueScanner, stop≠terminate, billing≠terminated) | nessuno |
| 14 — API + eventi + catalog | passed | `ed29e46` | `unittest tests.api.test_compute_desktop_api` | 3 test OK; route `/api/compute/inventory`, `/api/compute/profiles`, `/api/terminal-sessions`; `compute/api.py` | nessuno |
| 15 — Compute & Desktop Control Center | passed | `e4b9e89` | `unittest tests.test_surfaces tests.test_agenthub.TestShellStructure tests.test_agenthub.TestShellCrlf` | superfici 41→42, pagine 44→45; `calcoloPanel()` in `index.html` + superficie `org/calcolo` con stati loading/errore | nessuno |
| 16 — recovery, export, runbook | passed | `dbf82c7` | `unittest tests.compute.test_recovery` | 6 test OK; `compute/recovery.py` (6 scenari, export senza segreti, restore idempotente) + `docs/runbooks/compute-desktop-recovery.md` | nessuno |
| 17 — E2E certification | passed | `5747dee` | `unittest tests.e2e.test_compute_desktop_journey`; `ruff check/format`; `mypy agenthub scripts`; `unittest discover -s tests` | E2E journey (5 OK); Review Focus 1–5 coperti; **suite completa 1559 test OK (skip=8)**; ruff/format/mypy verdi | nessuno |
| 17b — chiusura gap di integrazione | passed | sessione corrente | `python -m scripts.quality_gate`; `python -m scripts.verify_compute_control` | quality gate verde; journey di controllo E2E PASS 19 / FAIL 0; controllo 20 OK, API 10 OK, frontend 17 OK | nessuno |
| 17c — persistenza, scheduler, executor reale | passed | sessione corrente | `python -m scripts.quality_gate`; `python -m scripts.verify_compute_control`; `unittest tests.compute.test_lease_persistence tests.api.test_compute_desktop_api tests.test_compute_control_center` | persistenza 31 OK, API 19 OK, frontend 22 OK; journey E2E **PASS 30 / FAIL 0**; tabella `compute_leases` + `compute_control`; `WatchdogScheduler` avviato dal server; executor reale iniettato | nessuno |

## Task 17c — risoluzione dei tre limiti residui

I tre limiti dichiarati alla chiusura del Task 17b sono stati risolti, non
documentati come permanenti:

1. **Lease persistenti.** Aggiunta la tabella `compute_leases` (e `compute_control`)
   dentro `SCHEMA` con `CREATE TABLE IF NOT EXISTS`: idempotente al primo avvio su
   un database esistente, nessun dato toccato. `LeaseManager(store)` rispecchia
   `put`/`transition` su SQLite e ricostruisce i contratti al riavvio; senza store
   resta in memoria, quindi i test di contratto non toccano il database. Il costo
   corrente (`hourly_usd`, `elapsed_hours`) è persistito a ogni giro di
   sorveglianza. Verificato anche con un round-trip SQLite reale su file
   temporaneo (`TestLeasePersistence::test_sqlite_round_trip`).
2. **Watchdog autonomo.** `WatchdogScheduler` (thread daemon) chiama `sweep` a
   intervalli regolari e viene avviato da `server.main()`, quindi budget e
   scadenza valgono anche senza client locale. `start_watchdog`/`stop_watchdog`/
   `watchdog_status` sono esposti in `control_state` e via `/api/compute/watchdog`;
   un tick rotto viene registrato in `lastError` senza uccidere il watchdog.
   Le operazioni sono protette da `threading.RLock` (test di concorrenza a 4 thread).
3. **Executor reale.** `compute/api.py::desktop_executor` costruisce il
   `DesktopActionExecutor` legato al `gate` e viene iniettato in `ControlService`:
   `execute_action` esegue davvero (o rifiuta con un motivo) invece di sollevare
   `ControlError`. Il kill switch, anche ripristinato dopo un riavvio, ferma
   l'executor.

## Revisione di verifica (Task 17b) — gap trovati nel pacchetto precedente

La verifica indipendente ha rilevato che tre requisiti di accettazione erano
dichiarati `passed` senza evidenza reale:

1. **Watchdog indipendente dal client.** `Watchdog`, `ResidueScanner` e
   `compute/recovery.py` erano referenziati **solo** dai test: nessun percorso di
   produzione li istanziava. Il requisito "una disconnessione locale non lascia
   una risorsa cloud senza watchdog" non era dimostrato.
2. **Kill switch.** `DesktopActionExecutor.emergency_stop()` esisteva ma non era
   raggiungibile: nessuna route, nessun controllo frontend, nessun rituale di
   attivazione/riabilitazione. Il requisito "il kill switch revoca lease, ferma
   automazioni e impedisce nuove azioni privilegiate" non era dimostrato.
3. **Control Center frontend.** `calcoloPanel()` mostrava solo inventario e
   profili: azioni, conferme, controllo umano, kill switch, lease, costi, daemon,
   snapshot e recovery non erano utilizzabili dal frontend.

Correzioni applicate: `agenthub/compute/control.py` (sorveglianza, kill switch,
autorizzazione fail-closed, recovery, proiezione di stato), route
`/api/compute/{control-state,kill-switch,kill-switch/release,recovery}` con audit
su `ledger.py`, `calcoloPanel()` esteso con gli stati loading/errore/offline/vuoto,
mappa di integrazione corretta (percorso `desktop_adapters/` inesistente rimosso,
nessuna tabella aggiunta). Nessun secondo motore di policy/approvazione/audit/segreto.


## Decisioni e deviazioni

Ogni deviazione dal piano deve indicare requisito, motivazione verificabile, alternativa scelta, impatto, test e approvatore quando necessario.
