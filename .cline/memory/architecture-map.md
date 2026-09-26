# Architecture Map

| Capacità | Componente canonico | Contratto/API | Test | Frontend |
|---|---|---|---|---|
| Terminali persistenti | `agenthub/terminal_sessions.py` | `/api/terminal-sessions` | `tests/desktop/test_terminal_sessions*.py` | `progetto/terminale` |
| Osservazione desktop | `agenthub/desktop_observers.py` | `contracts/observation.py` | `tests/desktop/test_observation_scope.py` | `org/calcolo` |
| Azioni desktop sorvegliate | `agenthub/action_executor.py` + `agenthub/human_arbiter.py` | `contracts/desktop_actions.py` | `tests/desktop/test_action_executor.py` | `org/calcolo` |
| Performance Governor | `agenthub/performance/*` | `/api/compute/{inventory,profiles}` | `tests/performance/*` | `org/calcolo` |
| Compute Broker | `agenthub/compute/{broker,lease_manager,provider}.py` | `contracts/compute.py` | `tests/compute/test_broker.py` | `org/calcolo` |
| Sorveglianza e kill switch | `agenthub/compute/control.py` | `/api/compute/{control-state,kill-switch,kill-switch/release,recovery}` | `tests/compute/test_control_service.py` | `org/calcolo` (`calcoloPanel`) |

## Confini

- Moduli autorevoli (uno solo per preoccupazione, guardato da `tests/test_architecture.py`):
  - policy e permessi → `agenthub/permissions.py`
  - approvazione → `agenthub/gate.py`
  - audit → `agenthub/ledger.py`
  - segreti → `agenthub/vault.py` + `store.seal`/`unseal`
- Store autorevoli: SQLite `data/hub.sqlite3` (`agenthub/store.py`); registro firmato su file via `agenthub/ledger.py`.
- Dipendenze consentite: i moduli `compute/*`, `performance/*` e `desktop*` possono dipendere da `contracts/*`, `gate`, `permissions`, `ledger`, `guardrails`, `terminal`, `desktop`; non possono reimplementarli.
- Integrazioni esterne: adapter provider/VM/cloud dietro `compute/provider.py`; nessuna chiamata reale nei test.
- Percorsi da non modificare: `.clinerules/00-08`, `.cline/memory/`, moduli autorevoli elencati sopra.
