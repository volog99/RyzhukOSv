# Piano — «Mappa delle connessioni» (Ryzhuk OS)

> Spec di riferimento: `docs/superpowers/specs/2026-12-10-mappa-connessioni-design.md` (ok del capo 11/12/2026, unita con #59).
> Fonte dei nodi: `docs/superpowers/specs/2026-12-09-progetti-uscite.md`, tabelle A e B.

- **Base:** `main` @ 754dd54; file e simboli verificati con `grep` l'11/12/2026. I numeri di riga della spec sono vecchi:
  qui valgono i **nomi** e, dove aiuta, le righe di 754dd54.
- **Tappe:** quelle della spec §11, con una divisione: MC6 diventa **MC6a** (pagina) e **MC6b** (stile hi-tech). In tutto 9.
- **Modelli:** regola «Opus per contratti, sicurezza, store, server»: MC0, MC1, MC5 passano da Sonnet (spec §11) a Opus.
- **Approvazione:** il piano lo approva Carlo. MC0 e MC1 si eseguono subito.

## 0. Scarti fra spec e codice (la spec non si cambia: decide Carlo)

| # | Scarto | Cosa fa il piano |
|---|---|---|
| 1 | B7 (webhook degli eventi) è stata **tolta** in G1 (#63): `events.py` non esiste, la riga B7 dice «TOLTA». La spec la tiene in §3 (nodo «Webhook degli eventi»), §4, criteri 2 e 4 e MC3b | Nessun nodo per B7: sta in `REMOVED_EXITS`; nessun gancio su `events._send` |
| 2 | La riga MC2 (§11) lega A4 a `installed_models_detailed`; la tabella delle uscite dice A4 = `ollama_quick_test` | MC2 aggancia **tutte e due** al nodo `ollama` |
| 3 | §6 dice «nessun nuovo permesso» e subito dopo «capacità nuova `mappa_lettura`»; §11 non la assegna | `mappa_lettura` (`default=ON`) nasce in MC5, controllata insieme a `is_admin` |
| 4 | §4: il conteggio delle redazioni usa il `removed` di `outbound`, che conta byte e solo i segreti letterali; le credenziali (`guardrails.redact_credentials`) e i dati personali non sono contati | MC1 conta le **sostituzioni** di tutti e tre i passaggi |
| 5 | Criterio 12 è su MC0 e su MC1 | MC0: id opaco `unknown-<n>` e campo `domain`; MC1: parser e file della Public Suffix List |

## 1. Vincoli per ogni tappa

- Branch da `main` aggiornato, worktree proprio; lettura della sezione di spec indicata e di `errori.md`; errori nuovi in
  `docs/ottimizzazione/errori-<tappa>.md`. TDD con la prova rossa scritta nella PR.
- **Regola d'oro (§4):** destinazione, direzione, quantità, tempo. Mai valore, testo, percorso d'URL, nome di file. Il nodo si
  ricava **dal punto di chiamata**, non dall'URL.
- **Il misuratore non blocca mai (§4, criteri 8-9):** ogni funzione in `try`, errori contati in `meter_errors`, lock proprio
  (mai `Store._lock`), nessun lock durante la rete, nessuna scrittura su disco dentro un gancio (§6, criterio 17).
- Nessuna dipendenza e nessuna libreria grafica (§1, §7). Python 3.10. Test senza rete e senza `data/`.
- Contratto o rotta nuovi: `.cline/memory/contract-registry.md` e `scripts/verify_contract_registry.py` (si lancia con
  `python -m scripts.verify_contract_registry`).
- Chi aggiunge o sposta primitive di uscita aggiorna `tests/uscite_approvate.json` ed esegue
  `python -m pytest tests/test_egress_choke.py -q`.
- PR: `esecutore-tappa` apre e si ferma, `revisore-pr`, `unione-pr`. Secondo revisore se il diff tocca `pyproject.toml`
  (MC1a; regola 1.1 del piano ambienti-sessioni). Revisione e prova di prestazioni obbligatorie in MC2 (§11).
- Ogni tappa aggiorna `docs/roadmap.md` (riga nella descrizione della PR) (§11).

## 2. Ordine, dipendenze, file caldi

Le tappe sono in fila (§11): MC0 → MC1a → MC1b → MC2 → MC3a → MC3b → MC4 → MC5 → MC6a → MC6b. In parallelo vanno solo con tappe di
altri piani su file disgiunti.

PR aperte l'11/12: **#75** (`server.py`, `store.py`, `providers.py`, `hub.py`, `gate.py`, `mcp_server.py`, `permissions.py`,
registro contratti, `THIRD_PARTY_NOTICES.md`, `tests/uscite_approvate.json`) e **#78** (`THIRD_PARTY_NOTICES.md`,
`web/vendor/codemirror/`). #77 (`store.py`, `pulizie.py`) è unita. Si ricontrolla `gh pr list` alla partenza.

| Tappa | File caldi | Attende | Modello | Stima |
|---|---|---|---|---|
| MC0 | registro contratti (#75: si fonde, righe in coda) | nessuna | opus | 40 min |
| MC1a | `THIRD_PARTY_NOTICES.md` (#75, #78), `pyproject.toml` | MC0 | sonnet | 30 min |
| MC1b | `store.py` (#75), `egress.py`, `migrazioni.py` | MC1a; meglio dopo #75 | opus | 60 min |
| MC2 | `providers.py` (#75) | MC1b, #75 | opus | 60 min |
| MC3a | `hub.py`, `mcp_server.py` (#75) | MC2 | sonnet | 50 min |
| MC3b | nessuno | MC3a | sonnet | 45 min |
| MC4 | `hub.py`, `ledger.py` | MC3b | sonnet | 55 min |
| MC5 | `server.py`, `permissions.py`, registro contratti | MC4 | opus | 60 min |
| MC6a | `web/index.html` | MC5 | sonnet | 60 min |
| MC6b | `web/index.html`, `THIRD_PARTY_NOTICES.md` | MC6a | sonnet | 60 min |

## 3. Tappe

### MC0 — Contratti e tabella dei nodi (spec §3, §4, §5; criteri 1, 2, 12 in parte)

**File da creare:** `ryzhuk_os/contracts/connection_map.py`, `schemas/contracts/connection-map.schema.json`,
`ryzhuk_os/connection_nodes.py`, `tests/contracts/test_connection_map.py`, `tests/test_connection_nodes.py`.
**Da toccare:** `.cline/memory/contract-registry.md` (sezione 2), `scripts/verify_contract_registry.py`
(`CONTRACT_MODULES` + `"connection_map"`). Nient'altro: niente `contracts/__init__.py`, `store.py`, `server.py`.

**Forma dei contratti** (modello: `contracts/environment.py` con `contracts/campi.py:Contratto` e
`codec.register_contract`; `schema_version = 1`; dataclass `frozen`; chiavi JSON in camelCase; liste come tuple):

| Classe (tipo registrato) | Campi |
|---|---|
| `ConnectionNode` (`connection-node`) | `node_id`, `name`, `group`, `on: bool`, `last_contact` (ISO o vuoto), `domain` (vuoto salvo `unknown-<n>`), `measurable: bool` |
| `ConnectionEdge` (`connection-edge`) | `node_id`, `up_bps`, `down_bps`, `bytes_out`, `bytes_in`, `requests_ok`, `requests_slow`, `requests_error` (finestra di 15 min) |
| `ConnectionChain` (`connection-chain`) | `source`, `target`, `calls` |
| `ConnectionGraph` (`connection-graph`) | `generated_at`, `nodes`, `edges`, `chains`, `meter_errors` |
| `ConnectionDetail` (`connection-detail`) | `node_id`, `sends`, `receives` (descrizioni fisse), `bytes_out_today`, `bytes_in_today`, `bytes_out_month`, `bytes_in_month`, `redacted_month`, `last_contact`, `latency_median_ms`, `latency_p95_ms` (o nulli), `errors` (conteggi per `ERROR_KINDS`), `spent_month_eur` (o nullo), `modules`, `measurable` |
| `ConnectionSeries` (`connection-series`) | `node_id`, `bucket` (`minute`, `hour`), `points` (`at`, `bytes_out`, `bytes_in`, `errors`) |
| `ConnectionTick` (`connection-tick`) | `at`, `edges`, `chains`: **solo numeri e id di nodo**, mai `domain` né nomi (§5, §6.1) |

Costanti nello stesso modulo: `ERROR_KINDS = ("timeout", "rifiutato", "rete", "http_4xx", "http_5xx")`, `GROUPS =
("modelli", "agenti", "strumenti", "canali", "osservabilita", "locale", "servizi")`, `SLOW_MS = 2000` (§7), `NODE_ID` =
`^[a-z][a-z0-9-]*(:[A-Za-z0-9_-]{1,64})?$` (niente `/`, `.`, `?`: non ci sta un URL). Numeri negativi rifiutati. Un solo
schema, con `$defs` per tipo, `additionalProperties: false` ovunque.

**`connection_nodes.py`** (solo dati e funzioni pure, nessun import di rete, `Store` o `connectors`):

```python
@dataclass(frozen=True)
class NodeSpec:
    node_id: str            # per i nodi a istanze è il prefisso ("provider", "mcp")
    name: str               # italiano
    group: str
    exits: tuple[str, ...]  # ID della tabella delle uscite
    sends: str              # «cosa esce»: testo fisso dalla colonna «cosa manda» (§5)
    receives: str
    on_when: str            # regola di accensione, letta da MC4
    per_instance: bool = False
    measurable: bool = True

NODES: tuple[NodeSpec, ...]
REMOVED_EXITS: dict[str, str] = {"B7": "ganci in uscita tolti (G1, #63)"}
def instance_id(prefix: str, name: str) -> str   # "provider:anthropic", "mcp:my-server-v2-<hash8>"
def unknown_id(n: int) -> str                    # "unknown-<n>"
def node_for(exit_id: str, instance: str = "") -> str
```

**Nomi liberi:** `POST /api/servers` (`server.py:1803`) accetta spazi, punti e più di 64 caratteri. `instance_id`
normalizza sempre: minuscole, ciò che non è ammesso da `NODE_ID` diventa `-`, taglio alla lunghezza ammessa e, se il nome è
cambiato, suffisso di 8 esadecimali del suo sha256. Prova in MC0: «My Server.v2», un nome di 200 caratteri e due nomi che
differiscono solo per punteggiatura danno id validi e diversi.

| node_id | Uscite | Gruppo | Note (spec §3) |
|---|---|---|---|
| `provider:<nome>` | A1, A5, A6 | modelli | acceso: chiave in `store.credentials()` |
| `ollama` | A1, A4, A7, A8, A9 | modelli | acceso: ultimo `done()`, mai rete |
| `agents-cli` | A2, A3 | agenti | `measurable=False` («traffico della CLI non misurabile», §6) |
| `mcp:<id>` | B1, B2 | strumenti | connettore avviato |
| `mcp-server` | B3 | strumenti | |
| `assistant` | B4 | locale | |
| `telegram` | B5 | canali | |
| `alerts` | B6 | canali | |
| `otlp` | B8 | osservabilita | |
| `a2a` | B9 | agenti | |
| `shell` | B10, B11 | locale | `measurable=False` |
| `desktop` | B12 | locale | |
| `sso` | B13 | servizi | |

`node_for`: A1 con `instance="ollama"` → `ollama`, altrimenti `provider:<instance>`; A5 e A6 → `provider:<instance>`; B1 e
B2 → `mcp:<instance>`; le altre l'unico nodo. A1, A5, A6, B1, B2 senza `instance`, B7 e ID sconosciuti → `ValueError`.

**Prova rossa** (prima i test, poi il codice):
- `tests/test_connection_nodes.py`: legge `docs/superpowers/specs/2026-12-09-progetti-uscite.md` e prende le righe
  `^\| ([AB]\d+) \|`. Una funzione `senza_nodo(testo)` restituisce gli ID senza nodo e non in `REMOVED_EXITS`: sul file vero
  è vuota; con una riga finta `| A99 | x |` in coda è `["A99"]` (criterio 2); ogni ID in `REMOVED_EXITS` ha «TOLTA» nella sua
  riga; ogni uscita citata in `NODES` esiste nel file; ogni gruppo è in `GROUPS`; ogni `node_for` risolto passa `NODE_ID`.
  Rossa attesa: `ModuleNotFoundError: ryzhuk_os.connection_nodes`.
- `tests/contracts/test_connection_map.py` (modello `tests/contracts/test_environment.py`): andata e ritorno con
  `encode_contract`/`decode_contract` per le sette classi; esempi validi contro lo schema; non validi rifiutati (id con
  `/`, byte negativi, gruppo ed errore sconosciuti, chiave in più; **`ConnectionTick` con `domain` o `name` rifiutato**).
  Un valore vuoto (`ConnectionGraph` senza nodi) è valido.

**Comandi:** i due file di test, `python -m scripts.verify_contract_registry`, `ruff check` e `ruff format --check` sui file
toccati, `python -m scripts.mypy_baseline`, `python -m pytest tests/test_egress_choke.py -q`.
**Fatto quando:** test verdi, registro con sette righe `rz.data.connection_*`, PR con la nota sullo scarto 1.

### MC1 — Due PR, un agente ciascuna (spec §4, §5, §8; criteri 7, 8, 9, 12, 18)

**MC1a** (prima): `public_suffix.py`, il file `.dat`, `tests/test_public_suffix.py`, `pyproject.toml`,
`THIRD_PARTY_NOTICES.md`. **MC1b:** tutto il resto qui sotto (misuratore, `Store`, migrazione, redazioni).

**Da creare:** `ryzhuk_os/connection_meter.py`, `ryzhuk_os/public_suffix.py`, `ryzhuk_os/data_files/public_suffix_list.dat`,
`tests/test_connection_meter.py`, `tests/test_public_suffix.py`.
**Da toccare:** `ryzhuk_os/migrazioni.py` (migrazione nuova, primo numero libero dopo `ULTIMA`, con `su` e `giu`),
`ryzhuk_os/store.py` (tre metodi e la pulizia all'avvio), `ryzhuk_os/egress.py`, `ryzhuk_os/guardrails.py`, `pyproject.toml`
(solo il glob `"data_files/*.dat"` in `package-data`), `THIRD_PARTY_NOTICES.md`. Nessun gancio nei punti di invio e niente
`server.py`.

**Interfaccia** (§4):

```python
class ConnectionMeter:
    def __init__(self, store=None, clock: Callable[[], float] = time.time): ...
    def sent(self, node: str, module: str, nbytes: int, redacted: int = 0) -> None
    def received(self, node: str, module: str, nbytes: int) -> None
    def done(self, node: str, module: str, ok: bool, ms: float, error_kind: str = "") -> None
    def chain(self, node_from: str, node_to: str) -> None
    def wrap_response(self, node: str, module: str, response)   # conta i pezzi e li passa, senza copiarli
    def unknown(self, url: str) -> str                           # "unknown-<n>", tiene solo l'eTLD+1
    def graph_numbers(self) -> dict      # per nodo: bps degli ultimi 5 s, byte, riuscite/lente/errori; catene
    def node_numbers(self, node: str) -> dict   # mediana, p95, errori per tipo, ultimo contatto, moduli
    def series(self, node: str, bucket: str) -> list[dict]
    def flush(self) -> None              # secchi chiusi -> totali per ora nello Store; mai dentro un gancio
    meter_errors: int
METER = ConnectionMeter()
def configure(store) -> None
```

Secchi di 1 s per 15 minuti; `threading.Lock` proprio. Tabella `connection_totals(node TEXT, hour TEXT, bytes_out, bytes_in,
calls, errors, redacted INTEGER, cost_eur REAL, PRIMARY KEY(node, hour))`: solo numeri e id (§6.1). Nello `Store`:
`add_connection_totals(rows)`, `connection_totals(node, since)`, `prune_connection_totals(now)` (oltre 90 giorni, §8),
chiamata in `__init__` dopo `migrazioni.allinea` solo se non è in sola lettura. Il misuratore non chiama il ledger.

**Redazioni:** `egress.count_redactions()` è un context manager con accumulatore **per thread**, mai azzerato da `outbound`,
annidabile; conta le sostituzioni dei segreti letterali, di `redact_credentials` e, con `redazione_pii`, di
`redact_personal` (scarto 4). Firme di `outbound`, `redact_credentials` e `redact_personal` compatibili (al più un
parametro facoltativo).

**Public Suffix List:** `registrable_domain(url_or_host) -> str` (regole normali, `*.`, `!`; IP e host senza punto → vuoto),
parser minimo con `# Adattato da tldextract` solo in testa a `public_suffix.py`; il file `.dat` viene da publicsuffix.org
(non da tldextract), si scarica in una cartella temporanea vuota e si copia senza modifiche; il parser legge **solo la sezione
ICANN** (si ferma a `===BEGIN PRIVATE DOMAINS===`), altrimenti l'identificativo di un tunnel finirebbe nel dominio (criterio 12); riga MPL-2.0 con data in `THIRD_PARTY_NOTICES.md` (non è una dipendenza).

**Prova rossa:** `tests/test_connection_meter.py` (orologio finto): velocità degli ultimi 5 s e secchi spariti dopo 15 min
(7); un contatore che alza un'eccezione finta non cambia il ritorno di `wrap_response` e alza `meter_errors` (8); con spie su
`Store._lock` e `socket.socket`, zero usi in `sent`/`received`/`done` (9); righe di 91 giorni tolte alla riapertura (18);
`count_redactions` con un segreto in due `outbound` conta 2; valori vuoti e negativi non rompono nulla;
due `flush` di fila non raddoppiano i totali e secchi a cavallo dell'ora finiscono ciascuno nella sua ora.
`tests/test_public_suffix.py`: `a.b.example.co.uk` → `example.co.uk`, `x.example.com` → `example.com`, `abc.ngrok-free.app` → `ngrok-free.app` e `x.y.trycloudflare.com` →
`trycloudflare.com`; il file si apre con
`importlib.resources.files("ryzhuk_os") / "data_files/public_suffix_list.dat"` e il glob di `package-data` lo comprende
(12). Anche `tests/test_migrazioni.py` e `tests/test_egress.py` (toccati i moduli).
**Dipende:** MC1a dopo MC0; MC1b dopo MC1a.

### MC2 — Ganci sui modelli (spec §4; A1, A4-A9; criteri 3, 4, 5, 17 lato Python)
- **File:** T `providers.py` (`_open` `:298`, `run` `:1241`, `_litellm`, `installed_models_detailed` `:1286`,
  `ollama_quick_test` `:1299`), `embeddings.py` (`openai_embedder`, `ollama_embedder`), `completion.py` (`fim_suggestions`),
  `role_eval.py` (`default_ask`), `model_lab/eval_golden.py` (`ask_ollama`), `tests/uscite_approvate.json` se la scansione lo
  chiede; C `tests/test_connection_hooks_models.py`.
- **Come:** modulo del gancio come costante; byte del testo **già filtrato**, contati dove la richiesta parte (§4);
  `redacted` con `count_redactions` attorno ai filtri di `run`; flussi contati a pezzi. A2/A3 restano a MC4.
- **Rossa:** `providers.run` con trasporto finto: `bytes_out` del nodo resta 0 (atteso `len` del corpo filtrato); con un
  segreto in `system` e uno nei messaggi `redacted == 2` (criterio 3). Test parametrizzato per gancio (4), timeout/500/rifiuto
  finti con orologio finto (5), 10.000 chiamate finte con rapporto con/senza ganci ≤ 1,2 (criterio 17; «senza» = misuratore
  sostituito da funzioni vuote; il trasporto finto fa un lavoro di CPU fisso per chiamata, almeno 100 µs, e si tiene il
  migliore di 5 giri, altrimenti il rapporto è rumore).
- **Dipende:** MC1b, unione di #75. **Revisione indipendente obbligatoria.**

### MC3a — Connettori, server MCP, assistente, catena (spec §3, §4; B1-B4; criteri 3, 4, 5, 19)
- **File:** T `connectors.py` (`Connector._send` `:178`, lettura dello stdout, `HttpConnector._request` `:322`),
  `mcp_server.py` (`dispatch` `:219`: `received` la richiesta, `sent` la risposta), `assistant_proxy.py` (`forward` `:264`,
  `open_event_stream` `:323`), `hub.py` (`use_tools`, subito dopo `result = connector.call(tool, passed)` `:1153`:
  `meter.chain(nodo del connettore, nodo del provider dell'agente)`); C `tests/test_connection_hooks_tools.py`.
- **Rossa:** hub, connettore e provider finti: nessun arco connettore → provider (criterio 19); senza chiamata di strumento
  nessuna catena.
- **Dipende:** MC2.

### MC3b — Canali, telemetria, A2A, SSO (spec §4; B5, B6, B8, B9, B13; criteri 3, 4, 5, 11)
- **File:** T `channels.py` (`Telegram._call` `:62`), `alerts.py` (`send`, `_email` `:94`), `telemetry.py` (`export` `:134`),
  `a2a.py` (`send_message` `:61`), `sso.py` (`exchange` `:162`), `safe_http.py` solo se serve passare il nodo (parametro
  facoltativo di `post` `:65`/`get` `:82`; un URL senza nodo → `METER.unknown`); C `tests/test_connection_hooks_channels.py`.
- **Rossa:** Telegram finto con token finto nel percorso: nodo `telegram` a 0 byte; dopo, i numeri del misuratore non
  contengono il token, l'URL né il testo (criterio 11). Niente B7 (scarto 1).
- **Dipende:** MC3a.

### MC4 — Shell, desktop, CLI, spesa, acceso/spento (spec §3, §4, §6; B10-B12, A2, A3; criteri 6, 10, 16)
- **File:** T `tools.py` (`run` `:269`), `hub.py` (`run_terminal` `:951`), `desktop.py` (`execute` `:932`), `providers.py`
  (`_terminal` `:915`, `_browser` `:1126`), `ledger.py` (`spent_by_provider(since)` accanto a `spent_since` `:214`, sulla
  stessa lettura `_scan_costs` `:237`), `connection_nodes.py` (`node_state(store, node_id, meter)`);
  C `tests/test_connection_state_spend.py`.
- **Vincoli:** `node_state` **senza rete**: né `installed_models` né `installed_models_detailed` (§4, criterio 10); spesa solo
  dal registro firmato, mai dalla tabella `cost_ledger` (§4), in euro con `cost_governor.usd_per_eur`.
- **Rossa:** `AttributeError: spent_by_provider` con una voce scritta con `write_cost` (criterio 6); CLI finta: `measurable`
  falso, non zero byte (16); connettore fermo e Telegram senza token spenti con zero connessioni (10).
- **Dipende:** MC3b.

### MC5 — Servizio, rotte, tick (spec §5, §6; criteri 11, 13, 14)
- **File:** C `ryzhuk_os/connection_map.py` (servizio, funzioni con `actor`), `tests/test_connection_map_api.py`;
  T `server.py` (rotte `GET /api/connessioni`, `/api/connessioni/<nodo>`, `/api/connessioni/<nodo>/serie`;
  `connection_meter.configure(STORE)`; un thread che ogni 2 s fa `flush` e, se un admin ha letto negli ultimi 30 s e qualcosa
  è cambiato, `publish` di `connections.tick`), `permissions.py` (`Capability` `mappa_lettura`, `default=ON`), registro
  contratti (tre righe `rz.api.*`).
- **Rossa:** 404 sulle rotte; non admin (`is_admin` `:372`) rifiutato (13); abbonato finto: nessun tick senza `GET` admin
  recente; tick valido contro lo schema `ConnectionTick`, senza dominio né segreto finto (11, 14); `snapshot` completo alla
  riconnessione (14).
- **Dipende:** MC4.

### MC6a — Pagina, pannello, vista elenco, accessibilità (spec §7; criterio 15)
- **File:** T `web/index.html` (voce in `#menuVoci`/`renderMenu` `:7815`, pagina SVG a mano); C `tests/test_mappa_browser.py`
  (modello `tests/test_guscio_browser.py`, saltato senza Playwright; `python scripts/run_browser_suite.py`).
- **Contenuto:** due linee per nodo (viola `#C4B5FD` uscita, ciano `#3DDCFF` entrata, grigio `#2B3D50`), spessore 1-8 px
  logaritmico, etichette ↑/↓, pannello su mouse/focus/tocco fissabile, «dati fermi alle HH:MM», vista elenco, due anelli
  oltre 20 nodi, nascondi spenti, «non misurabile».
- **Rossa:** la voce «Mappa» non c'è; poi attributi di colore e spessore monotono nel DOM.
- **Dipende:** MC5.

### MC6b — Stile hi-tech e documenti (spec §7, §8; criteri 17 pagina, 20)
- **File:** T `web/index.html` (particelle con curva `# Adattato da Netflix/vizceral src/base/connectionView.js (Apache-2.0)`,
  commit `85af133`, massimo 12 per linea solo con traffico negli ultimi 5 s; rombo rosso, soglie degradato/fallito da 20
  richieste, anello a tre archi, zoom e tre livelli, «Pausa dal vivo», legenda, tastiera, `prefers-reduced-motion`),
  `THIRD_PARTY_NOTICES.md`, `docs/roadmap.md`, `docs/architettura.md`, `docs/STATO-SVILUPPO.md`; C
  `tests/test_mappa_stile_browser.py`.
- **Rossa:** con traffico finto zero particelle; poi a riposo zero `requestAnimationFrame` e zero animazioni.
- **Dipende:** MC6a. I colori li controlla il capo sull'anteprima v3 (§7).

## 4. Fine del progetto

CI verde su `main`; prova reale della plancia solo a progetto finito; retrospettiva in
`docs/ottimizzazione/mappa-connessioni.md`; `python -I scripts/riunisci_errori.py`; nessun branch o worktree rimasto.

## 5. Registro di avanzamento

| Tappa | PR | Stato | Token | Durata |
|---|---|---|---|---|
| MC0 | | bloccata: ok del capo (punto 1) | | |
| MC1a | | da fare | | |
| MC1b | | da fare | | |
| MC2 | | da fare (attende #75) | | |
| MC3a | | da fare | | |
| MC3b | | bloccata: ok del capo (punto 1) | | |
| MC4 | | bloccata: ok del capo (punto 1) | | |
| MC5 | | bloccata: ok del capo (punto 2) | | |
| MC6a | | bloccata: ok del capo (punto 2) | | |
| MC6b | | bloccata: ok del capo (punto 2) | | |

## 6. Rischi aperti

| Rischio | Cosa si fa |
|---|---|
| Ganci sul percorso di ogni chiamata | criterio 17 e revisione in MC2 |
| CLI esterne, browser e shell non misurabili | scritto in plancia (§6); AS3b li alimenterà |
| Numero di migrazione conteso con altre tappe | si prende il primo libero alla partenza di MC1 |
| MC1 troppo piena per un agente | divisa in MC1a (Public Suffix List) e MC1b (misuratore), una PR ciascuna |

Le decisioni di spec che bloccano le tappe: `2026-12-11-decisioni-spec-chat-mappa.md`.
