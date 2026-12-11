# Ambienti di lavoro e sessioni degli agenti — spec di design (10/12/2026)

Stato: **approvata dal capo il 10/12/2026 con le risposte della sezione 12** (aggiunta del 10/12/2026: terminali della regia, sezione 6.1, con una domanda aperta, 12.12). Fase 3 del flusso (solo documenti). Fonte del riuso: `docs/riuso/ambienti-sessioni.md`.

## 1. Scopo e scelte del capo

Richiesta del capo (10/12/2026): «devo avere la possibilità di creare, collegare e gestire interamente e completamente
gli ambienti di lavoro in cui lavorano gli agenti, anche le sessioni; pieno controllo di tutto». Poi: «crea un sistema
che permette la gestione in modo ottimale» (da qui il Gestore automatico, sezione 8).

| Scelta | Decisione (10/12/2026) |
|---|---|
| A1 | Controllano il capo dalla plancia e una regia AI dentro Ryzhuk OS, con le stesse funzioni e le stesse API. Tre attori distinti (sezione 4): il capo, la regia, il gestore. Ogni azione passa da `permissions.py`, `gate.py` e `ledger.py`, da estendere e mai aggirare. |
| B1 | Un **ambiente** = cartella del progetto + `git worktree` vero + contenitore Docker o recinto (`sandbox.py`, `enclosure.py`) + strumenti + segreti (`store_secret_broker.StoreSecretBroker`, sopra `local_vault/__init__.py:LocalAccessVault`) + permessi. |
| C1 | Le **sessioni** sono sia di agenti interni sia di agenti di codice esterni (Claude Code, Codex, Cline, Goose, OpenHands). Per ognuna: avvio, collegamento a un ambiente, terminale dal vivo, pausa e ripresa, stop, stato e costi. |

**Il problema della pausa** (da riformulare con il capo se non è questo): oggi un agente esterno si può solo lasciare
girare o uccidere. Fermarlo «con calma» non è possibile: smettere di mandargli input non ferma un turno autonomo, che
continua a spendere, e chiudere il processo butta il lavoro. Serve una **Pausa** unica, definita in sezione 7, che
ferma la spesa, conserva lo stato e si riprende anche dopo un riavvio del PC; e che sia la stessa cosa quando la chiede
il capo, quando la chiede il freno generale della plancia e quando la chiede il gestore.

Fuori scopo: uso da telefono, vendita, scrittura di un nuovo agente di codice, Gitea locale.
Valore (uso personale): vale la pena. Esistono prodotti simili (Superset, Emdash, Vibe Kanban, claude-squad) ma sono app
TS/Rust senza permessi, vault e registro nostri: si imita il disegno e si riusa `terminal_sessions.py`. Costo: 12 tappe, più 3 dei terminali della regia (AS-T1..AS-T3)
(sezione 11); le più rischiose sono AS3 (segreti e recinto) e AS3b (uscita di rete delle CLI).

## 2. Cosa esiste già e cosa manca

| Pezzo | Dove (verificato su main) | Fa | Manca |
|---|---|---|---|
| Recinto percorsi | `ryzhuk_os/worktree.py:Worktree`, `confined_path` (`:23`) | cartella confinata con capacità | non è un `git worktree`: niente branch, elenco, stato |
| Recinto Docker | `ryzhuk_os/sandbox.py:wrap`, `available` (`:54`, `:29`) | comando usa-e-getta, rete `none` fissa (`--network={NETWORK}`, `:18`, `:80`), cwd in `/work`; `SandboxUnavailable` (`:25`) | un solo profilo; nessun contenitore persistente, mount o rete configurabili; **nessun proxy né lista di host ammessi** (grep su `egress.py`, `sandbox.py`, `safe_http.py`: zero) |
| Filtro d'uscita | `ryzhuk_os/egress.py:outbound` (`:558`), il punto unico per il testo che esce | toglie segreti e credenziali dal testo verso un destinatario | filtra testo, non il traffico di una CLI: non vede dentro un tunnel TLS |
| Cwd e recinto CLI | `ryzhuk_os/enclosure.py:prepare` (`:357`), `choose_cwd` (`:155`), `with_claude_deny` (`:228`) | sceglie cwd, negazioni per Claude Code | solo Claude Code riconosciuto |
| Lancio CLI | `ryzhuk_os/providers.py` (~`:941-969`), `external_engines.py:EngineKind` | una CLI come processo breve | nessuna sessione lunga, nessun ACP |
| Sessioni terminale | `ryzhuk_os/terminal_sessions.py:TerminalSession` (`attach`, `detach`, `write`, `resize`, `cancel`), `TerminalSessionManager` (`:230`); rotte `server.py:634-668` | PTY vivo, riconnessione con cursore, trascrizione redatta | profili agente di codice, pausa, legame con ambiente e costi |
| Terminale agente interno | `hub.py:Hub.run_terminal` | un terminale per agente col gate | vista dal vivo |
| Lease e watchdog | `ryzhuk_os/compute/watchdog.py:Watchdog`, `CostTracker`; `lease_manager.py`, `recovery.py` | stati dei lease per risorse di calcolo | non collegati alle sessioni |
| Permessi, gate, registro | `permissions.py:Capability` (`:33`), `gate.py:Gate`/`Denied`, `ledger.py:Ledger.write`/`write_cost` | applicazione dei permessi, approvazioni, costi | capacità per ambienti e sessioni |
| Spesa e tetto | `store.py:Store.spent_today` (`:1087`) e `spent_month` (`:1092`, **in dollari**), `ledger.py:Ledger.write_cost` (`:184`) e `spent_since` (`:214`), `cost_governor.py:monthly_cap_eur` (`:217`, euro, 10 se vuoto), `usd_per_eur` (`:229`), `_open_usd` (`:341`), `_decide` (`:410-435`: mese in euro = (`spent_month` + riserve aperte) / cambio), `settle` (`:511`), `CostDenied` (`:571`), `alerts.py:Budget` (`:163`) | spesa reale del mese e tetto già applicato alle chiamate API | non fermano le sessioni lunghe di agenti esterni; il calcolo del mese in euro è dentro `_decide`, non è una funzione riusabile |
| Coda durevole | `durable.py:QueueItem` (`:295`, priorità e heartbeat), `WorkflowStore` | coda con priorità e ripresa | non legata alle sessioni |
| Lettura RAM/CPU | solo `compute_router.py:__init__` (`local_ram_gb`, valore dato a mano) | — | **nessuna lettura reale della RAM**; `psutil` non è nel progetto |

`governor.py:Governor` gestisce le proposte di miglioramento, non le risorse: non lo si usa né lo si piega a questo scopo.

Già pianificato altrove e **da non duplicare** (piano `2026-12-08-plancia-squadra.md`): S16a (`ExternalAgentRun`,
ambiente minimo, prompt su stdin, CLI che vede solo il suo worktree), S16b (`external_agent_driver.py`: `claude -p`,
`approve` via `Gate`, `--max-budget-usd`), S15b (`worktree_observer.py`, diff dal vivo). Questo spec si appoggia a
S16a/S16b e aggiunge la gestione duratura: ambienti, sessioni lunghe, ACP, pausa, gestore, area della plancia. Dallo
spec Progetti (`2026-12-09-progetti-design.md`, §2 area «Progetti», §5 copie e branch, §7 codice non fidato) si prende
il **progetto**: un ambiente nasce sempre da un progetto esistente, senza rifare clone, mappa o regole degli autori.

## 3. Modello dei dati

Contratti: `ryzhuk_os/contracts/environment.py`, `agent_session.py`, `manager_decision.py`; schemi
`schemas/contracts/environment.schema.json`, `agent-session.schema.json`, `manager-decision.schema.json`; test in
`tests/contracts/` (andata e ritorno, esempi validi e non validi contro lo schema); registro in
`.cline/memory/contract-registry.md` e `scripts/verify_contract_registry.py`.

**Environment**: `schema_version`, `env_id`, `name`, `project_id`, `root`, `worktree_path`, `branch`, `base_ref`,
`isolation` (`enclosure`, `container`), `container_spec`, `tools`, `secret_refs` (solo nomi del broker, mai valori),
`capabilities`, `network` (`none`, `allowlist`), `state`, `created_at`, `updated_at`, `fingerprint`.
`container_spec` segue il formato `devcontainer.json` (solo formato, CC-BY-4.0, niente CLI): `image`, `mounts`,
`containerEnv` (solo nomi), `forwardPorts`, `postCreateCommand`; sopra `sandbox.py`, esteso con profili.

**AgentSession**: `schema_version`, `session_id`, `env_id`, `agent_kind` (`internal`, `claude-code`, `codex`, `cline`,
`goose`, `openhands`), `agent_id`, `transport` (`internal`, `acp`, `pty`), `native_session_id`, `terminal_id`, `state`,
`pause_mode` (`turn`, `freeze`, vuoto), `priority`, `foreground` (bool), `started_at`, `last_event_at`, `cost`
(`tokens_in`, `tokens_out`, `eur`, `source`: `reported` o `estimated`), `budget_eur`, `stop_reason`. **Tutto in euro**
nel contratto, nella plancia e nel tetto. Il registro dei costi (`CostLedgerEntry`, `contracts/costs.py:80`) è in
dollari e non ha un campo per il cambio: alla scrittura l'importo si converte con `cost_governor.usd_per_eur` (`:229`),
il cambio usato va nel campo `reason` della voce (nessun cambio di contratto); mai un confronto diretto tra dollari e
euro. `cost` della sessione è cumulativo: nel registro si scrive solo il **delta** dall'ultima voce, con id
`session_id:seq`. Il `cost` riportato dalla CLI è cumulativo per processo e riparte da 0 a ogni rilancio: se il valore riportato è minore dell'ultimo visto, è un segmento nuovo e il delta è il valore stesso; mai voci negative. `source`: `reported` diventa `dichiarato`, `estimated` diventa `listino` (`COST_SOURCES`, `costs.py:28`).

Stati e transizioni (tabella nel codice; ogni passaggio fuori tabella alza errore):

```
Ambiente:  creating -> ready <-> in_use ; creating|ready|in_use -> broken ; ready|broken -> archived -> deleted
           (deleted solo da archived, con ok del capo; in_use non si cancella)
Sessione:  queued -> starting -> running <-> paused(turn) ; running <-> frozen ; paused -> queued ;
           running|paused|frozen -> stopping -> stopped ; starting|running -> failed ; queued -> closed ;
           starting|running -> quota_esaurita (R8, sezione 8) ; quota_esaurita -> stopping|closed se esiste la coppia di ripiego (vale solo per la scelta automatica del gestore, R8; Ferma/Chiudi del capo e il freno generale -> stopping|closed sono sempre ammessi) ;
           quota_esaurita -> queued all'orario di riprendi_dopo, solo senza ripiego (si attende il rinnovo della quota) ;
           stopped|failed -> resumable (nativa se native_session_id, altrimenti di riserva, sezione 7) -> queued ; stopped|failed -> closed
```

«Riprendi» rimette in coda la **stessa** sessione Ryzhuk (stesso `session_id`, `resumable -> queued`): tetti, `budget_turns`, `budget_minutes` e `cost` restano quelli della sessione. Cambia solo la sessione nativa della CLI.

Una sessione `running` ha un solo ambiente; più sessioni sullo stesso ambiente e sullo stesso worktree sono libere (decisione del capo 10/12/2026, domanda 1; Carlo ha detto il rischio di sovrascritture e il capo lo accetta); la plancia mostra un avviso quando due sessioni scrivono nello stesso worktree. Ambienti e sessioni stanno nello `Store` (SQLite esistente) e si riprendono al riavvio.

## 4. API e rotte

Una sola API per plancia e regia AI. Moduli `environments.py` e `agent_sessions.py`. Prefissi `/api/ambienti`,
`/api/sessioni`, `/api/gestore`.

**Tre attori, tre identità** (oggi il capo non è un agente e `Gate.check` vuole un dict agente, `gate.py:115`; le rotte
del terminale sono del solo proprietario, `server.py:627-631`, e non passano dal Gate):

| Attore | Come lo si riconosce | Come decide | Limiti |
|---|---|---|---|
| Capo | `is_admin()` (`server.py:366`) | nessun `Gate.check` (è lui che approva); ogni azione scrive il ledger con attore `capo` | nessuno, tranne la conferma con elenco per l'eliminazione |
| Regia AI | `permissions.assistant_agent` (`:761`), livelli da `assistant_levels` (`:787`) | stesse API del capo, ma ogni chiamata passa da `Gate.check`; con «chiedi» attende `Gate.answer` (`Gate.ask`, `gate.py:162`; silenzio entro `attesa_approvazione`, 120 s di base, vale no) | `ambienti_elimina`: solo ambienti puliti (decisione 3); il livello lo imposta il capo, il predefinito «chiedi» è un default e non una decisione del capo; `sessioni_input` e i terminali della regia (sezione 6.1): **nessun tetto fisso**, il livello lo imposta il capo nel pannello fino a «libero»; mai in batch |
| Gestore | **nuovo** agente con id proprio (`ryzhuk-session-manager`), dalla nuova `permissions.manager_agent(store)` (AS0): stessa logica di `assistant_agent` (`permissions.py:761`, che ha un id fisso e non è un registro) con setting `agent_permessi.ryzhuk-session-manager`, livello effettivo = min(memorizzato, generale) | **da solo decide R1-R5 e il tetto** (tutte le regole attive subito); fa **proposta** solo per R6 (orfani) e per la ripresa con segreti senza `connettori` a «sì» | nessun `ambienti_elimina`, nessun `sessioni_input`; non cambia le soglie |

Il permesso si controlla **nei servizi**, non solo nelle rotte: ogni funzione pubblica di `environments.py` e
`agent_sessions.py` prende un argomento `actor` e chiama `authorize(actor, capacità, dettaglio)` come prima istruzione,
dalla tappa che crea il servizio (AS1, AS4a). Le rotte in `server.py` sono sottili: ricavano l'attore (`is_admin` o
agente della regia) e chiamano il servizio. Nessun servizio si chiama senza attore. Il codice di `authorize` sta in
`permissions.py` (estensione, non aggiramento): per il capo registra e basta; per la regia chiama `Gate.check`; per il gestore **mai** `Gate.check` né `Gate.ask`: legge solo
`Gate.allows(agent, key)` (`gate.py:112`, restituisce lo stato senza chiedere nulla; esiste già, nessuna estensione).
Prima di ogni azione il gestore verifica anche `Gate.paused()` e `Gate.agent_paused`, perché `allows` non li guarda: con il freno tirato R5 non agisce. Con `ON` il gestore agisce e scrive `store.note_action`; con `ASK` crea `manager_decision state=proposta` nello `Store`
e va avanti; con `OFF` scrive solo il ledger.
Le rotte `/terminal` esistenti restano del proprietario; il terminale dal vivo di una sessione per la regia passa da
`sessioni_input`; i terminali propri della regia sono nella sezione 6.1.

**Proposte.** `Gate` non conserva proposte: con «spento» alza `Denied`, con «chiedi» `Gate.ask` blocca il thread fino al
timeout. Il gestore non usa mai `Gate.check` né `Gate.ask` (solo `Gate.allows`, sopra): una sua decisione non automatica si salva come `manager_decision` con
`state=proposta` nello `Store` e si applica con `POST /api/gestore/<decisione>/forza` (rotta del capo, fuori da
`Gate.ask`). Il ciclo da 30 s non si blocca mai e non perde proposte.

| Rotta | Azione | Capacità (sez. 5) |
|---|---|---|
| `GET /api/ambienti`, `GET /api/ambienti/<id>` | elenco, dettaglio, stato git, spazio | `ambienti_lettura` |
| `POST /api/ambienti`, `POST /api/ambienti/collega` | crea da progetto; collega worktree o cartella esistente | `ambienti_gestione` |
| `PATCH /api/ambienti/<id>` | strumenti, rete, mount, segreti | `ambienti_gestione` (+ `ambienti_segreti`) |
| `POST /api/ambienti/<id>/archivia` | ferma tutto, tiene il lavoro | `ambienti_gestione` |
| `DELETE /api/ambienti/<id>` | rimuove worktree e contenitore | `ambienti_elimina` |
| `GET /api/sessioni`, `GET /api/sessioni/<id>` | elenco, stato, costi | `sessioni_lettura` |
| `POST /api/sessioni` | avvia (`agent_kind`, `env_id`, prompt, tetto in euro); senza Docker e con isolamento `enclosure` richiede anche `fuori_recinto` (sezione 5) | `sessioni_avvio` (+ `fuori_recinto`) |
| `POST /api/sessioni/<id>/input` | messaggio o tasti | `sessioni_input` |
| `POST .../pausa`, `.../riprendi`, `.../stop`, `DELETE` | Pausa (definizione unica, sezione 7), ripresa, stop, chiusura | `sessioni_controllo` |
| `POST .../congela`, `.../scongela` | sospensione dei processi | `sessioni_congela` |
| `GET /api/sessioni/<id>/terminale` | terminale dal vivo (canale di `terminal_sessions`) | `sessioni_lettura` (vista) o `sessioni_input` |
| `GET /api/gestore`, `PUT /api/gestore/soglie`, `POST /api/gestore/<decisione>/forza` o `/annulla` | stato, soglie, forzare o annullare una decisione | `gestore_lettura`, `gestore_controllo` |

Eventi dal vivo sul canale SSE esistente (`session.state`, `session.cost`, `env.state`, `manager.decision`). Errori in
italiano con codice stabile. Idempotenza: avvio e creazione accettano `request_id`.

## 5. Permessi, gate, registro e rischi

Nuove capacità in `permissions.py` (gruppo «Ambienti e sessioni»), tutte `default=OFF`; il livello massimo della regia
AI lo imposta il capo (`assistant_levels`). Stati come le altre: spento / chiedi / libero.

| Azione | Capacità | Livello minimo | Registro (`ledger.py`) |
|---|---|---|---|
| leggere elenco e stato | `ambienti_lettura`, `sessioni_lettura`, `gestore_lettura` | libero | solo evento |
| creare, collegare, modificare ambiente | `ambienti_gestione` | chiedi | sì: chi, cosa, impronta |
| collegare segreti | `ambienti_segreti` | chiedi, sempre | sì, solo i nomi |
| avviare una sessione | `sessioni_avvio` | chiedi | sì: ambiente, agente, tetto |
| input al terminale (anche `terminale_scrivi`, `terminale_tasti`, sezione 6.1) | `sessioni_input` | nessun minimo né tetto fissi: il livello lo imposta il capo, fino a «libero»; regole sui comandi facoltative | sì, input redatto |
| pausa, riprendi, stop | `sessioni_controllo` | libero per il capo, chiedi per la regia | sì |
| congela | `sessioni_congela` | chiedi | sì |
| soglie e decisioni del gestore | `gestore_controllo` | solo il capo | sì |
| eliminare ambiente | `ambienti_elimina` | **ok esplicito del capo**; la regia può eliminare (livello predefinito «chiedi», modificabile dal capo) solo un ambiente senza modifiche non salvate né commit non pubblicati; il gestore mai | sì, con elenco dei file |
| avviare senza Docker | `fuori_recinto` (esiste, `permissions.py:210`) | chiedi, sempre, a ogni avvio | sì: comando, cartella, avviso mostrato |

Chi può fare cosa (capo, regia, gestore) è in sezione 4. Livelli della regia: nessun tetto fisso, nemmeno per `ambienti_elimina`: «chiedi» è il livello predefinito (un default, non una decisione del capo) e lo cambia il capo; fissi restano solo il vincolo «ambiente pulito» per la regia (decisione 3) e il divieto per il gestore. Per `sessioni_input` e i terminali nessun tetto fisso (sezione 6.1). Il gestore decide da solo `sessioni_controllo` per R1-R5 (Pausa, coda, ripresa, stop per il tetto) e il tetto; R2 congela solo se `sessioni_congela` è «libero» per il gestore, altrimenti Pausa; R6 è solo proposta.

### 5.1 Dati, percorsi e controlli (privacy)

Lo spec tocca segreti, codice dei progetti e provider AI esterni. Ogni riga ha un controllo e un criterio di sezione 10.

| Dato | Percorsi nel codice | Controllo | Criterio |
|---|---|---|---|
| Prompt e input verso la CLI (stdin o ACP) | nuovo `agent_sessions.py`, prima di stdin/`acp_client.py`; sul modello di `egress.outbound` (`egress.py:558`) e di `providers.py:1198`/`:1262` | `egress.outbound(testo, destinazione)` con la destinazione = provider della CLI, **prima** di ogni scrittura; vale anche per `sessioni_input` | 32 |
| Valori dei segreti | `store_secret_broker.StoreSecretBroker.redeem` (`store_secret_broker.py:75`, con il Gate; `issue` `:46`) sopra `local_vault.LocalAccessVault` (`local_vault/__init__.py:20`); `secret_refs` = nomi del broker; riscatto solo al lancio e a ogni Riprendi, con `issue` e poi `redeem` (punto 1) | mai nel contratto, nel registro, nei log, nel worktree, negli argomenti di `docker create/run/exec`, in `devcontainer.json`; il valore si ottiene solo tramite `redeem`; metodo di iniezione al punto 1 sotto | 10, 11 |
| Trascrizione del terminale | `terminal_sessions.py:67` (`redact_transcript` → `guardrails.redact`) | la trascrizione si salva solo redatta; l'input del capo nel ledger è redatto | 10 |
| Codice del worktree letto dalla CLI e inviato al suo provider | la CLI stessa (Claude Code, Codex, ...) legge i file e li manda al suo provider | **limite dichiarato**, con tutti i casi nel punto 3 sotto («Limite TLS»): nessun filtro sul contenuto che la CLI manda da sola (tunnel TLS: `egress.outbound` non lo vede). Controlli: consenso del capo **per agente e per provider** (copre anche i segreti collegati), rete solo verso gli host ammessi, nessun `.env` né `data/` nel worktree, mount vietati (punto 2) | 33, 12, 36 |
| Riassunto di consegna (prompt iniziale, ultime righe del trascritto, stato git) | nuovo `agent_sessions.py` → `Store` | prompt e righe passano da `guardrails.redact` **prima** del salvataggio; si salva solo il redatto; stessa conservazione del trascritto, cancellato a `closed`; in uscita `egress.outbound` | 15, 32 |
| Costi di sessione | `Ledger.write_cost` (`ledger.py:184`) | solo identificativi, numeri e importi (regola del registro costi) | 17, 34 |
| Uscita dei terminali della regia → provider della regia | `regia_terminali.py` (`terminale_leggi`, `schermo`, `attendi`) → `guardrails.redact` (`guardrails.py:49`) **prima** che l'uscita entri nel contesto del modello → `egress.outbound` (`egress.py:559`) con destinazione = provider della regia; registro redatto | **limite dichiarato**: con `cartella` sull'host la regia può leggere qualsiasi file che la shell mostra a schermo, e ciò che legge va al suo provider (solo ciò che `redact` riconosce viene tolto) | 39, 45 |
| Testo scritto nel terminale della regia | `terminale_scrivi` → regole sui comandi → `egress.outbound` → ledger redatto (`terminal_sessions.py:67`) | il testo scritto dalla regia va al suo provider come ogni suo output: redatto prima del registro; se `redact` modifica il testo decide l'impostazione `terminali_testo_redatto` (`rifiuta` / `chiedi` / `manda`, predefinito `chiedi`); nel registro va sempre la versione redatta | 40, 42, 45 |

1. **Segreti nell'ambiente.** I valori restano nel broker (`StoreSecretBroker`, `redeem` al lancio), mai nel contratto, nel registro, nei log o nel
   worktree. **Mai `-e NOME=valore` su `docker create/run`**: resterebbe nella configurazione del contenitore
   persistente e si leggerebbe con `docker inspect`. Metodo scelto, **a ogni esecuzione e non alla creazione**:
   - *in Docker*: **un contenitore per sessione di scrittura**; anche ogni sessione di sola lettura ha il suo contenitore, con il progetto montato `:ro`, nessun segreto e la stessa rete interna. Così
     nessuna sessione legge i file di un'altra e la Pausa di una non ferma le altre. Il contenitore nasce con una cartella vuota montata in sola lettura
     (`/run/ryzhuk`, che sull'host sta in una cartella temporanea dell'utente, fuori dal worktree, da `data/` e dal
     vault). Al lancio l'host scrive lì un file `<session_id>.env` (permessi 0600 dove esistono) con solo i segreti
     collegati, una riga `export NOME='valore'` per segreto con il valore passato da `shlex.quote`; il nome deve
     rispettare `^[A-Z_][A-Z0-9_]*$`, altrimenti il lancio è rifiutato. Il comando
     di avvio è `sh -c '. /run/ryzhuk/<id>.env && exec <agente>'`; il file si cancella dall'host appena il processo
     risulta avviato e comunque a fine sessione, al riavvio e a ogni errore (`finally`). Motivo: `docker exec -e` mette
     il valore negli argomenti di `docker`, visibili nell'elenco dei processi dell'host; `--env-file` lo lascia in un
     file non protetto; lo stdin è già occupato dal prompt e da ACP. Il file `ro` in una cartella montata una volta
     non appare né in `docker inspect` né negli argomenti;
   - *in `enclosure`*: i valori vanno solo nell'`env=` del processo figlio dell'host, per nome, ambiente minimo come
     S16a; mai nella riga di comando.
   **Passo `issue` → `redeem`** (firme in `store_secret_broker.py:46` e `:75`). Al lancio e a ogni Riprendi, per ogni segreto collegato: `lease = issue(agent=<agente della sessione>, credential_id, task_id=session_id, project_id=env.project_id)` e subito `redeem(lease.handle, agent_id=<id dell'agente>, task_id=session_id, project_id=env.project_id)` con gli stessi valori. L'handle è monouso e scade in 300 s: a ogni avvio o ripresa se ne emette uno **nuovo**, mai riusato. Il permesso che conta è `connettori` dell'agente di sessione (`issue` chiama `gate.check(agent, "connettori")`, che con «chiedi» blocca). Il lancio gira nel thread della sessione, mai nel ciclo del gestore. Il gestore (R5) mette solo in `queued`; se è lui a decidere una ripresa con segreti, chiama prima `Gate.allows(agent, "connettori")`: se la risposta non è «sì» crea la proposta nello `Store` e **non chiama mai `issue`**.
   La trascrizione passa da `redact_transcript`. Limite dichiarato: i processi figli dell'agente ereditano l'ambiente.
2. **Isolamento e comandi fuori recinto.** **`enclosure` non è isolamento** (`enclosure.py:1-17`): l'unica barriera
   vera è Docker; le regole deny di Claude Code «un sottoprocesso le aggira»; per gli altri agenti non c'è nessuna
   regola (`is_claude_code`, `enclosure.py:196`). Quindi: un agente esterno parte **solo in contenitore**. Senza Docker
   (`sandbox.available()` falso) **non parte**, salvo l'ok esplicito del capo sul permesso `fuori_recinto`
   (`permissions.py:210`): ogni avvio passa da `gate.check` come fa `enclosure.prepare` (`:357`, `outside` `:178`), con
   un avviso in plancia («questa CLI gira sul tuo computer con i tuoi permessi e può leggere anche `data/`») e una riga
   nel ledger. Il worktree è il solo posto scrivibile (`confined_path`, `enclosure.cwd_problem`). Mount vietati: radice
   del disco, `data/`, `.env`, cartella del vault, **la home come radice del mount** (le sue sottocartelle del progetto
   e dei worktree sono ammesse).
3. **Rete delle CLI.** Una CLI esterna deve raggiungere il suo provider: la rete `none` la rende inutilizzabile e la
   rete `allowlist` **oggi non esiste** (`sandbox.wrap` ha `--network={NETWORK}` fisso, `sandbox.py:80`). Decisione del
   capo: la CLI esce **solo verso gli host ammessi del suo provider** (sezione 6). È **lavoro nuovo (AS3b), non
   verificato con Docker vero**: un **proxy di uscita come contenitore compagno** (immagine `sandbox.IMAGE`, proxy
   Python senza dipendenze nuove: tunnel `CONNECT` ai soli host di una lista per agente, tutto il resto rifiutato e
   scritto nel ledger), collegato sia a una rete Docker **interna** (`docker network create --internal`), **una rete interna e un compagno per sessione** (le CLI di sessioni diverse non si vedono) sia al
   bridge. Il contenitore della CLI sta **solo** sulla rete interna (`docker run --network=<interna>`, `HTTPS_PROXY`
   verso il compagno), che ha il proxy come unico ponte: anche se la CLI ignora `HTTPS_PROXY`, non ha altra uscita.
   **Nessun proxy sull'host** (una rete `--internal` non ha via verso l'host). Profilo di rete nuovo in `sandbox.py`. Se
   il compagno non parte, la rete non si crea o in Docker vero la CLI ignora il proxy, la sessione parte con rete `none` o non parte; la rete libera si ha solo con l'ok esplicito `fuori_recinto` (avviso e ledger a ogni avvio, domanda 11), mai senza.
   Il testo che Ryzhuk stesso manda (prompt, input) passa da `egress.outbound` prima di uscire.

   **Limite TLS: tutti i casi.** Dentro un tunnel TLS né il proxy né `egress.outbound` vedono il contenuto. Per ogni
   caso, cosa si attenua e cosa resta scoperto; il consenso del capo per agente e fornitore (domanda 10) copre tutti:

   | Caso | Si attenua | Resta scoperto |
   |---|---|---|
   | Codice del worktree letto dalla CLI e mandato al suo provider | consenso per agente e provider; niente `.env` né `data/` nel worktree; mount vietati | il contenuto del codice che la CLI invia da sola |
   | Segreti iniettati nell'ambiente della CLI (punto 1), che la CLI può mandare al provider dentro il tunnel | solo i segreti collegati, solo in sessioni di scrittura, nessun segreto di fornitori diversi da quello consentito, consenso esplicito che li nomina | un segreto in ambiente può uscire verso il provider senza filtro |
   | Stesso host con un'altra chiave o un altro account (la lista per host non distingue) | `egress.outbound` sul testo di Ryzhuk; ledger delle connessioni (host, volume) | l'esfiltrazione verso lo stesso host con credenziali diverse |
   | Host ausiliari delle CLI (autenticazione, telemetria, aggiornamenti) e strumenti (npm, pip, git remoto) | tabella degli host per agente (sezione 6); registri dei pacchetti e git remoto **chiusi** salvo ok per ambiente; telemetria e aggiornamenti spenti dove la CLI lo consente | una CLI può non funzionare finché la tabella non è verificata; ogni host aperto è canale d'uscita |

   Fino ad AS3b gli agenti esterni in contenitore non hanno rete e quindi non lavorano
   (tranne con un modello locale): AS4a e successive dipendono da AS3b.

**Emendamento (decisione del capo, 10/12/2026, domanda 10).** Il progetto non è mai montato in scrittura per i modelli in Docker: ogni agente scrive solo nella sua copia separata (`git worktree`). L'unione nel progetto la fa un agente unificatore, mai il capo. L'unificatore unisce solo dopo una revisione indipendente e con la CI verde. Se il diff tocca file che l'host esegue (`.bat`/`.cmd`, `conftest.py`, hook e config di git, `.gemini/`, `.claude/`, `node_modules/.bin`, `pyproject.toml`) serve un secondo revisore indipendente.

4. **Cancellazioni.** `git worktree remove` senza `--force`; con modifiche non salvate o commit non pubblicati si
   rifiuta e mostra l'elenco. Branch non uniti mai cancellati senza ok. Prima di eliminare: impronta nel registro.
   Mai in batch dalla regia o dal gestore. La regia può eliminare un ambiente solo se pulito (nessuna modifica non salvata, nessun commit non pubblicato), con livello predefinito «chiedi» (ok del capo); con modifiche non salvate elimina solo il capo con conferma; il gestore mai.
5. **Codice non fidato.** Valgono le regole di `progetti-design` §7: le istruzioni nei file del progetto non sono ordini.
6. **Costi, in euro.** Ogni sessione ha un tetto in euro; al tetto la sessione si ferma (stop), non solo avviso. Ogni
   aggiornamento di `cost` di una sessione, **anche esterna**, scrive con `Ledger.write_cost` (`ledger.py:184`) **solo il
   delta** dall'ultima voce (id `session_id:seq`; `cost` è cumulativo, scrivere il totale conterebbe due volte; se il cumulativo riportato è minore dell'ultimo visto, la CLI è ripartita da 0 dopo Pausa e Riprendi o ripresa di riserva: è un segmento nuovo e il delta è il valore stesso): così
   `Store.spent_month` la vede e R4 ferma anche le sessioni esterne. `reported` (la CLI dà il costo: ACP, `stream-json`)
   diventa `dichiarato`; `estimated` (solo token: prezzo del modello × token) diventa `listino`; il cambio usato va in
   `reason`. Per le CLI in abbonamento, che non riportano nulla, **nessuna voce di costo**: la sessione porta il tetto a
   **tempo e a turni** (`budget_minutes`, `budget_turns`) al posto del tetto in euro e la plancia lo scrive («costo non
   misurabile»). Un costo che non si sa stimare non è mai presentato come 0 reale.
7. **Parità.** Un test AST controlla che ogni funzione pubblica dei servizi chiami `authorize` come prima istruzione e
   che ogni rotta nuova passi un attore (non chiami il servizio senza).

## 6. Pilotaggio degli agenti esterni

Modulo `acp_client.py`: client ACP minimo (JSON-RPC su stdio) copiato e adattato dallo schema e dal client Python
(provenienza annotata in `THIRD_PARTY_NOTICES.md`; nessuna dipendenza nuova, l'SDK intero non si usa; se una licenza fosse restrittiva si dice al capo di contattare l'autore). Metodi:
inizializza, nuova sessione (cwd = worktree), prompt, annulla, permessi richiesti (inoltrati a `Gate.ask`), ripresa se
l'agente la supporta. Dove ACP manca: sessione PTY di `terminal_sessions.py` con un profilo per agente.

| Agente | Via preferita | Ripresa nativa (documentazione ufficiale, letta il 10/12/2026) | Note |
|---|---|---|---|
| Claude Code | ACP con `claude-agent-acp` (Node); o driver S16b (`claude -p`, stream-json) | `claude --resume <id o nome>`, `claude -c`, `--session-id <uuid>`, `--fork-session` ([cli-reference](https://code.claude.com/docs/en/cli-reference)) | `--max-budget-usd` solo con chiave API |
| Codex | PTY; ACP solo se `codex` ha un modo ACP (da verificare; `zed-industries/codex-acp` è archiviato: si può prendere annotando la provenienza in `THIRD_PARTY_NOTICES.md`, e se la licenza manca o è restrittiva si dice al capo di contattare l'autore) | `codex exec resume <SESSION_ID>`, `codex exec resume --last "..."`; riusa cwd e sandbox originali ([non-interactive-mode](https://learn.chatgpt.com/docs/non-interactive-mode)) | `codex resume` interattivo non verificato |
| Cline | ACP: `cline --acp` ([cli-reference](https://docs.cline.bot/cli/cli-reference.md)); in ACP l'auto-approvazione è spenta | `cline --id <session-id>` (stessa fonte) | formato dell'id da provare con la CLI vera |
| Goose | ACP (dettagli da verificare) o PTY | `goose session --resume -n <nome>` o `--session-id <id>` ([goose-cli-commands](https://goose-docs.ai/docs/guides/goose-cli-commands)); `goose run --resume` | `run --resume -n` non confermato |
| OpenHands | ACP: `openhands acp` | `openhands --resume <ID>`, `--resume --last`, `openhands acp --resume <id>` ([command-reference](https://docs.openhands.dev/usage/cli/command-reference)) | la pagina dice CLI non più mantenuta attivamente |

Ogni agente ha un **profilo** (`ryzhuk_os/agent_profiles/`): comando, argomenti, prompt su stdin (mai nella riga di
comando), lettura del costo, ripresa. Un test di contratto per profilo con un agente finto (`tests/fakes/fake_acp_agent.py`).

**Host ammessi per agente** (da verificare con la CLI vera in AS3b; vuota finché non verificata, e allora l'agente non
parte): per ogni agente la tabella elenca l'host del provider, gli host di autenticazione, quelli di telemetria e
aggiornamento (spenti dove possibile). **Registri dei pacchetti (npm, pip) e git remoto: chiusi salvo ok del capo per
ambiente.** Senza quell'ok gli strumenti della CLI che li usano falliscono: è atteso e la plancia lo dice.

### 6.1 Terminali della regia (richiesta del capo, 10/12/2026)

Richiesta: «l'agente che parla con me e organizza e distribuisce il lavoro e comanda gli altri agenti [la regia] abbia la possibilità di avviare agenti sul terminale da lui scelto, cmd o powershell, e scriverci e leggerlo direttamente per avere il massimo controllo. I suoi limiti li decido io». Il canale strutturato (ACP, decisione 6) resta il preferito per gli agenti di codice; il terminale è per tutto il resto e come riserva.

**a) Scelta della shell.** Nuovo `ryzhuk_os/shells.py`: catalogo delle shell presenti sull'host, rilevate con `shutil.which`. Windows: `cmd` (`COMSPEC`), `powershell` (Windows PowerShell 5.1, `powershell.exe -NoLogo`), `pwsh` (PowerShell 7, `pwsh -NoLogo`), `wsl` (`wsl.exe`), `gitbash` (`%ProgramFiles%\Git\bin\bash.exe` o `git --exec-path` risalito; mai `System32\bash.exe`, che è WSL); POSIX: `bash`, `zsh`, `sh`. Ogni voce: `id`, comando, a capo da mandare (ConPTY vuole CR, `terminal.py:92`; il `write` di `_WinPty` già converte `\n` in `\r`), comando di uscita. Oggi `default_shell()` (`terminal.py:38-41`) usa solo `COMSPEC` su Windows e `SHELL` o `/bin/bash` su POSIX: resta il **default** quando `shell` manca. L'avvio accetta `shell=<id>`; id sconosciuto o shell assente sull'host = errore chiaro in italiano con l'elenco di quelle presenti. Rotta `GET /api/shell` per l'elenco (`sessioni_lettura`).

**b) Strumenti della regia.** Interfaccia piccola, in un modulo di servizio (`regia_terminali.py`) sopra `terminal_sessions.py` (`TerminalSessionManager`, `:230`; cursore `reconnect_cursor`, `:170`; trascrizione redatta `redact_transcript`, `:67`). Come i servizi della sezione 4: ogni funzione prende `actor` e chiama `authorize` come prima istruzione (rientra nel test AST, criterio 6).

| Strumento | Fa | Capacità (sez. 5) |
|---|---|---|
| `terminale_apri(shell, ambiente o cartella)` | apre un terminale con la shell scelta; cwd = worktree dell'ambiente o cartella confinata (`confined_path`); senza Docker gira sull'host e richiede `fuori_recinto` (decisione 11 e criterio 12, immutata); con ambiente `container` la shell è quella del contenitore, sulla stessa rete interna con proxy di AS3b (solo gli host ammessi); l'avviso dell'host dice che le CLI di agenti lanciate da lì non hanno proxy né costo misurato; il consenso vale solo per le CLI riconosciute, e una riga che ne lancia una senza consenso è rifiutata | `sessioni_avvio` (+ `fuori_recinto`) |
| `terminale_scrivi(id, testo, invio=True)` | scrive una riga; l'a capo è quello della shell; prima le regole sui comandi (punto d) e `egress.outbound` con destinazione = provider della CLI se il terminale ospita un agente, altrimenti nessuna; se il testo viene redatto decide l'impostazione `terminali_testo_redatto` (`rifiuta` / `chiedi` / `manda`, predefinita `chiedi`, il capo la cambia nel pannello); nel registro va sempre la versione redatta | `sessioni_input` |
| `terminale_tasti(id, ctrl_c, tab, esc, frecce)` | tasti speciali, mai testo libero | `sessioni_input` |
| `terminale_leggi(id, dal_cursore, max)` | testo pulito (senza sequenze ANSI) e **nuovo cursore** | `sessioni_lettura` |
| `terminale_schermo(id)` | lo schermo attuale riga per riga (punto c) | `sessioni_lettura` |
| `terminale_attendi(id, regex o silenzio_ms, timeout)` | ritorna appena l'uscita combacia con la regex o tace per `silenzio_ms`, altrimenti scade (stile expect); mai oltre `timeout` | `sessioni_lettura` |
| `terminale_chiudi(id)` | chiude il terminale | `sessioni_controllo` |

L'uscita letta passa da `guardrails.redact` come la trascrizione, **prima** di entrare nel contesto del modello; i segreti non compaiono mai nel testo restituito alla regia.

**Ambiente dei processi e CLI di agenti.** I processi dei terminali partono con lo stesso ambiente delle sessioni (sezione 5.1, punto 1): chiavi dei provider tolte dall'env, uscite di rete tramite il proxy AS3b per i terminali `container`, R4 invariato (con il freno di spesa tirato `terminale_apri` e `terminale_scrivi` sono bloccati). Se la riga eseguita lancia una CLI di agente nota (`claude`, `codex`, `gemini`, `aider`, `opencode`, ...; elenco in un solo posto, `agent_profiles/`), conta come avvio di sessione di quel provider e richiede il consenso della decisione 10 come ogni altra via; senza consenso la riga è rifiutata. Il riconoscimento analizza la riga, quindi è un parapetto aggirabile come le regole (punto d; `node .../cli.js`, alias, script): il confine vero è l'ambiente senza chiavi più il proxy.

**c) Lettura delle CLI a schermo intero.** Claude Code, Codex e simili sono TUI: il flusso grezzo di byte non è leggibile. Serve un emulatore VT che tenga lo schermo (griglia di caratteri, cursore, scorrimento). Candidato: `pyte` (Python puro). Scelta consigliata: **copiarlo adattato** in `ryzhuk_os/vt_screen.py` con provenienza e licenza in `THIRD_PARTY_NOTICES.md` (la licenza non è mai un limite, AGENTS.md «Riuso»); alternativa: dipendenza, solo se il capo la approva (domanda aperta 12.12). `terminale_schermo` legge dall'emulatore; `terminale_leggi` dalla trascrizione ripulita.

**d) Limiti, decisi dal capo.** Il tetto fisso «mai oltre chiedi» per `sessioni_input` della regia **è tolto** (sezioni 4 e 5): il livello di ogni capacità della regia, terminali compresi, lo imposta il capo nel pannello, fino a «libero». Restano:
- ogni scrittura nel registro (input redatto);
- il freno **Pausa** (`Gate.paused`, `gate.py:79`; e `Gate.agent_paused`): con il freno tirato `terminale_apri`, `terminale_scrivi` e `terminale_tasti` falliscono subito, anche a «libero»; `leggi`, `schermo`, `attendi` e `chiudi` restano possibili; ai terminali aperti dalla regia va `Ctrl+C` (come R4 con N = 0); le domande `Gate.ask` in attesa si chiudono come negate;
- `fuori_recinto` come deciso in decisione 11 (ok, avviso e ledger a ogni avvio sull'host);
- l'eliminazione degli ambienti come in decisione 3 (`ambienti_elimina`: solo ambienti puliti per la regia, mai il gestore; livello predefinito «chiedi», un default che il capo cambia).

**Regole facoltative sui comandi scritti** (consenti / chiedi / nega, per schema), nel pannello, sintassi tipo Claude Code: `Bash(git push:*)` (prefisso con `:*`) o schema esatto; il nome dello strumento è `Terminale(...)`. Setting `terminali_regole` (`store.set_setting`), vuote per default. Si valuta la **riga che parte davvero**, non il testo mandato: all'Invio (da `scrivi` o da `tasti`) la riga corrente si legge dall'emulatore VT (`vt_screen.py`), così storico, Tab e frecce sono coperti. La riga si divide sui separatori (`&&`, `||`, `;`, `|`, `&`, a capo) e ogni pezzo si valuta; le shell annidate si aprono e si valutano ricorsivamente (`cmd /c|/k`, `powershell|pwsh -Command|-c`, `-EncodedCommand` decodificato da base64 UTF-16LE, `bash|sh -c`, `wsl`). Se la riga non si analizza (`Invoke-Expression`/`iex`, comandi costruiti da variabili, script scaricati) e c'è almeno una regola «nega» o «chiedi», l'esito è «chiedi» (si chiude in sicurezza). Precedenza **nega > chiedi > consenti**; nessuna regola che combacia = vale il livello della capacità. Una regola «chiedi» passa da `Gate.ask` anche a «libero»; «nega» alza `Denied` e scrive il rifiuto nel ledger. Le regole non allargano mai un livello: «consenti» non supera quello impostato dal capo.

**Le regole sono un parapetto, non un confine.** Si aggirano (alias, script scritti su file e poi eseguiti, `$(...)`, backtick, `^` di cmd). Il confine vero è l'ambiente (contenitore o recinto) insieme al livello della capacità; il pannello lo dice in chiaro.

## 7. Pausa e ripresa (proposta di Carlo, due livelli)

**Livello 1, «Pausa» (definizione unica, predefinita).** Smettere di mandare input non basta: un turno autonomo
continuerebbe a spendere. La Pausa è quindi: (1) non si accettano più input; (2) si lascia finire il turno in corso per
al massimo N secondi (60 di base, nelle soglie); (3) scaduto N, annulla di ACP o `Ctrl+C` nel PTY; (4) **il processo si
chiude**, conservando `native_session_id` (se c'è) e la trascrizione redatta. In Docker, chiuso il processo, il
**contenitore si ferma** (`docker stop`, non `rm`: ogni sessione ha il suo contenitore, sezione 5.1) e libera la RAM; alla
ripresa `docker start`. `docker rm` solo alla chiusura (`closed`) o all'archiviazione della sessione, per tutti i tipi. La spesa si ferma. Stato `paused`, `pause_mode=turn`. «Riprendi» rimette in coda la stessa sessione e rilancia l'agente con la
ripresa nativa della tabella di sezione 6 (e, in Docker, rifà `issue`/`redeem` con un handle nuovo e riscrive il file dei segreti di sezione 5.1). Per questo
**sopravvive al riavvio del PC**. **Ripresa di riserva** per le sessioni senza `native_session_id` (agenti `internal`,
CLI senza ripresa): la Pausa non è mai rifiutata; si salvano il trascritto redatto e un **riassunto di consegna**
(prompt iniziale, ultime righe del trascritto, stato git del worktree, composto senza chiamare un modello; prompt e righe passano da `guardrails.redact` prima del salvataggio), poi
«Riprendi» rimette in coda la stessa sessione, con una sessione nativa nuova della CLI e quel contesto (passato da `egress.outbound`). La plancia mostra «ripresa senza
memoria nativa»: lo stato interno della CLI non si recupera, il lavoro sul worktree sì. Vale per capo, regia, freno
generale, S14b, R1 e R4.

**Chi mette in Pausa, sempre la stessa Pausa:**
- il capo o la regia (rotta `pausa`, `sessioni_controllo`);
- il gestore (R1);
- **il freno generale** `pausa` (`Gate.paused`, `gate.py:79`; setting `pausa`, `permissions.py:304`): tutte le sessioni
  in corso vanno in Pausa e nessuna ripresa o avvio nuovo finché il freno è tirato (stesso controllo di `Gate.may_start`,
  `gate.py:88-101`);
- **la pausa per agente del pannello S14b** (`Gate.agent_paused`, `gate.py:69`, collegata in `server.py:546` a
  `AGENT_PAUSES.is_paused`): le sessioni di quell'agente (`agent_id`) vanno in Pausa; la ripresa è dal pannello della squadra.
Un controllo ogni ciclo del gestore e a ogni avvio/ripresa; i quattro percorsi scrivono nel ledger con il motivo.

**Livello 2, «Congela» (subito, avanzato).** Sospende i processi senza chiuderli:
- in un contenitore: `docker pause` / `docker unpause`;
- host Windows: l'agente parte in un **Job Object**; i suoi processi si sospendono e riprendono con `NtSuspendProcess` /
  `NtResumeProcess` via `ctypes`, nessuna dipendenza. Verificato il 10/12/2026 su questa macchina: `ntdll` le espone.
  **Rischio:** API non documentate da Microsoft, possono cambiare; all'avvio si controlla `hasattr` e, se mancano,
  «Congela» si spegne e resta la Pausa;
- host POSIX: gruppo di processi con `SIGSTOP` / `SIGCONT`.
`psutil` NON è nel progetto: l'elenco dei processi viene dal Job Object o dal gruppo, senza dipendenze.
**Avvertenze mostrate prima di congelare:** una chiamata API in corso può scadere alla ripresa; la RAM non si libera;
non sopravvive al riavvio del PC (la sessione diventa allora `resumable` col livello 1).
Modulo `session_freeze.py`: `freeze(handle)`, `thaw(handle)`, tre implementazioni.

## 8. Gestore automatico (approvato dal capo il 10/12/2026: tutte le regole attive subito, R6 solo proposta)

Modulo `session_manager.py` (nome del ruolo: «gestore»; non è `Governor`). Gira in un ciclo ogni 30 s e **non ha poteri
suoi**: ogni azione è una chiamata alle stesse API della sezione 4 con l'identità «gestore», quindi passa da
`permissions.py`, `gate.py` e `ledger.py`. Con l'identità «gestore» (sezione 4) **decide da solo R1-R5 e il tetto** (tutte attive subito, domanda 8); solo
R6 (è una cancellazione) e la ripresa con segreti senza `connettori` a «sì» sono una proposta nello `Store` (`manager_decision.state=proposta`) che il capo applica o
annulla con la rotta `forza`/`annulla`, senza passare da `Gate.ask`. Se la capacità è «spento», non produce neppure la
proposta, solo la riga nel ledger.

Letture (tutte da riusare, nulla di nuovo se esiste):
- spesa, **in euro**: `Store.spent_month` è in dollari (`store.py:1092`) e le riserve aperte sono in dollari
  (`_open_usd`, `cost_governor.py:341`); il mese in euro è `(spent_month + _open_usd) / usd_per_eur` (`_decide`,
  `cost_governor.py:416-420`), confrontato con `monthly_cap_eur` (`:217`; 10 € al mese, decisione dell'08/12/2026,
  quaderno). In AS7 quel calcolo si estrae in una funzione pubblica di `cost_governor.py` (`month_spent_eur(store, when)`),
  usata da `_decide` e da R4: un solo calcolo. Mai confronto diretto di `spent_month` col tetto;
- avvisi di soglia: `alerts.py:Budget` (non si rifanno);
- coda: `durable.py:QueueItem` per la priorità e l'ordine di ripresa, o una tabella `session_queue` nello `Store` se non
  regge i campi (scelta in AS7, motivata nella PR);
- RAM e CPU: **nuovo** `resources.py` con una sola funzione `snapshot()` (RAM libera, CPU); Windows via `ctypes`
  (`GlobalMemoryStatusEx`, nessuna dipendenza), POSIX via `os.sysconf` e `/proc/meminfo`; se non legge, il gestore non
  prende decisioni sulle risorse e lo dice.

Regole (ognuna spegnibile; soglie in `PUT /api/gestore/soglie`, scritte con `store.set_setting` (`store.py:866`) e lette
con `permissions.setting` (`permissions.py:722`)):

| # | Regola | Soglia predefinita (prudente) | Azione |
|---|---|---|---|
| R1 | Sessione ferma da N minuti | 15 min senza eventi | Pausa (livello 1), **da solo** |
| R2 | Poca RAM | RAM libera sotto 15 % per 2 letture di fila | prima congela (se Congela è acceso, altrimenti Pausa), poi pausa o stop, dalla meno prioritaria; mai la sessione `foreground` |
| R3 | Troppe sessioni insieme | massimo = min(RAM libera / 1,5 GB, core fisici / 2), tra 1 e 3 | la nuova sessione va in `queued` |
| R4 | Tetto di spesa | 100 % del tetto mensile (10 €); avviso all'80 % | Pausa a tutte le sessioni con N = 0 (annulla subito, ACP cancel o `Ctrl+C`, senza attendere la fine del turno) (con ripresa nativa o di riserva, nessun lavoro perso) e blocca avvii nuovi fino al mese dopo o a un rialzo del capo, **da solo**; la spesa include le sessioni esterne (sezione 5, punto 6) |
| R5 | Ripresa | quando c'è spazio (R2 e R3 rientrati) | riprende in ordine di priorità, poi di arrivo, mai oltre il massimo |
| R6 | Orfani | ambiente senza progetto, worktree senza ambiente, contenitore senza sessione | **solo proposta**: elenco al capo; la pulizia è una cancellazione e parte solo con il suo ok |
| R7 | Senza progresso (lacuna L4, 10/12/2026) | nessun commit, nessun test verde in più e nessun file cambiato per `motore.minuti_senza_progresso` (30 min), oppure più di `motore.turni_max_tappa` turni | Pausa, poi nuova sessione col riassunto di consegna e un cambio di approccio; al secondo blocco agente o modello diverso dalla catena di ripiego; al terzo rapporto al capo; una sessione in pausa R1 è ripresa o sostituita, non resta `paused` per sempre |
| R8 | Quota del provider esaurita (lacuna L1, 10/12/2026) | stato di sessione `quota_esaurita` con `riprendi_dopo` letto dal segnale `segnale_quota` del profilo (regex dell'uscita, codice d'uscita, errore ACP) o attesa 5, 15, 60 min | la tappa passa alla coppia agente-provider successiva della `catena_ripiego` già approvata al piano (consenso A10 chiesto una volta sola); all'orario la prima coppia torna disponibile; senza catena una sola domanda al capo, nessuna pausa e ripresa a raffica. Moduli: `provider_quota.py`, `provider_fallback.py` (spec Provider-cloud, 3.2) |

Regole generali:
- **Isteresi:** una regola non scatta di nuovo per 5 minuti sulla stessa sessione (niente pausa e ripresa a raffica).
- **Il capo vince:** la sessione `foreground` e quelle marcate «non toccare» non si fermano da sole; con il tetto R4 si
  ferma tutto comunque, perché è una regola di spesa del capo.
- **Registro:** ogni decisione è una riga nel ledger con regola, soglia, valore letto, sessioni toccate e motivo in
  italiano (`manager_decision.py`: `decision_id`, `rule`, `inputs`, `action`, `targets`, `state`: `proposta`,
  `applicata`, `forzata`, `annullata`, `rifiutata`).
- **Forzare o annullare:** dalla plancia il capo può forzare una proposta, annullare una decisione applicata (riprende o
  ripristina lo stato precedente, dove possibile) o spegnere una regola. Le soglie sono sue e non si cambiano dal gestore.
- Se il gestore stesso si ferma o sbaglia, le sessioni restano nello stato in cui sono.
- **Ripresa all'avvio (lacuna L2, 10/12/2026):** al riavvio del PC `motore.recover()` (spec Motore, 3.10) rimette in coda le sessioni `resumable` delle tappe `running`, con R3 come limite e il freno generale rispettato; è l'unica azione all'avvio e non cancella nulla. Una voce nell'Utilità di pianificazione di Windows creata da `Avvia.cmd` (attivazione all'accesso) esiste solo con l'ok del capo, una volta.

## 9. Interfaccia della plancia

Area «Ambienti e sessioni» in `ryzhuk_os/web/` (italiano; parità del frontend di `.clinerules/`). Si apre dalla scheda
di un progetto («Apri ambiente») e dal menu.
```
Ambienti                             [+ Nuovo da progetto] [Collega esistente]
 * shop-fix-login  worktree ryzhuk/fix-login  contenitore  pronto  2 sessioni  [Apri] [Archivia]
Sessioni            RAM libera 41 %  Spesa mese 3,10 / 10 €   Gestore: attivo [Soglie]
 > claude-code  shop-fix-login  in corso  4 min  0,42 € / tetto 2 €  [Terminale] [Pausa] [Congela] [Stop]
   goose        shop-fix-login  in coda (max 2 insieme)                  [Avvia ora]
Decisioni del gestore: «Pausa a goose: ferma da 15 min» [Annulla]  | Orfani: 2 [Vedi e pulisci]
Terminale dal vivo (selezionata) | Diff del worktree (S15b) | Costi | Registro delle azioni
```
Il capo vede stato di ambienti e sessioni, differenze rispetto a `main`, costi e tetto, permessi in attesa (esistente),
registro di capo, regia e gestore. Si mostra sempre il comando sottostante. «Elimina» chiede conferma con l'elenco.

## 10. Criteri di accettazione (offline: processo finto, Docker finto, git in cartelle temporanee, orologio, RAM e costi finti)

1. I contratti fanno andata e ritorno e passano gli schemi; gli esempi non validi no.
2. Creare un ambiente produce un `git worktree` vero (`git worktree list`) sul branch richiesto.
3. Collegare un worktree esistente non lo modifica (impronta uguale).
4. Eliminare con modifiche non salvate o commit non pubblicati è rifiutato; con ok e senza, rimuove worktree e contenitore finto. La regia elimina (con ok) un ambiente pulito e viene rifiutata su uno con modifiche non salvate; il gestore non elimina mai.
5. Le transizioni fuori tabella alzano errore; la tabella è testata cella per cella.
6. Ogni funzione pubblica dei servizi chiama `authorize` per prima; una rotta senza capacità rifiuta e non chiama il servizio (test AST e a runtime).
7. Per la regia, con «chiedi» l'azione attende `Gate.answer` (il silenzio oltre `attesa_approvazione` vale no); con «spento» non parte.
8. Capo (`is_admin`, nessun `Gate.check`, solo ledger) e regia (`Gate.check` con `assistant_levels`) ottengono la stessa risposta dalla stessa rotta quando la regia è a «libero»; per `ambienti_elimina` vale il livello impostato dal capo (predefinito «chiedi»), ma la regia elimina solo ambienti puliti; per `sessioni_input` vale il livello impostato dal capo fino a «libero» (criterio 40); il gestore non può chiamare né l'uno né l'altro.
9. Ogni azione scrive una riga firmata nel ledger; la catena resta valida.
10. Nessun valore di segreto (marcatore finto) compare in contratto, registro, log, trascrizione, worktree né negli argomenti di `docker create`, `run` ed `exec` del Docker finto; il file dei segreti è montato `ro`, esiste solo durante la sessione ed è cancellato a fine sessione, a errore e al riavvio; il valore si ottiene solo tramite `StoreSecretBroker.redeem` (`issue` poi `redeem` con `agent_id`, `task_id`=`session_id` e `project_id`; a ogni Riprendi un handle nuovo). Se `Gate.allows` non è «sì», il gestore crea la proposta e `issue` non è mai chiamato.
11. Il processo finto parte con ambiente minimo e prompt su stdin; vede la variabile esportata dal file dei segreti, un valore `$(touch x)` non crea `x`, un nome fuori da `^[A-Z_][A-Z0-9_]*$` è rifiutato, e una sessione non legge il file di un'altra (un contenitore per sessione).
12. Senza Docker e con isolamento `container` la sessione non parte (`SandboxUnavailable`); con `enclosure` parte **solo dopo l'approvazione di `fuori_recinto`** (senza, rifiutata), con avviso in plancia e riga nel ledger. Con Docker il vettore `docker` prodotto ha la rete del profilo (mai `none` per le CLI con provider, mai `host`), il mount `ro` dei segreti e nessun mount vietato.
13. Client ACP finto: avvio, prompt, annulla, permesso inoltrato a `Gate.ask`, ripresa con id nativo.
14. Per ogni profilo il vettore degli argomenti di ripresa è quello della tabella di sezione 6.
15. «Pausa» chiude il processo entro N s conservando `native_session_id` (turno autonomo compreso: nessuna spesa dopo) e, in Docker, esegue `docker stop` (mai `rm`) sul contenitore, con `docker start` a «Riprendi»; `docker rm` solo a `closed` o all'archiviazione; con due sessioni nello stesso ambiente la Pausa di una non ferma l'altra; «Riprendi» rimette in coda la stessa sessione (stesso `session_id`, tetti e `cost` invariati) e usa la ripresa nativa; lo stato sopravvive a un riavvio simulato. Senza id nativo la Pausa non è rifiutata: salva trascritto e riassunto di consegna, «Riprendi» rimette in coda la stessa sessione con quel contesto e la plancia mostra «ripresa senza memoria nativa»; stesso caso per freno generale, S14b, R1 e R4. Un segreto finto nel prompt iniziale e nelle righe del trascritto non compare nel riassunto salvato.
16. «Congela»: Docker finto riceve `pause`/`unpause` con l'id giusto; POSIX invia `SIGSTOP`/`SIGCONT` a un processo finto; Windows chiama `NtSuspendProcess`/`NtResumeProcess` finti; se mancano, «Congela» risulta spento.
17. Il tetto di costo di sessione, in euro, la ferma (`stopped` con motivo); per una CLI senza costo riportato vale il tetto a tempo e a turni.
18. Al riavvio le sessioni vive diventano `resumable` o `failed`, mai «running» fantasma.
19. Il terminale dal vivo si ricollega col cursore senza perdere né duplicare output.
20. Test di architettura: `subprocess`, `docker` e `git worktree` solo nei moduli dedicati; nessun test apre `data/` né la rete.
21. Gestore R1: con l'orologio finto avanzato di 15 min senza eventi, la sessione va in Pausa e il ledger ha la decisione col motivo; prima dei 15 min no.
22. Gestore R2: con RAM finta sotto soglia per due letture si congela la sessione meno prioritaria; mai quella `foreground`; con una lettura sola non scatta.
23. Gestore R3: con RAM e CPU finte il massimo calcolato è quello atteso (tra 1 e 3); la quarta sessione va in `queued`.
24. Gestore R4: con cambio finto diverso da 1 (per esempio 1,25), `spent_month` finto in dollari e una riserva aperta, il mese in euro è `(spent_month + riserve) / cambio`; al 100 % del tetto in euro tutte le sessioni vanno in Pausa con N = 0 (nessuna voce di costo dopo il comando) (quelle senza id nativo con la ripresa di riserva) e un nuovo avvio è rifiutato; all'80 % solo l'avviso (`alerts.Budget`).
25. Gestore R5: liberato un posto, riprende la sessione a priorità più alta; a pari priorità la più vecchia; mai oltre il massimo.
26. Gestore R6: gli orfani producono solo una proposta; senza l'ok del capo nessun file viene toccato.
27. Isteresi: la stessa regola non ricolpisce la stessa sessione entro 5 minuti (orologio finto).
28. Forzare e annullare una decisione cambiano lo stato e scrivono nel ledger; annullare una pausa riprende la sessione.
29. Se `snapshot()` non legge la RAM, R2 e R3 non agiscono e il gestore segnala «risorse non leggibili».
30. Il gestore decide da solo R1-R5 e il tetto; R6 (e la ripresa con segreti senza `connettori` a «sì») resta `proposta` nello `Store` senza bloccare il ciclo finché il capo non usa `forza` o `annulla`; il ciclo da 30 s non perde proposte né si blocca. Caso con la capacità a «chiedi»: il Gate finto fallisce se `check` o `ask` sono chiamati, e il gestore crea comunque la proposta (legge solo `allows`); con «spento» solo la riga nel ledger. R5 con `connettori` a «chiedi» non blocca il ciclo.
31. Plancia: l'area mostra elenco, stato, costi, decisioni; i pulsanti non permessi sono spenti (parità del frontend).
32. Prompt e `sessioni_input` passano da `egress.outbound` prima di stdin/ACP: un segreto finto nel prompt esce redatto (trasporto finto).
33. Il consenso del capo per agente e provider manca: la sessione non parte; con il consenso, solo gli host ammessi di quel provider sono nella lista del proxy (AS3b); il consenso nomina anche i segreti collegati.
34. Ogni aggiornamento di `cost` di una sessione, anche esterna, scrive `Ledger.write_cost`; la spesa compare in `Store.spent_month`; per una CLI in abbonamento non c'è nessuna voce di costo e la plancia dice «costo non misurabile». Tre aggiornamenti cumulativi di `cost` (con delta, id `session_id:seq`) danno in `spent_month` la somma giusta, una volta sola; `reported` è `dichiarato`, `estimated` è `listino`, il cambio è in `reason`. Caso Riprendi: dopo Pausa e Riprendi il costo riportato riparte da 0 (per esempio 0,40 poi 0,10 e 0,25): la somma in `spent_month` è giusta e non ci sono voci negative.
35. Il freno generale (`pausa`) mette in Pausa tutte le sessioni e blocca avvii e riprese; la pausa S14b di un agente mette in Pausa le sue sessioni (`Gate.agent_paused` finto); con il freno tirato R5 non riprende nulla.
36. Il proxy di uscita (AS3b, non verificato con Docker vero) è un contenitore compagno: il Docker finto riceve `docker network create --internal`, il contenitore compagno collegato a rete interna e bridge, e `docker run --network=<interna>` per la CLI (mai bridge, mai `host`); il proxy lascia passare gli host ammessi del provider e rifiuta ogni altro, scrivendo il rifiuto nel ledger; due sessioni hanno due reti interne e due compagni distinti; senza compagno la sessione non ha rete (`none`) o non parte; con l'ok esplicito `fuori_recinto` (avviso e ledger) può avere la rete libera, mai senza. Terminali della regia (sezione 6.1):
37. Scelta della shell con catalogo finto (`shutil.which` finto): `cmd`, `powershell`, `pwsh`, `wsl`, `gitbash` (percorso Git, non `System32\bash.exe`) rilevate o assenti; `shell` mancante = default (`COMSPEC`); id sconosciuto o shell assente = errore chiaro in italiano; `GET /api/shell` elenca solo le presenti.
38. `terminale_attendi` con regex: ritorna alla prima uscita che combacia; con `silenzio_ms`: ritorna quando l'uscita tace (orologio finto); scaduto `timeout` senza match: esito «scaduto», mai blocco.
39. `terminale_schermo` su una sequenza ANSI di una TUI finta (cancella schermo, posiziona il cursore, scrive in due righe, colori) restituisce le righe attese; `terminale_leggi` restituisce testo pulito e un cursore che, rilanciato, non perde né duplica righe; un segreto finto nell'uscita arriva redatto.
40. Regola «nega» (`Terminale(git push:*)`): `terminale_scrivi` di `git push origin main` è rifiutata, il PTY finto non riceve nulla e il ledger ha il rifiuto; un comando non coperto passa; con «chiedi» attende `Gate.answer`. Livello «libero» per `sessioni_input`: nessuna domanda (`Gate.ask` finto fallisce se chiamato) e la scrittura arriva al PTY finto. Aggiramenti, tutti rifiutati o resi «chiedi» con regola su `git push`: `a || git push`, `a & git push`, riga con a capo, `cmd /c git push`, `powershell -Command "git push"`, `-EncodedCommand` con `git push` in base64 UTF-16LE, `bash -c 'git push'`, `wsl git push`; riga non analizzabile (`iex $x`) con una regola «nega» = «chiedi»; freccia su che richiama `git push` dalla cronologia + `terminale_scrivi("", invio=True)` e Tab che completa + Invio (via `terminale_tasti`): la riga letta dal VT è valutata e rifiutata.
41. Pausa: con `Gate.paused` vero (e con `Gate.agent_paused` vero) `apri`, `scrivi` e `tasti` sono bloccati anche a «libero», nessun byte al PTY finto; `leggi`, `schermo`, `attendi` e `chiudi` funzionano; a freno rilasciato la scrittura riprende. Con il freno tirato ai terminali aperti dalla regia arriva `Ctrl+C` (una volta), una domanda `Gate.ask` in attesa vale «no».
42. Ogni strumento chiama `authorize` per primo (test AST, criterio 6); `terminale_apri` sull'host senza `fuori_recinto` approvato è rifiutato; ogni scrittura va nel ledger redatta.
43. Ambiente dei terminali: il Docker finto riceve `--network=<interna>` per un terminale `container` (mai bridge né `host`); l'env del processo non contiene chiavi dei provider; un terminale sull'host mostra l'avviso (CLI senza consenso, proxy né costo); con il freno R4 tirato `terminale_apri` e `terminale_scrivi` sono rifiutati; una riga `claude -p x` (o `codex`, `gemini`, `aider`, `opencode`) senza consenso della decisione 10 è rifiutata, con consenso passa.
44. `terminale_tasti` manda solo le sequenze ammesse (testo libero rifiutato); `terminale_chiudi` termina il PTY finto e scrive nel ledger.
45. Privacy: un segreto finto nell'uscita letta arriva redatto al contesto del modello e a `egress.outbound` verso il provider della regia; un testo scritto con un segreto finto, con `terminali_testo_redatto` = `rifiuta`, è rifiutato e il PTY finto non riceve nulla; con `chiedi` (predefinito) parte solo dopo l'ok e con `manda` parte; in tutti e tre i casi il ledger ha solo la forma redatta.
46. (L1, R8) Un agente finto stampa «usage limit reached, resets 15:00»: la sessione va in `quota_esaurita` con `riprendi_dopo` = 15:00 (orologio finto), la tappa continua sulla coppia successiva della catena entro un ciclo del gestore e alle 15:00 la prima torna disponibile; senza catena una sola domanda al capo, nessuna pausa e ripresa a raffica (isteresi di 5 min).
47. (L2) Con riavvio simulato (store su disco, processo nuovo) le sessioni `resumable` delle tappe `running` sono rimesse in coda senza clic entro un ciclo del gestore, con R3 e il freno generale rispettati; nessuna sessione `closed` riparte; la voce di Windows non si crea senza l'ok del capo.
48. (L4, R7) Un agente finto che ripete lo stesso output per 30 minuti (orologio finto) è messo in pausa e sostituito da una nuova sessione col riassunto di consegna; al secondo blocco cambia agente o modello; al terzo c'è il rapporto al capo; una sessione in pausa R1 è ripresa o sostituita, non resta `paused`.

## 11. Tappe proposte (una PR ciascuna, in ordine)

| Tappa | Contenuto | Dipende da | Modello / rischio |
|---|---|---|---|
| AS0 | Contratti `environment`, `agent_session`, `manager_decision`, schemi, registro, tabella degli stati, capacità in `permissions.py`, `permissions.manager_agent(store)` | spec approvato | Sonnet / basso |
| AS1 | `git_worktrees.py` (crea, collega, elenca, rimuove sicuro; regole di Worktrunk come idea) + `Environment` nello `Store` | AS0, copia locale dei Progetti | Sonnet / medio |
| AS2 | Isolamento: profili in `sandbox.py`, `container_spec` in formato devcontainer, un contenitore per sessione (stop alla Pausa, rm a `closed`) | AS1 | Opus / alto (recinto) |
| AS3 | Segreti nell'ambiente: cartella `ro` montata una volta, file temporaneo per sessione, ambiente minimo, mount vietati, trascrizione (sezione 5.1) | AS2, S16a | Opus / alto (segreti) |
| AS3b | Uscita di rete delle CLI: contenitore compagno proxy su rete Docker interna dedicata, lista di host per agente (lavoro nuovo, non verificato con Docker vero), profilo di rete in `sandbox.py`, consenso per agente e provider | AS2 | Opus / alto (rete) |
| AS4a | `agent_sessions.py`: sessioni, tabella degli stati, riavvio, `authorize`, costi in euro e `write_cost`, Pausa unica con freno generale e S14b; agente finto, nessun profilo vero | AS1, AS3, AS3b, S16b | Opus / alto |
| AS4b | `agent_profiles/` dei cinque agenti, sessioni PTY, ripresa nativa (vettori della sezione 6), `egress.outbound` su prompt e input | AS4a | Opus / medio |
| AS5 | `acp_client.py` e profili ACP con agente finto | AS4b | Sonnet / medio |
| AS6 | `session_freeze.py` (Docker, Job Object, POSIX) | AS4a | Opus / medio (API non documentate) |
| AS7 | `resources.py`, estrazione di `month_spent_eur` in `cost_governor.py`, `session_manager.py` (R1-R5 azioni, R7 «senza progresso» e R8 «quota esaurita» del 10/12/2026 con ripresa all'avvio (`motore.recover()`), R6 proposta nello `Store`, decisioni nel ledger, soglie); chiama i servizi con l'attore «gestore» e `authorize`, **non** le rotte | AS4a, AS6 | Opus / alto (ferma e cancella) |
| AS8a | Rotte `/api/ambienti`, `/api/sessioni`, `/api/gestore` (sottili: ricavano l'attore e chiamano i servizi), eventi SSE, test AST | AS1-AS7 | Sonnet / medio |
| AS8b | Area della plancia, regia AI sulle stesse rotte, documenti; pannello dei livelli e delle regole dei terminali della regia | AS8a, S15b, AS-T3 | Sonnet / medio |
| AS-T1 | `shells.py`: catalogo delle shell, `shell=<id>` all'avvio, default `COMSPEC`, `GET /api/shell` (criterio 37) | AS0 (`GET /api/shell` usa la capacità `sessioni_lettura`; `terminal.py` e `terminal_sessions.py` esistono già) | Sonnet / basso |
| AS-T2 | Strumenti `terminale_*` (`regia_terminali.py`) con `authorize`, lettura pulita col cursore, `attendi`, emulatore VT `vt_screen.py` (copia di `pyte` con provenienza, domanda 12.12), blocco con Pausa (criteri 38, 39, 41, 42, 43, 44, 45) | AS-T1, AS0 (capacità e `authorize`), AS1 (per `ambiente`; la variante `cartella` non lo richiede), AS3b (rete), AS4b (`agent_profiles/`) | Opus / alto (scrive su un terminale reale) |
| AS-T3 | Regole sui comandi (consenti/chiedi/nega, setting `terminali_regole`), livello «libero» senza tetto fisso (criteri 40, 8; le regole sono un parapetto, non un confine) | AS-T2 | Opus / alto (limiti e permessi) |

Il controllo dei permessi sta nei servizi dalla tappa che li crea (AS1 per `environments.py`, AS4a per
`agent_sessions.py`): da AS1 ad AS7 nessun servizio esiste senza `authorize`, quindi il gestore (AS7) non ha bisogno
delle rotte di AS8a. Ogni tappa porta il suo test e aggiorna `docs/roadmap.md`. AS2, AS3, AS3b, AS4a, AS4b, AS7, AS-T2 e AS-T3 toccano recinto, segreti, rete, driver o
cancellazioni: revisione indipendente del diff.

## 12. Decisioni del capo (10/12/2026)

Le decisioni 1-11 sono chiuse; la 12 è aperta. Il corpo della spec è allineato a queste scelte.

1. **Più sessioni sullo stesso ambiente.** Decisa (capo 10/12/2026): libero (c). Carlo ha detto il rischio di sovrascritture; la plancia avvisa (sezione 3).
2. **Isolamento predefinito per gli agenti esterni.** Decisa (capo 10/12/2026): contenitore Docker con uscita solo verso l'host del provider (AS3b); senza Docker l'agente non parte, salvo l'ok esplicito `fuori_recinto` con avviso e ledger (`enclosure` non è isolamento).
3. **Chi elimina ambienti.** Decisa (capo 10/12/2026): anche la regia, se l'ambiente non ha modifiche non salvate né commit non pubblicati (livello predefinito «chiedi», un default modificabile dal capo e non una sua decisione); con modifiche solo il capo con conferma; il gestore mai (sezioni 4, 5, criterio 4).
4. **Pausa e congela.** Decisa (capo 10/12/2026): prima la Pausa, poi Congela (AS6) dopo la prova su Windows.
5. **Client ACP.** Decisa (capo 10/12/2026): copia minima, nessuna dipendenza. Licenze: mai un limite; si prende, si annota la provenienza in `THIRD_PARTY_NOTICES.md` e, se la licenza è restrittiva, si dice al capo di contattare l'autore.
6. **Agenti subito.** Decisa (capo 10/12/2026): Claude Code e Cline, poi Goose, Codex, OpenHands (la CLI di OpenHands risulta non più mantenuta attivamente).
7. **Ordine rispetto alla squadra.** Decisa (capo 10/12/2026): aspettare S16a (per AS3) e S16b (per AS4a).
8. **Gestore: autonomia.** Decisa (capo 10/12/2026): tutte le regole attive subito (R1-R5 e il tetto); R6 resta proposta perché è una cancellazione (sezione 8).
9. **Soglie predefinite.** Decisa (capo 10/12/2026): quelle consigliate della sezione 8 (15 min, RAM libera sotto 15 %, massimo 1-3 sessioni, avviso all'80 %); il tetto di 10 € al mese resta quello dell'08/12.
10. **Codice e segreti verso il provider.** Decisa (capo 10/12/2026): consenso per ogni coppia agente-provider, che nomina anche i segreti collegati, rivedibile.
11. **Proxy di uscita (AS3b), CLI che lo ignora.** Decisa (capo 10/12/2026): rete libera con `fuori_recinto` (ok esplicito, avviso e ledger a ogni avvio); mai senza quell'ok.
12. **Terminali della regia, emulatore VT (APERTA).** Domanda al capo: per leggere le CLI a schermo intero serve un emulatore VT. Opzione consigliata: **copiare** `pyte` adattato in `ryzhuk_os/vt_screen.py`, con provenienza e licenza in `THIRD_PARTY_NOTICES.md` (nessuna dipendenza nuova, regola «Riuso»). Alternativa: aggiungerlo come dipendenza (serve il tuo ok). Fino alla risposta si procede con la copia. Il resto della sezione 6.1 (shell a scelta, strumenti, limiti e regole del capo) è la richiesta del 10/12/2026.
