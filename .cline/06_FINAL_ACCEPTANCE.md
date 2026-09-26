# Final Acceptance — Pacchetto 6

Ogni voce richiede comando, risultato ed evidenza.

## Desktop e terminali

- [x] PowerShell, CMD, Bash/WSL e SSH persistono e si riconnettono. — `terminal_sessions.py`, `tests/desktop/test_terminal_sessions.py` (14 OK)
- [x] Transcript e schermate rispettano scope e redazione. — `guardrails.redact` riusato; `test_terminal_sessions.py::test_secret_is_redacted_from_transcript`
- [x] UI Automation/accessibility precedono OCR e coordinate. — `contracts/observation.py` (STRATEGY_PRIORITY)
- [x] Input umano interrompe l'agente; kill switch verificato. — `human_arbiter.py`, `test_action_executor.py` (10 OK)
- [x] UAC/secure desktop non vengono aggirati. — `test_secure_desktop_requires_human` (PAUSED + holder=uac)

## Prestazioni

- [x] Inventario hardware/runtime distingue unknown da zero. — `performance/inventory.py`, `test_inventory.py`
- [x] Profili mostrano impatto e reversibilità. — `performance/profiles.py`
- [x] Benchmark prima/dopo e rollback regressione verificati. — `test_profile_rollback.py::test_regression_triggers_automatic_rollback`

## Compute

- [x] Request, offerte, lease e stati sono validati e auditati. — `contracts/compute.py`, `test_contracts.py`
- [x] Backend indisponibile non restituisce successo. — `test_unavailable_backend_is_explicit`
- [x] Backend locale end-to-end e backend remoto autorizzato/mock verificati. — `tests/e2e/test_compute_desktop_journey.py`
- [x] Proxmox e adapter VM hanno contract test. — `test_vm_backends.py`
- [x] Mount nega escape via symlink/junction. — `test_mount_rejects_symlink_escape`
- [x] Daemon usa identità temporanea, heartbeat e checksum. — `agent_daemon.py`, `test_daemon_protocol.py`
- [x] Workspace multi-agente isolati e collisioni impedite. — `compute/isolation.py`, `test_isolation.py`
- [x] Budget/watchdog funzionano senza client locale. — `test_cloud_watchdog_survives_client_disconnect` + percorso di produzione `compute/control.py::ControlService.sweep` (`tests/compute/test_control_service.py::TestWatchdogWithoutClient`, 6 OK) + **tick autonomo** `WatchdogScheduler` (`tests/compute/test_lease_persistence.py::TestWatchdogScheduler`, 6 OK)
- [x] Terminazione e fine fatturazione sono verificate separatamente. — `test_watchdog.py::TestBillingFinalizedDistinctFromTerminated` + `test_termination_is_distinct_from_finalized_billing`
- [x] Kill switch revoca lease, ferma automazioni e resta reversibile. — `ControlService.kill_switch` / `release_kill_switch`; `tests/compute/test_control_service.py::TestKillSwitch` (5 OK); route `/api/compute/kill-switch`, audit `comando/kill-switch`; **sopravvive al riavvio** (`TestKillSwitchPersistence`, 4 OK)
- [x] Le lease sopravvivono a un riavvio. — tabella `compute_leases` (`store.py`), `LeaseManager(store)`, `TestLeasePersistence` (7 OK) incluso round-trip SQLite reale

## Frontend e qualità

- [x] Control Center espone ogni capacità stabile. — superficie `org/calcolo` + `calcoloPanel()`: inventario, profili, kill switch, lease sorvegliate con costo, holder del controllo, residui, recovery, **stato del watchdog e registrazione di una lease**. `tests/test_compute_control_center.py` (22 OK) impedisce regressioni.
- [x] Stati vuoto/loading/errore/offline/permesso presenti. — `calcoloPanel()`: `caricamento…`, `errore:`, ramo `offline` esplicito, `<div class="void">` per gli elenchi vuoti, `ignoto` per i sensori mancanti.
- [x] Suite, lint, typecheck, build, migration ed E2E verdi. — `python -m scripts.quality_gate` **EXIT 0**: ruff, `ruff format --check` (308 file), `mypy` (176 file), `unittest -W error::ResourceWarning` **1612 OK (skip=8)**; `python -m scripts.verify_compute_control` **PASS 19 / FAIL 0**
- [x] Ledger e matrice completi; revisione finale senza blocker. — questo file + `07_REQUIREMENT_TRACEABILITY_MATRIX.md`
