# Compute & Desktop Agency — Integration Map

> Prodotto da **Task 0** (preflight). Il piano `02_IMPLEMENTATION_PLAN.md` usa
> percorsi canonici `ryzhuk_os/…`; questo documento li mappa ai percorsi reali del
> repository **AgentHub / Ryzhuk OS**, dove il package è `agenthub` e il frontend è
> una SPA in `agenthub/web/index.html`. Nessun componente di policy, approval,
> audit, secrets, event bus, terminale, Governor o Observatory viene duplicato.

## 1. Radici reali e stack

| Aspetto | Valore reale |
|---|---|
| Package backend | `agenthub/` (non `ryzhuk_os/`) |
| Contratti tipizzati | `agenthub/contracts/` (dataclass frozen + `register_contract`) |
| Frontend | SPA `agenthub/web/index.html` (+ `vendor/`) — nessuna directory `frontend/` |
| Registry UI autorevole | `agenthub/surfaces.py` (`GET /api/surfaces`) |
| API server | `agenthub/server.py` (decorator `route(method, pattern)`, `ROUTES`) |
| Persistenza | SQLite `data/hub.sqlite3`, migrazioni esplicite in `agenthub/store.py` |
| Test runner | `unittest discover -s tests` (pytest presente ma canonico è unittest) |
| Lint / format / type | `ruff check`, `ruff format --check`, `mypy` |
| Gate completo | `python -m scripts.quality_gate` |
| Python | 3.14.7 (`.venv`) |

## 2. Baseline Task 0 (misurata)

| Comando | Esito |
|---|---|
| `ruff check agenthub scripts tests` | All checks passed |
| `ruff format --check agenthub scripts tests` | 254 files already formatted |
| `mypy agenthub scripts` | Success (149 source files) |
| `unittest discover -s tests` | **1401 test — OK (skipped=8)** |

## 3. Mappa canoni → reali (servizi da estendere, mai duplicare)

| Preoccupazione | Canone piano | Modulo reale | Marker autorevole |
|---|---|---|---|
| Policy | policy broker | `agenthub/permissions.py` | `__authoritative_service__ = "policy"` |
| Approval | approval broker | `agenthub/gate.py` | `__authoritative_service__ = "approval"` |
| Audit | audit ledger | `agenthub/ledger.py` | `__authoritative_service__ = "audit"` |
| Secrets | secrets broker | `agenthub/vault.py` (EventVault) + `store.py` `seal/unseal` | `__authoritative_service__ = "secrets"` |
| Event bus | event bus | `agenthub/events.py` (`dispatch`) + `event_buffer.py` | — |
| Terminale | (Task 2) | `agenthub/terminal.py` (`Terminal`, `_WinPty`, `_Pty`, `_Pipe`) | — |
| Observatory | cognitive observatory | `agenthub/observatory.py` | — |
| Governor | policy/autonomia | `agenthub/governor.py` | — |
| Router compute | compute broker | `agenthub/compute_router.py` (esistente, da estendere) | — |
| Desktop | desktop agency | `agenthub/desktop.py` (meccanica schermo/input) | — |

## 4. Mappe percorso Task 1–17

| Canone piano | Percorso reale adottato |
|---|---|
| `ryzhuk_os/desktop/domain/actions.*` | `agenthub/contracts/desktop_actions.py` (contratto tipizzato) |
| `ryzhuk_os/compute/domain/contracts.*` | `agenthub/contracts/compute.py` |
| `ryzhuk_os/desktop/services/terminal_sessions.*` | `agenthub/terminal_sessions.py` (estende `terminal.py`) |
| `ryzhuk_os/desktop/adapters/*` | `agenthub/desktop_adapters/` (screen/uia/ocr/input) |
| `ryzhuk_os/performance/**` | `agenthub/performance/` |
| `ryzhuk_os/compute/services/*` | `agenthub/compute/` |
| `ryzhuk_os/compute/adapters/*` | `agenthub/compute/adapters/` |
| `ryzhuk_os/api/compute.py`, `desktop.py` | route in `agenthub/server.py` + `agenthub/compute/api.py`, `agenthub/desktop/api.py` |
| `ryzhuk_os/events/compute.py` | `agenthub/contracts/events.py` (EventEnvelope) + `agenthub/compute/events.py` |
| `frontend/src/features/compute-control/` | superfici `controllo/*` in `agenthub/surfaces.py` + sezione `index.html` |
| `tests/compute|desktop|performance/` | `tests/compute/`, `tests/desktop/`, `tests/performance/` |
| `agent_daemon/` | `agenthub/agent_daemon/` |

## 5. Strategia migrazione database

`store.py` non usa un framework: lo schema è creato se mancante e alterato con
step espliciti (vedi `SCHEMA` e le istruzioni `ALTER TABLE`/`CREATE TABLE IF NOT
EXISTS`). Le nuove tabelle (compute_leases, compute_requests, desktop_actions,
terminal_sessions, performance_profiles, snapshot, cost_events, agent_daemons)
saranno aggiunte come `CREATE TABLE IF NOT EXISTS` idempotenti, con colonne
nuove via `ALTER TABLE` guardato da `PRAGMA table_info`. Nessun dato esistente
viene toccato; i file di backup restano sotto `data/backup/`.

## 6. Vincoli di integrazione

- Ogni azione desktop/compute passa da `gate.Gate.check` / `permissions.state`
  e viene registrata in `ledger.Ledger`.
- I segreti (credenziali cloud/SSH, token daemon) passano da `store.seal`/`vault`;
  mai in prompt, transcript o log.
- Gli eventi pubblicati si agganciano a `events.dispatch`/`event_buffer`.
- Le superfici nuove si registrano in `surfaces.py` (unica fonte UI) e non
  vengono duplicate altrove.
