# Architecture Map

| Capacità | Componente canonico | Contratto/API | Test | Frontend |
|---|---|---|---|---|
| Terminali persistenti | `ryzhuk_os/terminal_sessions.py` | `/api/terminal-sessions` | `tests/desktop/test_terminal_sessions*.py` | `progetto/terminale` |
| Osservazione desktop | `ryzhuk_os/desktop_observers.py` | `contracts/observation.py` | `tests/desktop/test_observation_scope.py` | `org/calcolo` |
| Azioni desktop sorvegliate | `ryzhuk_os/action_executor.py` + `ryzhuk_os/human_arbiter.py` | `contracts/desktop_actions.py` | `tests/desktop/test_action_executor.py` | `org/calcolo` |
| Performance Governor | `ryzhuk_os/performance/*` | `/api/compute/{inventory,profiles}` | `tests/performance/*` | `org/calcolo` |
| Compute Broker | `ryzhuk_os/compute/{broker,lease_manager,provider}.py` | `contracts/compute.py` | `tests/compute/test_broker.py` | `org/calcolo` |
| Sorveglianza e kill switch | `ryzhuk_os/compute/control.py` | `/api/compute/{control-state,kill-switch,kill-switch/release,recovery}` | `tests/compute/test_control_service.py` | `org/calcolo` (`calcoloPanel`) |

## Confini

- Moduli autorevoli (uno solo per preoccupazione, guardato da `tests/test_architecture.py`):
  - policy e permessi → `ryzhuk_os/permissions.py`
  - approvazione → `ryzhuk_os/gate.py`
  - audit → `ryzhuk_os/ledger.py`
  - segreti → `ryzhuk_os/vault.py` + `store.seal`/`unseal`
- Store autorevoli: SQLite `data/hub.sqlite3` (`ryzhuk_os/store.py`); registro firmato su file via `ryzhuk_os/ledger.py`.
- Registro contratti: `.cline/memory/contract-registry.md` è la vista unica di rotte e
  contratti; `scripts/verify_contract_registry.py` la ricontrolla contro
  `ryzhuk_os/server.py` e `ryzhuk_os/contracts/` (check `registry` del quality gate).
- Dipendenze consentite: i moduli `compute/*`, `performance/*` e `desktop*` possono dipendere da `contracts/*`, `gate`, `permissions`, `ledger`, `guardrails`, `terminal`, `desktop`; non possono reimplementarli.
- Integrazioni esterne: adapter provider/VM/cloud dietro `compute/provider.py`; nessuna chiamata reale nei test.
- Percorsi da non modificare: `.clinerules/00-08`, `.cline/memory/`, moduli autorevoli elencati sopra.
