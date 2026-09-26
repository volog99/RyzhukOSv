# Compute & Desktop Agency — Integration Map

> Prodotto da **Task 0** (preflight). Il piano `02_IMPLEMENTATION_PLAN.md` usa
> percorsi canonici `ryzhuk_os/…`; questo documento li mappa ai percorsi reali del
> repository **Ryzhuk OS / Ryzhuk OS**, dove il package è `ryzhuk_os` e il frontend è
> una SPA in `ryzhuk_os/web/index.html`. Nessun componente di policy, approval,
> audit, secrets, event bus, terminale, Governor o Observatory viene duplicato.

## 1. Radici reali e stack

| Aspetto | Valore reale |
|---|---|
| Package backend | `ryzhuk_os/` (non `ryzhuk_os/`) |
| Contratti tipizzati | `ryzhuk_os/contracts/` (dataclass frozen + `register_contract`) |
| Frontend | SPA `ryzhuk_os/web/index.html` (+ `vendor/`) — nessuna directory `frontend/` |
| Registry UI autorevole | `ryzhuk_os/surfaces.py` (`GET /api/surfaces`) |
| API server | `ryzhuk_os/server.py` (decorator `route(method, pattern)`, `ROUTES`) |
| Persistenza | SQLite `data/hub.sqlite3`, migrazioni esplicite in `ryzhuk_os/store.py` |
| Test runner | `unittest discover -s tests` (pytest presente ma canonico è unittest) |
| Lint / format / type | `ruff check`, `ruff format --check`, `mypy` |
| Gate completo | `python -m scripts.quality_gate` |
| Python | 3.14.7 (`.venv`) |

## 2. Baseline Task 0 (misurata)

| Comando | Esito |
|---|---|
| `ruff check ryzhuk_os scripts tests` | All checks passed |
| `ruff format --check ryzhuk_os scripts tests` | 254 files already formatted |
| `mypy ryzhuk_os scripts` | Success (149 source files) |
| `unittest discover -s tests` | **1401 test — OK (skipped=8)** |

## 3. Mappa canoni → reali (servizi da estendere, mai duplicare)

| Preoccupazione | Canone piano | Modulo reale | Marker autorevole |
|---|---|---|---|
| Policy | policy broker | `ryzhuk_os/permissions.py` | `__authoritative_service__ = "policy"` |
| Approval | approval broker | `ryzhuk_os/gate.py` | `__authoritative_service__ = "approval"` |
| Audit | audit ledger | `ryzhuk_os/ledger.py` | `__authoritative_service__ = "audit"` |
| Secrets | secrets broker | `ryzhuk_os/vault.py` (EventVault) + `store.py` `seal/unseal` | `__authoritative_service__ = "secrets"` |
| Event bus | event bus | `ryzhuk_os/events.py` (`dispatch`) + `event_buffer.py` | — |
| Terminale | (Task 2) | `ryzhuk_os/terminal.py` (`Terminal`, `_WinPty`, `_Pty`, `_Pipe`) | — |
| Observatory | cognitive observatory | `ryzhuk_os/observatory.py` | — |
| Governor | policy/autonomia | `ryzhuk_os/governor.py` | — |
| Router compute | compute broker | `ryzhuk_os/compute_router.py` (esistente, da estendere) | — |
| Desktop | desktop agency | `ryzhuk_os/desktop.py` (meccanica schermo/input) | — |

## 4. Mappe percorso Task 1–17

| Canone piano | Percorso reale adottato |
|---|---|
| `ryzhuk_os/desktop/domain/actions.*` | `ryzhuk_os/contracts/desktop_actions.py` (contratto tipizzato) |
| `ryzhuk_os/compute/domain/contracts.*` | `ryzhuk_os/contracts/compute.py` |
| `ryzhuk_os/desktop/services/terminal_sessions.*` | `ryzhuk_os/terminal_sessions.py` (estende `terminal.py`) |
| `ryzhuk_os/desktop/adapters/*` | `ryzhuk_os/desktop.py` (cattura schermo e input) + `ryzhuk_os/desktop_observers.py` (scope/negazione) + `ryzhuk_os/action_executor.py` (esecuzione) + `ryzhuk_os/human_arbiter.py` (arbitro). Nessuna directory `desktop_adapters/` viene creata: gli adapter dello schermo vivono dietro i protocolli `WindowSource`/`executor` iniettabili. |
| `ryzhuk_os/performance/**` | `ryzhuk_os/performance/` |
| `ryzhuk_os/compute/services/*` | `ryzhuk_os/compute/` |
| `ryzhuk_os/compute/adapters/*` | `ryzhuk_os/compute/adapters/` |
| `ryzhuk_os/api/compute.py`, `desktop.py` | route in `ryzhuk_os/server.py` + `ryzhuk_os/compute/api.py`, `ryzhuk_os/compute/control.py` |
| `ryzhuk_os/events/compute.py` | `ryzhuk_os/contracts/events.py` (EventEnvelope) + audit via `ryzhuk_os/ledger.py` |
| `frontend/src/features/compute-control/` | superfici `controllo/*` in `ryzhuk_os/surfaces.py` + sezione `index.html` |
| `tests/compute|desktop|performance/` | `tests/compute/`, `tests/desktop/`, `tests/performance/` |
| `agent_daemon/` | `ryzhuk_os/agent_daemon/` |

## 5. Strategia migrazione database

`store.py` non usa un framework: lo schema è creato se mancante e alterato con
step espliciti (vedi `SCHEMA` e le istruzioni `ALTER TABLE`/`CREATE TABLE IF NOT
EXISTS`).

**Stato effettivo del Pacchetto 6 (dopo Task 17c):** sono state aggiunte **due
tabelle**, `compute_leases` e `compute_control`, create con `CREATE TABLE IF NOT
EXISTS` dentro `SCHEMA` — quindi idempotenti al primo avvio su un database
esistente, senza toccare dati preesistenti e senza `ALTER TABLE`.

La persistenza è **opzionale e iniettata**: `LeaseManager(store)` rispecchia ogni
`put`/`transition` su SQLite e ricostruisce i contratti al riavvio; senza store
resta in memoria. Le colonne sono una proiezione comoda per le query, mentre il
contratto intero vive nel campo `contract` (JSON): una sola verità. Lo stesso
vale per `compute_control` (kill switch, holder, ultimo giro del watchdog) e per
il costo corrente (`hourly_usd`, `elapsed_hours`), così un riavvio non azzera
budget né sorveglianza.

Azioni desktop, sessioni terminale e profili prestazionali restano in memoria di
dominio; l'**audit** di ogni operazione sensibile passa da `ledger.py` (catena
firmata su file) e non richiede schema.

Per estensioni future la regola resta: `CREATE TABLE IF NOT EXISTS` idempotente,
colonne nuove via `ALTER TABLE` guardato da `PRAGMA table_info`, nessun dato
esistente toccato, backup sotto `data/backup/`.

## 6. Vincoli di integrazione

- Ogni azione desktop/compute passa da `gate.Gate.check` / `permissions.state`
  e viene registrata in `ledger.Ledger`.
- I segreti (credenziali cloud/SSH, token daemon) passano da `store.seal`/`vault`;
  mai in prompt, transcript o log.
- Gli eventi pubblicati si agganciano a `events.dispatch`/`event_buffer`.
- Le superfici nuove si registrano in `surfaces.py` (unica fonte UI) e non
  vengono duplicate altrove.
