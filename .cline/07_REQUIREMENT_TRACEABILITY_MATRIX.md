# Requirement Traceability Matrix — Pacchetto 6

Compilare con percorsi e prove reali; nessuna riga può restare senza test e UI se la funzione è stabile.

| Requisito | Task | Implementazione | Test | UI | Evidenza | Stato |
|---|---:|---|---|---|---|---|
| Terminali persistenti | 2 | `agenthub/terminal_sessions.py` | `tests/desktop/test_terminal_sessions.py` (14) + `test_terminal_sessions_api.py` (3) | superfici `progetto/terminale` (pre-esistente) + `/api/terminal-sessions` | commit `3bf5ce0` | done |
| Osservazione/azioni desktop | 3–4 | `agenthub/contracts/observation.py`, `desktop_observers.py`, `action_executor.py`, `human_arbiter.py` | `tests/desktop/test_observation_scope.py` (9), `test_action_executor.py` (10) | Control Center `org/calcolo` | commit `0623228`, `521f17b` | done |
| Performance Governor | 5–6 | `agenthub/performance/{inventory,benchmarks,profiles,profile_transaction}.py` | `tests/performance/*` (17) | Control Center `org/calcolo` (inventario + profili) | commit `89e47ff`, `1011fbb` | done |
| Compute Broker e backend | 7–10 | `agenthub/compute/{broker,lease_manager,provider}.py`, `adapters/{mounts,vm_backends,cloud_backends}.py` | `tests/compute/test_broker.py` (8), `test_local_backends.py` (9), `test_vm_backends.py` (7), `test_remote_backends.py` (9) | Control Center (proiezioni via API) | commit `b60e156`, `7cbe4ad`, `7b90736`, `6f6af80` | done |
| Daemon e isolamento | 11–12 | `agenthub/agent_daemon.py`, `agenthub/compute/isolation.py` | `test_daemon_protocol.py` (9), `test_isolation.py` (7) | — (backend; esposto via API) | commit `daa3179`, `7fcda28` | done |
| Costi/watchdog/recovery | 13,16,17b | `agenthub/compute/{watchdog,recovery,control}.py` | `test_watchdog.py` (9), `test_recovery.py` (6), `test_control_service.py` (20) | Control Center: kill switch, lease+costo, holder, residui, recovery | commit `46730c2`, `dbf82c7` | done |
| API e Control Center | 14,15,17b | `agenthub/compute/api.py`, `agenthub/compute/control.py`, `surfaces.py`, routes in `server.py` (`/api/compute/{control-state,kill-switch,recovery}`), `web/index.html` (`calcoloPanel`) | `tests/api/test_compute_desktop_api.py` (10), `tests/test_compute_control_center.py` (17), `tests/test_surfaces.py`, `TestShellStructure` | superficie `org/calcolo` | commit `ed29e46`, `e4b9e89` | done |
| Certificazione E2E | 17 | `tests/e2e/test_compute_desktop_journey.py` | E2E journey (5) + Review Focus 1–5 | — | commit `5747dee` | done |
| Sorveglianza kill switch (chiusura gap) | 17b | `agenthub/compute/control.py`, route `server.py`, `scripts/verify_compute_control.py` | `tests/compute/test_control_service.py` (20), `tests/api/test_compute_desktop_api.py` (10), `tests/test_compute_control_center.py` (17) | Control Center `org/calcolo` (kill switch + lease + recovery) | journey E2E PASS 19/FAIL 0 | done |
| Persistenza, scheduler e executor reale | 17c | `agenthub/compute/{lease_manager,broker,control}.py`, `agenthub/compute/api.py`, `store.py` (`compute_leases`, `compute_control`), route `server.py` | `tests/compute/test_lease_persistence.py` (31), `tests/api/test_compute_desktop_api.py` (19), `tests/test_compute_control_center.py` (22) | Control Center: stato watchdog, registrazione lease, persistenza dichiarata | journey E2E PASS 30/FAIL 0; quality gate verde | done |

## Review Focus

| Test | Esito |
|---|---|
| `test_secure_desktop_requires_human` | ✅ `tests/desktop/test_action_executor.py` |
| `test_cloud_watchdog_survives_client_disconnect` | ✅ `tests/compute/test_watchdog.py` |
| `test_mount_rejects_symlink_escape` | ✅ `tests/compute/test_local_backends.py` |
| `test_unavailable_backend_is_explicit` | ✅ `tests/compute/test_vm_backends.py` |
| `test_human_input_preempts_agent` | ✅ `tests/desktop/test_action_executor.py` |

