# Potatura giro 2: rotte di `server.py` chiamate davvero e moduli raggiunti solo da rotte morte

**Sintesi**
1. Delle 344 rotte di `server.py`, 229 sono chiamate da `web/index.html`, `cli.py` o `scripts/` (219 dal pannello web); 115 (1.556 righe di gestori) non le chiama nessuno. Di queste 115, 24 servono client esterni (adattatore .NET 18, MCP 1, A2A 1, accesso/SSO 4) e vanno tenute.
2. I moduli raggiunti SOLO da rotte mai chiamate sono pochi: **6 CANDIDATI, 2.065 righe** (`team_dev` 1.083, `role_eval` 728, `design_tokens` 75, `feature_flags` 69, `openapi` 56, `prompt_studio` 54). Nessuno è citato nella sez. 2 del piano come tappa futura. Sul secondo giro il guadagno è piccolo: le 62.359 righe raggiungibili dal server restano quasi tutte raggiunte dagli import dei moduli autorevoli (`store`, `hub`, `governor`).
3. Altri 7 moduli (1.840 righe: `model_gateway`, `failure_memory`, `context_builder`, ...) hanno rotte proprie mai chiamate, ma li importa un modulo usato: restano USATO. Taglio più utile: le **rotte** mai chiamate (sez. 3), non i moduli. Il metodo per i moduli è generoso (propaga dagli import) e non sa se una funzione importata viene davvero eseguita: vedi «Cosa NON ho verificato».

## Premessa: metodo

- **Rotte.** In `server.py` sono definite con il decoratore `@route(metodo, regex)` (`server.py:506`, lista `ROUTES`, 344 funzioni): ricavate con `ast`. Fuori da `ROUTES` il `Handler` serve a mano: `/`, `/events` (SSE), `/terminal` (WebSocket), `/vendor/*` e il prefisso `/api/assistant/v1/*` (adattatore, anche 4 rotte proxy in `ROUTES`).
- **Chiamanti.** Ho preso ogni stringa `'/api/...'` (apice, virgolette, backtick) in `web/index.html`, `cli.py` e `scripts/*` e l'ho confrontata con le regex delle rotte, anche per metodo quando il metodo si legge vicino alla stringa (`api('POST', ...)`, `method:`). I `${...}` valgono un id finto. Nel JS non c'è un prefisso `/api` ripetuto o costruito da costanti (grep fatto). In `web/` ci sono solo `index.html` e `vendor/` (xterm, cytoscape, codemirror, brand: nessuna chiamata a `/api`).
- **Moduli.** Grafo di import con `ast` su `ryzhuk_os/` (statici e pigri). Dentro `server.py` ho seguito i nomi: un modulo conta come usato dal server se lo nomina il codice che gira all'avvio (assegnazioni, classi, `main`) o un gestore di rotta chiamata, con le funzioni d'appoggio che questi chiamano. Poi propago dagli import dei moduli usati, **ignorando gli import mai usati nel file che li fa**. Radici sempre USATO: moduli autorevoli (`permissions, gate, ledger, vault, store, governor, cost_governor, tool_catalog, durable`, `contracts/*`), quelli importati da `cli.py` e da `scripts/*.py`.
- Script e dati grezzi: `C:/Users/volob/.claude/jobs/d2498ebb/tmp/w/` (`rotte2.py`, `mod.py`, `match2.json`, `mod*.json`).

### Dubbi sui URL costruiti nel JS (dichiarati)
- URL a pezzi tipo `'/api/workflows/' + id + '/run'`: li ho ricomposti con un'espressione regolare sul testo (`id` finto) e riscontrati a mano su `web/index.html:3522, 3550, 4149, 4163, 4743, 4775, 8336-8340`. Per `cli.py:748,757,993` (`"/api/rooms/" + room["id"] + "/turn"`, `f"/api/servers/{...}/probe"`) l'espressione non arriva e li ho assegnati a mano: **CHIAMATE** (`rooms/*/turn`, `servers/*/probe`).
- `assistantFetch(metodo, percorso)` (`index.html:8461`) e `api('POST', percorso, ...)` (`:3037`, `:10511`, `:11022`) ricevono il percorso in una variabile: le stringhe che lo compongono sono tutte letterali e le ho trovate. Nessun URL tirato fuori da dati (JSON del server, `data-*` con percorso intero): non l'ho cercato oltre il grep sui prefissi `/api`.
- Se un metodo non si legge vicino alla stringa, la rotta conta come chiamata con qualunque metodo: può sovrastimare le chiamate (mai sottostimare).
- `cli.py a2a-send <url>` manda a un URL qualunque: può colpire `/api/a2a/rpc` di un altro server o del nostro. Messa tra le rotte «non chiamate» ma con nota.

## 1. Rotte (344)

| Chiamata da | Rotte |
|---|---|
| `web/index.html` | 219 |
| `cli.py` | 36 (di cui solo CLI: 8) |
| `scripts/verify_compute_control.py` | 12 (di cui solo script: 2) |
| **Totale con almeno un chiamante** | **229** |
| **Mai chiamate** | **115** (1.556 righe di gestori in `server.py`) |

## 2. Moduli: tabella dei verdetti

Moduli raggiunti dall'albero di `server.py`: 229 (62.359 righe, `server.py` compreso, 7.274).

### CANDIDATI (raggiunti solo da rotte mai chiamate)

Prova comune: nessun modulo usato li importa (import mai usati esclusi), nessuna rotta chiamata li nomina, nessuno in `cli.py` né in `scripts/`; il piano `2026-12-08-plancia-squadra.md` non li cita nella sez. 2.

| modulo | righe | prova (rotte mai chiamate: metodo, regex, riga in `server.py`) | verdetto |
|---|---|---|---|
| `team_dev` | 1.083 | 10 rotte `/api/team-dev/*` (`:4033-4178`, 131 righe): observation, settings GET/PUT, propose, proposals, detail, experiment, apply, undo, reject. Nessun URL `team-dev` in `web/`, `cli.py`, `scripts/`. Test: `test_team_dev.py`, `test_team_dev_routes.py`. Nessun documento lo cita. Importa `role_eval`. | CANDIDATO |
| `role_eval` | 728 | Solo da `team_dev` (`team_dev.py:46`) e da 3 rotte `/api/local-model-profiles/{id}/role-eval[...]` (POST run `:3923`, GET latest `:3951`, POST promote `:3968`, 71 righe), mai chiamate. Test: 5 file `test_role_eval*.py`, citato in `test_architecture_costs.py`. Documenti: `docs/riuso/H-mission-control.md`, `.cline/memory/active-task.md`. | CANDIDATO (cade con `team_dev`, ma vive anche con le sue rotte) |
| `design_tokens` | 75 | `GET /api/design-tokens` (`:1858`). Nessun chiamante. Test `test_design_tokens.py`; voce in `.cline/memory/contract-registry.md`. | CANDIDATO |
| `feature_flags` | 69 | `GET /api/features`, `POST /api/features/{nome}` e `.../reset` (`:1757-1776`). Nessun chiamante, nessun altro modulo la importa. Test `test_feature_flags.py`. | CANDIDATO |
| `openapi` | 56 | `POST /api/openapi/discover` (`:1481`). Nessun chiamante. Test: `test_ryzhuk_os.py`, `test_architecture_costs.py`; docs `MANUALE.md`, due piani vecchi del 2026-09-23, registro contratti. | CANDIDATO |
| `prompt_studio` | 54 | `GET /api/prompt-templates`, `POST /api/prompt-templates/{nome}/render` (`:4350-4356`). Nessun chiamante. Nota: la sez. 3 del piano (riga 328) dice che `prompt_studio.py:13-17` **resta** (riferimenti a Office), ma non lo dà come uso futuro. Test `test_prompt_studio.py` (e `test_feature_flags.py`). | CANDIDATO (con avvertenza sul piano) |

**Totale righe dei CANDIDATI: 2.065** (6 moduli; più circa 248 righe di gestori in `server.py`: 20 rotte).

### TAPPE FUTURE tra i moduli che hanno rotte mai chiamate

Nessuno dei 6 candidati. Moduli che il piano sez. 2 cita e che restano USATO:
| modulo | righe | prova | verdetto |
|---|---|---|---|
| `context_builder` | 343 | Importato da `organization` (usato). Le sue 3 rotte `/api/context/*` non le chiama nessuno. S12 lo cambia (filtro privacy, `context_builder.py:94`). | USATO (TAPPA FUTURA S12) |
| `weave_bridge` | 299 | Import pigro in `store.py:679` (`weave_record`), voce del catalogo. Piano S05 (fatta), S10b (`WeaveGateway`). | USATO (TAPPA FUTURA S10b) |
| `worktree` | 98 | `user_tools`, `weave_bridge`. Citato in 5 righe della sez. 2 (S15b, S16a). | USATO (TAPPA FUTURA S15b/S16a) |

### USATI (non da potare), per area

Nessuna riga è stata ricontata a mano: i totali sono la somma di `wc` per file.

| area | moduli | righe | come sono stati raggiunti |
|---|---|---|---|
| A. Autorevoli: `contracts/*` (30), `cost_governor` 688, `durable` 1.088, `gate` 194, `governor` 255, `ledger` 354, `permissions` 812, `store` 3.414, `tool_catalog` 479, `vault` 105 | 40 | 13.281 | regola |
| B. Usati dal codice di avvio o dalle rotte chiamate di `server.py`, o da `cli`/`scripts` | 82 | 31.605 | nome citato nel codice vivo |
| C. Sette moduli con rotte proprie mai chiamate (sotto), ma importati da un modulo usato | 7 | 1.840 | propagazione |
| D. Caricati dall'avvio con un import in testa al file da un modulo usato | 90 | 12.830 | propagazione |
| E. Importati solo in modo pigro da un modulo usato | 4 | 738 | propagazione, condizionale |
| **Totale USATI** | **223** | **60.294** | |

(223 + 6 candidati = 229 moduli; 60.294 + 2.065 = 62.359.)

**B** (82, 31.605 righe), nell'ordine `server` 7.274, `hub` 1.985, `providers` 1.347, `assistant_adapter` 1.255, `mission` 946, `division_bundle` 806, `memory_curator` 766, `governed_runtime` 724, `local_model_profile` 647, `hierarchical_memory` 594, `compute.control` 594, `local_team` 597, `workflows` 530, `schedule` 492, `connectors` 439, `behavior_profiles` 407, `router` 411, `fs_browser` 401, `dataset` 397, `catalog` 381, `dashboard` 363, `terminal` 354, `pricing` 355, `assistant_proxy` 348, `grafica_api` 313, `lsp` 323 e altri 54 più piccoli (elenco completo in `tmp/w/groups.json`).

**C** (7 moduli, 1.840 righe): `model_gateway` 729 (importato da `governed_runtime`, `execution_engine`, `dashboard`, `cost_model_router`, `capability_registry`; solo `POST /api/models/route` lo nomina nel server e non è chiamata), `failure_memory` 417 (da `store`, `selfedit`; rotta `POST /api/failures/lookup-before-fix` mai chiamata), `context_builder` 343 (da `organization`), `execution_plane` 142 (da `governed_runtime`, `operating_spine`, `agent_execution`; rotta `POST /api/operating/execute` mai chiamata), `intake` 100 (da `governor`), `model_evaluation` 55 (da `promotion`, `transition_awareness`), `events` 54 (da `hub`, `mission`, `schedule`).

**D** (90 moduli, 12.830 righe), tra i più grossi: `desktop` 977, `code_memory` 863, `vault_key` 489, `offices` 454, `work_orders` 393, `tools` 354, `native_edit` 352, `knowledge` 331, `durable_execution` 326, `context_broker` 294, `cost_model_router` 293, `memory` 281, `capability_registry` 211. Qui il verdetto USATO è il più debole: sono caricati dall'avvio perché un modulo usato li importa, ma non ho verificato che il codice del chiamante li esegua.

**E** (4, 738 righe): `weave_bridge` 299 (import in `store.py:679`), `bridge_process` 238 (da `weave_bridge`), `local_catalog_sync` 103 (`dashboard.py:72`), `worktree` 98 (da `user_tools`, `weave_bridge`).

## 3. Rotte mai chiamate: quelle da tenere comunque e quelle da valutare

Le 115 rotte, per famiglia (righe di gestore tra parentesi). Qui il guadagno è più grande che sui moduli, ma toglierle è cosa da capo e da piano.

- **Ingresso esterno, da tenere (24, 531 righe):**
  - `/api/assistant-adapter/v1/*`: 18 rotte, 407 righe. Le chiama il servizio .NET separato (T-017), non il browser.
  - `/api/mcp/rpc` (19) e `/api/a2a/rpc` (44): client MCP e agenti esterni.
  - `/api/login`, `/api/logout`, `/api/session`, `/api/sso/callback` (46): accesso e ritorno da SSO fuori dal pannello.
- **Altre (91, 1.025 righe), da decidere col capo:**
  - `/api/marketplace` 10 (239): nessun URL `marketplace` in `web/`, `cli.py` o `scripts/`.
  - `/api/team-dev` 10 (131): coincide col candidato `team_dev`.
  - `/api/models` 5 (96), `/api/local-model-profiles` 3 (71, role-eval), `/api/model-lab` 4 (51), `/api/operating` 4 (47), `/api/integrations` (35), `/api/failures` 2 (32), `/api/evaluations/promote` (30), `/api/code-memory` 6 (29), `/api/features` 3 (22), `/api/events` 4 (20), `/api/context` 3 (19), `/api/workflows/{id}/trigger` (17), `/api/data` 4 (17), `/api/users` 2 (16), `/api/skills` 3 (14), `/api/tools/breaker` (14), `/api/terminal-sessions/*/reconnect` (12), `/api/openapi` (12), `/api/intake` (12), `/api/prompt-templates` 2 (9), il resto sotto 10 righe.
  - Lista completa e righe: `tmp/w/unc_final.json` (indici in `tmp/w/ru.json`).
- Attenzione: i test del progetto chiamano parte di queste rotte (non contano come uso, ma vanno spostati o tolti insieme).
- Le rotte che il piano sez. 2 cita (`/api/offices*`, `/api/offices/staff`, `/api/squads/roles`, `POST /api/playground`) sono tutte **chiamate** dal pannello; `/api/offices/staffing` anche.

## Cosa NON ho verificato

- Esecuzione reale: non ho avviato la plancia né tracciato le chiamate a runtime. «Chiamata» = c'è una stringa che la nomina nel JS, nella CLI o negli script.
- Funzioni importate ma mai eseguite: se un modulo usato importa `X` in testa al file e lo usa solo in una funzione che nessuno chiama, `X` risulta USATO. È il limite più grosso (gruppi D ed E, 13.568 righe): serve un'analisi a livello di funzione, non fatta.
- URL costruiti da dati ricevuti dal server (percorsi dentro JSON) e i metodi non leggibili vicino alla stringa (vedi sopra).
- Client esterni ai tre ingressi (servizio .NET, MCP, agenti A2A): non sono nei tre ingressi chiesti, quindi le loro rotte risultano «mai chiamate»; vanno tenute.
- Moduli e righe come nel checkout attuale (`main`, `fe9525e`); per `ryzhuk_os/web/vendor/` solo la ricerca di `/api`.
- Non ho riletto la sez. 2 del piano riga per riga contro ogni modulo: ho cercato il nome del modulo (grep) nelle righe 131-250; un modulo non citato potrebbe servire a codice nuovo di una tappa.
- Non ho toccato nulla nel repo.
