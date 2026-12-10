# Ambienti di lavoro e sessioni degli agenti — spec di design (10/12/2026)

Stato: **da approvare dal capo**. Fase 3 del flusso (solo documenti). Fonte del riuso: `docs/riuso/ambienti-sessioni.md`.

## 1. Scopo e scelte del capo

Richiesta del capo (10/12/2026): «devo avere la possibilità di creare, collegare e gestire interamente e completamente
gli ambienti di lavoro in cui lavorano gli agenti, anche le sessioni; pieno controllo di tutto». Poi: «crea un sistema
che permette la gestione in modo ottimale» (da qui il Gestore automatico, sezione 8).

| Scelta | Decisione (10/12/2026) |
|---|---|
| A1 | Controllano il capo dalla plancia e una regia AI dentro Ryzhuk OS, con le stesse funzioni e le stesse API. Ogni azione passa da `permissions.py`, `gate.py` e `ledger.py`, da estendere e mai aggirare. |
| B1 | Un **ambiente** = cartella del progetto + `git worktree` vero + contenitore Docker o recinto (`sandbox.py`, `enclosure.py`) + strumenti + segreti (`vault.py`) + permessi. |
| C1 | Le **sessioni** sono sia di agenti interni sia di agenti di codice esterni (Claude Code, Codex, Cline, Goose, OpenHands). Per ognuna: avvio, collegamento a un ambiente, terminale dal vivo, pausa e ripresa, stop, stato e costi. |

Fuori scopo: uso da telefono, vendita, scrittura di un nuovo agente di codice, Gitea locale.
Valore (uso personale): vale la pena. Esistono prodotti simili (Superset, Emdash, Vibe Kanban, claude-squad) ma sono app
TS/Rust senza permessi, vault e registro nostri: si imita il disegno e si riusa `terminal_sessions.py`. Costo: 9 tappe
(sezione 11); la più rischiosa è AS3 (segreti e recinto).

## 2. Cosa esiste già e cosa manca

| Pezzo | Dove (verificato su main) | Fa | Manca |
|---|---|---|---|
| Recinto percorsi | `ryzhuk_os/worktree.py:Worktree`, `confined_path` (`:23`) | cartella confinata con capacità | non è un `git worktree`: niente branch, elenco, stato |
| Recinto Docker | `ryzhuk_os/sandbox.py:wrap`, `available` (`:54`, `:29`) | comando usa-e-getta, rete `none`, cwd in `/work` | un solo profilo; nessun contenitore persistente, mount o rete configurabili |
| Cwd e recinto CLI | `ryzhuk_os/enclosure.py:prepare` (`:357`), `choose_cwd` (`:155`), `with_claude_deny` (`:228`) | sceglie cwd, negazioni per Claude Code | solo Claude Code riconosciuto |
| Lancio CLI | `ryzhuk_os/providers.py` (~`:941-969`), `external_engines.py:EngineKind` | una CLI come processo breve | nessuna sessione lunga, nessun ACP |
| Sessioni terminale | `ryzhuk_os/terminal_sessions.py:TerminalSession` (`attach`, `detach`, `write`, `resize`, `cancel`), `TerminalSessionManager` (`:230`); rotte `server.py:634-668` | PTY vivo, riconnessione con cursore, trascrizione redatta | profili agente di codice, pausa, legame con ambiente e costi |
| Terminale agente interno | `hub.py:Hub.run_terminal` | un terminale per agente col gate | vista dal vivo |
| Lease e watchdog | `ryzhuk_os/compute/watchdog.py:Watchdog`, `CostTracker`; `lease_manager.py`, `recovery.py` | stati dei lease per risorse di calcolo | non collegati alle sessioni |
| Permessi, gate, registro | `permissions.py:Capability` (`:33`), `gate.py:Gate`/`Denied`, `ledger.py:Ledger.write`/`write_cost` | applicazione dei permessi, approvazioni, costi | capacità per ambienti e sessioni |
| Spesa e tetto | `store.py:Store.spent_month`/`spent_today` (`:1086`), `ledger.py:Ledger.spent_since` (`:214`), `cost_governor.py:monthly_cap_eur` (`:217`, 10 se vuoto), `settle` (`:511`), `CostDenied` (`:571`), `alerts.py:Budget` (`:163`) | spesa reale del mese e tetto già applicato alle chiamate API | non fermano le sessioni lunghe di agenti esterni |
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
`isolation` (`enclosure`, `container`), `container_spec`, `tools`, `secret_refs` (solo nomi del vault, mai valori),
`capabilities`, `network` (`none`, `allowlist`), `state`, `created_at`, `updated_at`, `fingerprint`.
`container_spec` segue il formato `devcontainer.json` (solo formato, CC-BY-4.0, niente CLI): `image`, `mounts`,
`containerEnv` (solo nomi), `forwardPorts`, `postCreateCommand`; sopra `sandbox.py`, esteso con profili.

**AgentSession**: `schema_version`, `session_id`, `env_id`, `agent_kind` (`internal`, `claude-code`, `codex`, `cline`,
`goose`, `openhands`), `agent_id`, `transport` (`internal`, `acp`, `pty`), `native_session_id`, `terminal_id`, `state`,
`pause_mode` (`turn`, `freeze`, vuoto), `priority`, `foreground` (bool), `started_at`, `last_event_at`, `cost`
(`tokens_in`, `tokens_out`, `usd`, `source`: `reported` o `estimated`), `budget_usd`, `stop_reason`.

Stati e transizioni (tabella nel codice; ogni passaggio fuori tabella alza errore):

```
Ambiente:  creating -> ready <-> in_use ; ready|in_use -> broken ; ready -> archived -> deleted
           (deleted solo da archived, con ok del capo; in_use non si cancella)
Sessione:  queued -> starting -> running <-> paused(turn) ; running <-> frozen ;
           running|paused|frozen -> stopping -> stopped ; running -> failed ;
           stopped|failed -> resumable (se native_session_id) -> queued ; stopped|failed -> closed
```

Una sessione `running` ha un solo ambiente; più sessioni sullo stesso worktree solo con ok del capo (conflitti di
scrittura). Ambienti e sessioni stanno nello `Store` (SQLite esistente) e si riprendono al riavvio.

## 4. API e rotte

Una sola API per plancia e regia AI (la regia entra come agente con i suoi permessi: nessuna rotta riservata, nessun
percorso alternativo). Moduli `environments.py` e `agent_sessions.py`; le rotte in `server.py` sono sottili e chiamano
`Gate.check` prima del servizio. Prefissi `/api/ambienti`, `/api/sessioni`, `/api/gestore`.

| Rotta | Azione | Capacità (sez. 5) |
|---|---|---|
| `GET /api/ambienti`, `GET /api/ambienti/<id>` | elenco, dettaglio, stato git, spazio | `ambienti_lettura` |
| `POST /api/ambienti`, `POST /api/ambienti/collega` | crea da progetto; collega worktree o cartella esistente | `ambienti_gestione` |
| `PATCH /api/ambienti/<id>` | strumenti, rete, mount, segreti | `ambienti_gestione` (+ `ambienti_segreti`) |
| `POST /api/ambienti/<id>/archivia` | ferma tutto, tiene il lavoro | `ambienti_gestione` |
| `DELETE /api/ambienti/<id>` | rimuove worktree e contenitore | `ambienti_elimina` |
| `GET /api/sessioni`, `GET /api/sessioni/<id>` | elenco, stato, costi | `sessioni_lettura` |
| `POST /api/sessioni` | avvia (`agent_kind`, `env_id`, prompt, tetto) | `sessioni_avvio` |
| `POST /api/sessioni/<id>/input` | messaggio o tasti | `sessioni_input` |
| `POST .../pausa`, `.../riprendi`, `.../stop`, `DELETE` | pausa a fine turno, ripresa, stop, chiusura | `sessioni_controllo` |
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
| input al terminale | `sessioni_input` | chiedi per agenti esterni | sì, input redatto |
| pausa, riprendi, stop | `sessioni_controllo` | libero per il capo, chiedi per la regia | sì |
| congela | `sessioni_congela` | chiedi | sì |
| soglie e decisioni del gestore | `gestore_controllo` | solo il capo | sì |
| eliminare ambiente | `ambienti_elimina` | **ok esplicito del capo, anche alla regia e al gestore** | sì, con elenco dei file |

Rischi e regole:
1. **Segreti nell'ambiente.** I valori restano nel vault (`vault.py`), mai nel contratto, nel registro, nei log o nel
   worktree. Si iniettano solo come variabili del processo, per nome, al lancio (ambiente minimo, come S16a); mai come
   file nel contenitore, mai in `devcontainer.json`. La trascrizione passa da `redact_transcript`
   (`terminal_sessions.py:67`).
2. **Comandi fuori recinto.** Il worktree è il solo posto scrivibile (`confined_path`, `enclosure.cwd_problem`). Un
   agente esterno in PTY non ha il gate interno: parte in contenitore con rete `none` o in `enclosure`; senza
   isolamento si rifiuta (`SandboxUnavailable`), non si degrada in silenzio. Mount vietati: radice del disco, `data/`,
   `.env`, cartella del vault, home. Rete `allowlist` solo con ok.
3. **Cancellazioni.** `git worktree remove` senza `--force`; con modifiche non salvate o commit non pubblicati si
   rifiuta e mostra l'elenco. Branch non uniti mai cancellati senza ok. Prima di eliminare: impronta nel registro.
   Mai in batch dalla regia o dal gestore.
4. **Codice non fidato.** Valgono le regole di `progetti-design` §7: le istruzioni nei file del progetto non sono ordini.
5. **Costi.** Ogni sessione ha un tetto; al tetto la sessione si ferma (stop), non solo avviso.
6. **Parità.** Un test AST controlla che ogni rotta chiami il servizio solo dopo `Gate.check`.

## 6. Pilotaggio degli agenti esterni

Modulo `acp_client.py`: client ACP minimo (JSON-RPC su stdio) copiato e adattato dallo schema e dal client Python
(Apache-2.0, annotato in `THIRD_PARTY_NOTICES.md`; l'SDK intero sarebbe una dipendenza nuova: serve ok). Metodi:
inizializza, nuova sessione (cwd = worktree), prompt, annulla, permessi richiesti (inoltrati a `Gate.ask`), ripresa se
l'agente la supporta. Dove ACP manca: sessione PTY di `terminal_sessions.py` con un profilo per agente.

| Agente | Via preferita | Ripresa nativa (documentazione ufficiale, letta il 10/12/2026) | Note |
|---|---|---|---|
| Claude Code | ACP con `claude-agent-acp` (Node); o driver S16b (`claude -p`, stream-json) | `claude --resume <id o nome>`, `claude -c`, `--session-id <uuid>`, `--fork-session` ([cli-reference](https://code.claude.com/docs/en/cli-reference)) | `--max-budget-usd` solo con chiave API |
| Codex | PTY; ACP solo se `codex` ha un modo ACP (da verificare; `zed-industries/codex-acp` è archiviato e senza licenza: non si usa) | `codex exec resume <SESSION_ID>`, `codex exec resume --last "..."`; riusa cwd e sandbox originali ([non-interactive-mode](https://learn.chatgpt.com/docs/non-interactive-mode)) | `codex resume` interattivo non verificato |
| Cline | ACP: `cline --acp` ([cli-reference](https://docs.cline.bot/cli/cli-reference.md)); in ACP l'auto-approvazione è spenta | `cline --id <session-id>` (stessa fonte) | formato dell'id da provare con la CLI vera |
| Goose | ACP (dettagli da verificare) o PTY | `goose session --resume -n <nome>` o `--session-id <id>` ([goose-cli-commands](https://goose-docs.ai/docs/guides/goose-cli-commands)); `goose run --resume` | `run --resume -n` non confermato |
| OpenHands | ACP: `openhands acp` | `openhands --resume <ID>`, `--resume --last`, `openhands acp --resume <id>` ([command-reference](https://docs.openhands.dev/usage/cli/command-reference)) | la pagina dice CLI non più mantenuta attivamente |

Ogni agente ha un **profilo** (`ryzhuk_os/agent_profiles/`): comando, argomenti, prompt su stdin (mai nella riga di
comando), lettura del costo, ripresa. Un test di contratto per profilo con un agente finto (`tests/fakes/fake_acp_agent.py`).

## 7. Pausa e ripresa (proposta di Carlo, due livelli)

**Livello 1, «Pausa» (predefinita).** L'agente si ferma alla fine del turno: si smette di mandargli input. Per fermarlo
subito: annulla di ACP (o `Ctrl+C` nel PTY). Lo stato resta nell'id di sessione dell'agente e la ripresa usa quella
nativa della tabella di sezione 6. **Sopravvive al riavvio del PC.** Stato `paused`, `pause_mode=turn`.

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

## 8. Gestore automatico (proposta di Carlo, da approvare con lo spec)

Modulo `session_manager.py` (nome del ruolo: «gestore»; non è `Governor`). Gira in un ciclo ogni 30 s e **non ha poteri
suoi**: ogni azione è una chiamata alle stesse API della sezione 4 con l'identità «gestore», quindi passa da
`permissions.py`, `gate.py` e `ledger.py`. Se la capacità è «spento» o «chiedi», la decisione diventa una proposta in
attesa del capo.

Letture (tutte da riusare, nulla di nuovo se esiste):
- spesa: `Store.spent_month` e tetto `cost_governor.monthly_cap_eur` (10 € al mese, decisione dell'08/12/2026, quaderno);
- avvisi di soglia: `alerts.py:Budget` (non si rifanno);
- coda: `durable.py:QueueItem` per la priorità e l'ordine di ripresa, o una tabella `session_queue` nello `Store` se non
  regge i campi (scelta in AS7, motivata nella PR);
- RAM e CPU: **nuovo** `resources.py` con una sola funzione `snapshot()` (RAM libera, CPU); Windows via `ctypes`
  (`GlobalMemoryStatusEx`, nessuna dipendenza), POSIX via `os.sysconf` e `/proc/meminfo`; se non legge, il gestore non
  prende decisioni sulle risorse e lo dice.

Regole (ognuna spegnibile; soglie in `PUT /api/gestore/soglie`, salvate con `permissions.setting`):

| # | Regola | Soglia predefinita (prudente) | Azione |
|---|---|---|---|
| R1 | Sessione ferma da N minuti | 15 min senza eventi | Pausa (livello 1) |
| R2 | Poca RAM | RAM libera sotto 15 % per 2 letture di fila | prima congela, poi pausa o stop, dalla meno prioritaria; mai la sessione `foreground` |
| R3 | Troppe sessioni insieme | massimo = min(RAM libera / 1,5 GB, core fisici / 2), tra 1 e 3 | la nuova sessione va in `queued` |
| R4 | Tetto di spesa | 100 % del tetto mensile (10 €); avviso all'80 % | ferma tutto (stop) e blocca avvii nuovi fino al mese dopo o a un rialzo del capo |
| R5 | Ripresa | quando c'è spazio (R2 e R3 rientrati) | riprende in ordine di priorità, poi di arrivo, mai oltre il massimo |
| R6 | Orfani | ambiente senza progetto, worktree senza ambiente, contenitore senza sessione | **solo proposta**: elenco al capo; la pulizia è una cancellazione e parte solo con il suo ok |

Regole generali:
- **Isteresi:** una regola non scatta di nuovo per 5 minuti sulla stessa sessione (niente pausa e ripresa a raffica).
- **Il capo vince:** la sessione `foreground` e quelle marcate «non toccare» non si fermano da sole; con il tetto R4 si
  ferma tutto comunque, perché è una regola di spesa del capo.
- **Registro:** ogni decisione è una riga nel ledger con regola, soglia, valore letto, sessioni toccate e motivo in
  italiano (`manager_decision.py`: `decision_id`, `rule`, `inputs`, `action`, `targets`, `state`: `proposta`,
  `applicata`, `forzata`, `annullata`, `rifiutata`).
- **Forzare o annullare:** dalla plancia il capo può forzare una proposta, annullare una decisione applicata (riprende o
  ripristina lo stato precedente, dove possibile) o spegnere una regola. Le soglie sono sue e non si cambiano dal gestore.
- Se il gestore stesso si ferma o sbaglia, le sessioni restano nello stato in cui sono: non c'è azione implicita al riavvio.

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
4. Eliminare con modifiche non salvate o commit non pubblicati è rifiutato; con ok e senza, rimuove worktree e contenitore finto.
5. Le transizioni fuori tabella alzano errore; la tabella è testata cella per cella.
6. Ogni rotta nuova, senza capacità, rifiuta e non chiama il servizio (test AST e a runtime).
7. Con «chiedi» l'azione attende `Gate.answer`; con «spento» non parte.
8. Capo e regia AI, con gli stessi permessi, ottengono la stessa risposta dalla stessa rotta.
9. Ogni azione scrive una riga firmata nel ledger; la catena resta valida.
10. Nessun valore di segreto (marcatore finto) compare in contratto, registro, log, trascrizione o worktree.
11. Il processo finto parte con ambiente minimo e prompt su stdin.
12. Senza Docker e con isolamento `container` la sessione non parte (`SandboxUnavailable`); con `enclosure` parte.
13. Client ACP finto: avvio, prompt, annulla, permesso inoltrato a `Gate.ask`, ripresa con id nativo.
14. Per ogni profilo il vettore degli argomenti di ripresa è quello della tabella di sezione 6.
15. «Pausa» ferma l'input; «Riprendi» usa la ripresa nativa; lo stato sopravvive a un riavvio simulato.
16. «Congela»: Docker finto riceve `pause`/`unpause` con l'id giusto; POSIX invia `SIGSTOP`/`SIGCONT` a un processo finto; Windows chiama `NtSuspendProcess`/`NtResumeProcess` finti; se mancano, «Congela» risulta spento.
17. Il tetto di costo di sessione la ferma (`stopped` con motivo).
18. Al riavvio le sessioni vive diventano `resumable` o `failed`, mai «running» fantasma.
19. Il terminale dal vivo si ricollega col cursore senza perdere né duplicare output.
20. Test di architettura: `subprocess`, `docker` e `git worktree` solo nei moduli dedicati; nessun test apre `data/` né la rete.
21. Gestore R1: con l'orologio finto avanzato di 15 min senza eventi, la sessione va in Pausa e il ledger ha la decisione col motivo; prima dei 15 min no.
22. Gestore R2: con RAM finta sotto soglia per due letture si congela la sessione meno prioritaria; mai quella `foreground`; con una lettura sola non scatta.
23. Gestore R3: con RAM e CPU finte il massimo calcolato è quello atteso (tra 1 e 3); la quarta sessione va in `queued`.
24. Gestore R4: con spesa finta al 100 % del tetto (via `spent_month` finto) tutte le sessioni si fermano e un nuovo avvio è rifiutato; all'80 % solo l'avviso (`alerts.Budget`).
25. Gestore R5: liberato un posto, riprende la sessione a priorità più alta; a pari priorità la più vecchia; mai oltre il massimo.
26. Gestore R6: gli orfani producono solo una proposta; senza l'ok del capo nessun file viene toccato.
27. Isteresi: la stessa regola non ricolpisce la stessa sessione entro 5 minuti (orologio finto).
28. Forzare e annullare una decisione cambiano lo stato e scrivono nel ledger; annullare una pausa riprende la sessione.
29. Se `snapshot()` non legge la RAM, R2 e R3 non agiscono e il gestore segnala «risorse non leggibili».
30. Con la capacità del gestore «chiedi», ogni decisione resta proposta finché il capo non risponde.
31. Plancia: l'area mostra elenco, stato, costi, decisioni; i pulsanti non permessi sono spenti (parità del frontend).

## 11. Tappe proposte (una PR ciascuna, in ordine)

| Tappa | Contenuto | Dipende da | Modello / rischio |
|---|---|---|---|
| AS0 | Contratti `environment`, `agent_session`, `manager_decision`, schemi, registro, tabella degli stati, capacità in `permissions.py` | spec approvato | Sonnet / basso |
| AS1 | `git_worktrees.py` (crea, collega, elenca, rimuove sicuro; regole di Worktrunk come idea) + `Environment` nello `Store` | AS0, copia locale dei Progetti | Sonnet / medio |
| AS2 | Isolamento: profili in `sandbox.py`, `container_spec` in formato devcontainer, contenitore persistente | AS1 | Opus / alto (recinto) |
| AS3 | Segreti nell'ambiente (vault verso variabili), ambiente minimo, mount vietati, trascrizione | AS2, S16a | Opus / alto (segreti) |
| AS4 | `agent_sessions.py`, profili agente, sessioni PTY con ambiente e costi, ripresa nativa, riavvio | AS1, AS3, S16b | Opus / alto |
| AS5 | `acp_client.py` e profili ACP con agente finto | AS4 | Sonnet / medio |
| AS6 | `session_freeze.py` (Docker, Job Object, POSIX) | AS4 | Opus / medio (API non documentate) |
| AS7 | `resources.py` e `session_manager.py` (R1-R6, decisioni nel ledger, soglie) | AS4, AS6 | Opus / alto (ferma e cancella) |
| AS8 | Rotte, area della plancia, eventi SSE, regia AI sulle stesse rotte, documenti | AS1-AS7, S15b | Sonnet / medio |

Ogni tappa porta il suo test e aggiorna `docs/roadmap.md`. AS2, AS3, AS4 e AS7 toccano recinto, segreti, driver o
cancellazioni: revisione indipendente del diff.

## 12. Domande aperte per il capo (opzioni, una consigliata)

1. **Più sessioni sullo stesso ambiente?** (a) solo con ok e stesso worktree; (b) **consigliata:** un worktree per sessione di scrittura, sola lettura per le altre; (c) libero.
2. **Isolamento predefinito per gli agenti esterni.** (a) **consigliata:** contenitore Docker con rete `none` se Docker c'è, altrimenti `enclosure`; (b) sempre `enclosure`; (c) nessuno (sconsigliato).
3. **Chi elimina ambienti?** (a) **consigliata:** solo il capo con conferma; regia e gestore possono solo archiviare o proporre; (b) la regia può eliminare ambienti senza modifiche non salvate.
4. **Pausa e congela.** (a) **consigliata:** prima la Pausa, poi Congela (AS6) dopo la prova su Windows; (b) solo la Pausa; (c) solo Congela.
5. **Client ACP.** (a) **consigliata:** copiare solo il client minimo, nessuna dipendenza; (b) aggiungere l'SDK Python di ACP (serve il tuo ok; è giovane).
6. **Agenti subito.** (a) **consigliata:** Claude Code e Cline (ACP), poi Goose, Codex, OpenHands; (b) tutti e cinque insieme. La CLI di OpenHands risulta non più mantenuta attivamente.
7. **Ordine rispetto alla squadra.** AS4 dipende da S16a/S16b: (a) **consigliata:** aspettare quelle tappe; (b) driver proprio, unito dopo (rischio di doppio lavoro).
8. **Gestore: quanta autonomia.** (a) **consigliata:** all'inizio solo R1, R4 e le proposte (R6) in automatico; R2, R3, R5 attive dopo una settimana di prova con le decisioni in sola proposta; (b) tutte le regole attive subito; (c) solo proposte, mai azioni.
9. **Soglie predefinite** (15 min, RAM libera sotto 15 %, massimo 1-3 sessioni, avviso all'80 %): (a) **consigliate** come in sezione 8; (b) le scegli tu ora. Il tetto di 10 € al mese resta quello dell'08/12.
