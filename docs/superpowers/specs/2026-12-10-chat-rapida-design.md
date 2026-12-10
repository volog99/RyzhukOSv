# Chat rapida — spec di design (10/12/2026)

Stato: **da approvare**. Le quattro scelte del capo (sezione 1) sono prese; le decisioni del 10/12/2026 sono nella sezione 12 e non resta nessuna domanda aperta. Fase 3 del flusso (solo documenti, niente codice).

## 1. Scopo e scelte del capo

Richiesta del capo (10/12/2026): «una chat che si apre in una finestra popup piccola, dove seleziono il modello disponibile dai provider collegati o modelli locali… separata da tutti e tutto come se fosse un assistente temporaneo… deve avere accesso a memoria e funzionalità complete di RyzhukOS».

| Scelta | Decisione del capo (10/12/2026) |
|---|---|
| Q1 | **Riquadro flottante dentro la plancia**, aperto da una scorciatoia da tastiera. Zero dipendenze: niente finestra del sistema, niente app a parte. |
| Q2 | **Legge tutto** (memoria, quaderno, progetti, stato degli agenti) e **agisce solo dopo l'ok del capo** (`gate.py`). In più deve poter **leggere le sessioni** e vedere cosa fanno gli agenti **senza che gli agenti si fermino, se ne accorgano o ci parlino**: sola lettura passiva (sezione 5). Serve un test che lo dimostri (criteri 8-12). |
| Q3 | **Alla chiusura la chat si salva** in un archivio suo, separato (gli agenti non lo vedono). Il capo consulta le chat intere da una lista con data e ora di inizio e fine, modello usato, costo, numero di messaggi, titolo. Il pulsante «salva nel quaderno o in memoria» resta. |
| Q4 | La spesa **rientra nel tetto API comune di 10 €/mese**, con un **contatore suo** visibile nel riquadro. |

«Separata da tutti e tutto» si traduce così: una conversazione che non è un thread di un agente, non finisce nel suo `Store.messages`, non compare nelle stanze, non entra nella cronologia che gli agenti cercano. Si capisce subito che cosa è **separato** (la conversazione e il suo archivio) e che cosa è **condiviso** (il tetto di spesa, il vault delle chiavi, il gate, il registro firmato).

Prodotti simili (si imita il disegno, non si copia il codice): la **chat temporanea di ChatGPT** (conversazione che non entra nella memoria del prodotto), **Open WebUI** (selettore unico di modelli remoti e locali Ollama, chat salvate con titolo), **Raycast Quick AI** (si apre con una scorciatoia, piccola, scelta del modello, risposta subito). Differenza nostra: accesso a memoria e funzioni con permessi, gate, registro e tetto di spesa comuni.

Valore (uso personale): alto e costo basso, perché quasi tutto esiste già (sezione 2); il lavoro nuovo è il riquadro, l'archivio e la lettura passiva. Fuori scopo: finestra nativa del sistema, uso da telefono, condivisione delle chat, voce.

## 2. Cosa esiste già e cosa manca

Tutti i riferimenti verificati su `main` il 10/12/2026.

| Pezzo | Dove | Fa | Manca |
|---|---|---|---|
| Menu dei modelli dai provider collegati | `providers.py:models_menu` (`:1302`), da `store.credentials()`, `CATALOG` (`:59`), prezzi da `pricing.rates`, Elo da `store.ratings` | righe di testo, una per provider con chiave; in coda i modelli Ollama installati (`installed_models`, `:1223`) | è testo per il router, non una lista strutturata: serve una funzione gemella che restituisca `{provider, model, locale, prezzo}` dalle stesse fonti (non si duplica il catalogo) |
| Modelli locali | `providers.installed_models` (`:1223`) e `installed_models_detailed` (`:1228`, da `/api/tags`); profili in `local_model_profile.py:list_profiles` (`:242`), parametri in `resolve_request_params` (`:523`) | elenco dei modelli Ollama presenti e limiti per profilo | niente: si riusano così com'è |
| Invio a un modello | `providers.run` (`:1183`): `egress.outbound` su `system` e messaggi con destinazione `provider <nome>`; `ProviderExecutor` (`provider_executor.py:67`) per un turno limitato con la porta dei costi | una risposta in streaming con filtro d'uscita | la chat chiama `providers.run` con un agente sintetico, non crea un agente vero |
| Porta dei costi | `cost_governor.guard` (`:392`), `_decide` (`:412`, tetto mensile in euro, `monthly_cap_eur` `:217`, cambio `usd_per_eur` `:229`), `settle` (`:511`), `CostDenied` (`:571`), `Metered` (`:597`); registro `ledger.py:write_cost` (`:184`) e `spent_since` (`:214`); `store.py:spent_month` (`:1092`, in dollari) | prenota, applica il tetto di 10 €, scrive la voce firmata | un modo di sommare **solo le voci della chat** (il contatore suo, sezione 7) |
| Permessi e gate | `permissions.py:Capability` (`:33`), `assistant_agent` (`:761`, agente sintetico con livelli effettivi), `assistant_levels` (`:787`); `gate.py:Gate.allows` (`:112`), `check` (`:115`), `ask` (`:162`), `answer` (`:191`), `paused` (`:79`) | ogni azione chiede il permesso; «chiedi» aspetta il capo | un agente sintetico `ryzhuk-quick-chat` e le sue capacità (sezione 6) |
| Strumenti verso fuori | `mcp_server.py:tools_list` (`:92`), `call_tool` (`:164`), `dispatch` (`:219`): `elenca_agenti`, `elenca_stanze`, `invia_a_agente`, `scrivi_in_stanza`, ricerca delle conversazioni | catalogo di soli 5 strumenti (`mcp_server.py:41-75`) | il catalogo della chat è un **elenco chiuso** (sezione 6): gli strumenti di sola lettura di `mcp_server` si riusano; `cerca_conversazioni` **no** (passa da `store.search_messages` e da `Store._lock`): la ricerca si rifà in `quick_chat_readers` sulla connessione `mode=ro`; quelli che scrivono passano da `Gate.ask` (Q2) |
| Memoria condivisa | `hierarchical_memory.py:HierarchicalMemory` (`:119`): `recall` (`:456`), `search` (`:485`), `remember` (`:222`), permessi di livello `can_read`/`can_write` (`:56`, `:68`) | lettura e scrittura per livello e ambito; **`recall` scrive**: `purge_expired()` e poi `UPDATE shared_memory SET last_used_at` sotto `self._lock` (`:467-480`), che è `Store._lock` (`store.py:678`) | per la chat: **non si usano `recall`/`search`**; lettura con `SELECT` sulla connessione `mode=ro`, filtrata dalla funzione pura `can_read` (`:56`); `remember` solo dopo l'ok |
| Contesto per agenti | `context_broker.py:ContextBroker` (`:72`) con `SemanticContextCache` (`context_cache.py:25`) e bus messaggi | fette di contesto per gli agenti | **non si usa per la chat**: `request` scrive nella cache e sul bus, cioè tocca lo stato degli agenti (sezione 5) |
| Cronologia | `store.py:messages` (`:1808`, SELECT per thread), `search_messages` (`:3177`) | lettura dei thread degli agenti | la lettura passiva avviene su una connessione a sola lettura (sezione 5), non da `Store._rows` (`:788`, che prende il lock condiviso `self._lock`) |
| Terminali degli agenti | `terminal_sessions.py:TerminalSession.attach` (`:142`), `reconnect_cursor` (`:170`), `TerminalSessionManager.list_sessions` (`:250`) | trascrizione redatta, ascoltatori multipli | `attach` **registra un ascoltatore** e prende il lock della sessione: non è passivo. Serve `peek` senza ascoltatore (sezione 5) |
| Archivio e ritorno | `docs/idee/quaderno.md` (il quaderno), `HierarchicalMemory.remember` | dove finisce «salva» | pulsante e azione con ok (sezione 8) |
| Plancia | `web/index.html`: menu `#menuVoci` (`:1296`), `renderMenu` (`:7816`), tastiera già gestita (`:1242`), flusso eventi `server.py:_events` (`:6111`) | pagine, scorciatoie, eventi dal vivo | il riquadro flottante e la scorciatoia |
| Chi è il capo | `server.py:is_admin` (`:366`) | solo l'amministratore usa le rotte della chat | niente |

Non si duplicano: il catalogo dei modelli, il filtro d'uscita, la porta dei costi, il gate, il registro.

## 3. Modello dei dati

Contratti: `ryzhuk_os/contracts/quick_chat.py`; schema `schemas/contracts/quick-chat.schema.json` (formato come gli altri file di `schemas/contracts/`); test in `tests/contracts/` (andata e ritorno, esempio valido e non validi contro lo schema); registro in `.cline/memory/contract-registry.md` e `scripts/verify_contract_registry.py`.

**QuickChat**: `schema_version`, `chat_id`, `title`, `provider`, `model`, `local` (bool), `started_at`, `ended_at` (vuoto finché aperta), `messages` (lista di `QuickChatMessage`), `message_count`, `cost_eur`, `cost_source` (`dichiarato` / `listino` / `locale`), `tokens_in`, `tokens_out`, `saved_to` (`quaderno`, `memoria`, vuoto), `state` (`aperta`, `chiusa`, `interrotta`).

**QuickChatMessage**: `role` (`user`, `assistant`, `tool`, `system`), `text` (già redatto), `at`, `tool` (nome, per `tool`), `approval` (`richiesta`, `data`, `negata`, vuoto), `cost_eur`.

**Archivio separato.** File SQLite proprio, `data/chat_rapida.db` (stessa cartella dati, **fuori** dal `Store` principale), tabelle `chats` e `chat_messages`, aperto solo dal modulo `quick_chat_store.py`. Il `Store` principale non ha una tabella per le chat: `messages`, `search_messages`, lo strumento `cerca_conversazioni` di `mcp_server.py` e le viste degli agenti non possono quindi vederle. **Limite dichiarato:** un agente con accesso ai file di `data/` potrebbe leggere il file; per gli agenti esterni `data/` è già escluso dai mount e dal worktree (spec ambienti-sessioni, sezione 5.1 punto 2), per gli interni vale `egress.py` (percorsi sensibili). Il test dell'AST (criterio 12) controlla che nessun modulo degli agenti importi `quick_chat_store`.

Stati: `aperta -> chiusa` (chiusura normale o pulsante), `aperta -> interrotta` (arresto del processo: al riavvio le chat `aperta` diventano `interrotta` e restano consultabili con i messaggi scritti fin lì; ogni messaggio si scrive nell'archivio appena arriva, non alla chiusura). Passaggi fuori tabella alzano errore.

Il testo si salva **redatto** (`guardrails.redact`, e `egress.outbound` solo per quello che esce): mai il valore di un segreto nell'archivio.

## 4. API e rotte

Modulo `quick_chat.py` (servizio) e rotte sottili in `server.py`, tutte solo del capo (`is_admin`, `server.py:366`). Prefisso `/api/chat-rapida`.

| Rotta | Azione |
|---|---|
| `GET /api/chat-rapida/modelli` | elenco strutturato: provider con chiave collegata e modelli locali; per ogni voce prezzo, locale sì/no, disponibile sì/no (es. Ollama spento) |
| `POST /api/chat-rapida` | apre una chat (`model`, `provider`); restituisce `chat_id` |
| `POST /api/chat-rapida/<id>/messaggio` | manda un messaggio; la risposta arriva a pezzi sul flusso eventi |
| `POST /api/chat-rapida/<id>/approva` | il capo approva o nega un'azione in attesa (`Gate.answer`, `gate.py:191`) |
| `POST /api/chat-rapida/<id>/chiudi` | chiude e salva (la chiusura dell'ultimo messaggio incompleto si segna) |
| `POST /api/chat-rapida/<id>/salva` | «salva nel quaderno o in memoria» (`dove`, `testo`), con ok (sezione 8) |
| `GET /api/chat-rapida` | lista: titolo, inizio, fine, modello, costo, numero messaggi, stato; filtri per data e modello |
| `GET /api/chat-rapida/<id>` | la chat intera |
| `DELETE /api/chat-rapida/<id>` | cancella una chat salvata (solo il capo, con conferma) |
| `GET /api/chat-rapida/spesa` | contatore della chat: oggi, mese, quota del tetto comune (sezione 7) |

Eventi dal vivo sul flusso esistente (`server.py:_events`, `:6111`): `quickchat.chunk`, `quickchat.approval`, `quickchat.cost`. **Attenzione:** `server.publish` (`server.py:263`) manda a **tutti** gli abbonati di `/events`, che controlla solo l'host locale e il `TOKEN` (`server.py:5781-5788`), non `is_admin`. Perciò gli eventi della chat **non portano testo**: portano solo `{chat_id, seq}` (e per l'approvazione l'id della richiesta); il testo si prende con `GET /api/chat-rapida/<id>?dopo=seq` (solo admin). Per `approvalNeeded` di `Gate.ask` serve un'estensione di `gate.py` (sezione 6): `Gate.ask` pubblica oggi `{"kind": "approvalNeeded", "request": request.as_dict()}` con il `detail` completo (`gate.py:46-56`, `:166`) su `self.publish`, cioè a tutti gli abbonati. Si **estende** il gate (non si aggira): un parametro nuovo `public_detail` fa pubblicare sul flusso solo il minimo (tipo di azione, `chat_id`, riferimento); il dettaglio completo resta in `pending` e si legge solo con un `GET` admin. Errori in italiano con codice stabile. Idempotenza: `POST .../messaggio` accetta `request_id`.

**Titolo:** si ricava dal primo messaggio dell'utente (primi 60 caratteri, già redatti), senza chiamare un modello; il capo può rinominarlo dalla lista. Nessuna chiamata supplementare e quindi nessuna spesa nascosta.

## 5. Sola lettura passiva delle sessioni e degli agenti (scelta Q2)

Il capo vuole vedere cosa fanno gli agenti **senza** che si fermino, se ne accorgano o ci parlino. Definizione:

> Lettura passiva = nessun messaggio, nessun lock condiviso, nessuna scrittura nei file o nello stato degli agenti, nessun effetto sulla loro cache o sui loro turni.

Modulo `quick_chat_readers.py`, con le sole funzioni di lettura che la chat può usare per gli agenti. Regole di costruzione, ognuna con un controllo nel test:

1. **Archivio dati dell'applicazione: connessione propria a sola lettura.** `Store` apre il database in WAL (`store.py:664`, `:671`) e ogni lettura di `Store._rows` prende `self._lock` (`:788`), lo stesso lock che serve alle scritture degli agenti: una lettura lunga della chat potrebbe far attendere un agente. Il lettore apre quindi **un'altra connessione** `sqlite3.connect("file:<db>?mode=ro", uri=True)` con `PRAGMA query_only=ON`: in WAL i lettori non bloccano lo scrittore e non scrivono. Ammesse solo `SELECT` (i messaggi dei thread, `agents`, `todos`, `tasks`, `cost_ledger`, `shared_memory`, la ricerca nelle conversazioni). Ogni lettura è **una transazione breve** (nessun cursore lasciato aperto, `LIMIT` sulle righe): un lettore lungo in WAL terrebbe una snapshot e bloccherebbe il checkpoint. Se il file non si apre in sola lettura, la funzione dice «non leggibile» e **non** ripiega su `Store`.
2. **Terminali: `peek` senza ascoltatore.** `TerminalSession.attach` aggiunge un ascoltatore (`terminal_sessions.py:142`) e prende il lock della sessione: non si usa. Si aggiunge un metodo `peek(cursor)` che **legge soltanto** la trascrizione già redatta e il cursore, senza registrare nulla, senza lock e senza toccare `_subscribers`. Per avere un cursore coerente la sessione pubblica una **tupla immutabile `(dropped, transcript)` in un solo attributo**, assegnato dallo scrittore; `peek` legge quell'attributo (un solo accesso) e, se incrocia un taglio, restituisce il testo disponibile e il cursore nuovo. L'elenco viene da `list_sessions` (`:250`), esteso con un `snapshot_unlocked` che fa `list(self._sessions.items())` dentro un `try` (se il dizionario cambia durante la lettura, `RuntimeError`: si riprova una volta e poi si dice «elenco non disponibile»). **Decisione del capo (10/12/2026):** se `peek` senza lock non risulta sicuro alla prova, la chat ripiega **solo** sul database in sola lettura e sulle trascrizioni salvate, mai dal processo vivo.
3. **Niente bus, niente broker, niente cache.** La chat non chiama `ContextBroker.request` (scrive nella `SemanticContextCache` e pubblica sul bus: `context_broker.py:72`, `context_cache.py:25`), né `Hub.say_to_agent*`, né `invia_a_agente`/`scrivi_in_stanza` come lettura. Un nome di funzione di scrittura nel modulo dei lettori fa fallire il test AST.
4. **Memoria e quaderno: solo lettura, senza `recall`.** `HierarchicalMemory.recall` e `search` (`hierarchical_memory.py:456`, `:485`) **sono vietati** in `quick_chat_readers`: `recall` chiama `purge_expired()` e aggiorna `last_used_at` sotto `Store._lock`. La memoria si legge con `SELECT` su `shared_memory` dalla connessione `mode=ro`, con `AND (expires_at IS NULL OR expires_at > ?)` (la stessa condizione con cui `purge_expired`, `hierarchical_memory.py:546-550`, cancella i ricordi scaduti; qui **non** si cancella nulla), filtrando le righe con la funzione pura `can_read` (`:56`) e un attore sintetico a sola lettura; il quaderno è un file letto da disco; i progetti dalla stessa connessione. Nessun «segna come letto»: `last_used_at` non cambia.
5. **Il capo vede quello che vedrebbe: ma redatto.** Quello che la chat legge passa da `guardrails.redact` prima di entrare nel contesto del modello e poi da `egress.outbound` verso il provider scelto (come ogni uscita, `providers.py:1183`). **Limite dichiarato:** ciò che la chat legge degli agenti e delle memorie va al provider scelto per rispondere; con un modello locale resta sul computer. Per decisione del capo (sezione 12, punto 4) la chat legge sempre tutto, anche con un modello remoto, senza chiedere a ogni fonte. Il riquadro mostra «questa chat ha letto: …» con l'elenco delle fonti.
6. **Nessun effetto sulle loro chiamate al modello.** La chat usa una sua richiesta con il proprio `agent` sintetico: non condivide con gli agenti il contesto di conversazione né la cache di prompt del provider, e non è mai inserita nei loro messaggi.

**Il test che lo dimostra** (criteri 8-12, tutto offline, database temporaneo, agente finto «in turno»):
- impronta del file del database e delle righe di `messages`, `agents`, `tasks` e di `shared_memory` (compreso `last_used_at`) prima e dopo una lettura completa della chat: **identiche**;
- traccia delle istruzioni SQL della connessione del lettore (`set_trace_callback`): solo `SELECT` e `PRAGMA query_only`; zero `INSERT/UPDATE/DELETE`;
- spie su `Store._lock`, `Ledger.write`, `Gate.check`/`ask`, `Hub.say_to_agent`, `AgentMessageBus.publish`, `SemanticContextCache.put`, `store.note_action`, `permissions.state`, `HierarchicalMemory.recall`/`search`/`purge_expired`: **zero chiamate** durante la lettura. Il controllo `chat_lettura` si fa **una volta all'apertura della chat**, fuori dalla finestra spiata; l'evento «cosa si è letto» si scrive in `chat_rapida.db`, non nel registro (sezione 6);
- terminale finto con un ascoltatore: lunghezza di `_subscribers` e contenuto di `transcript` invariati dopo `peek`; la coda dell'ascoltatore dell'agente non riceve nulla in più;
- un agente finto che sta eseguendo un turno (thread con un cancello) prosegue e termina con gli stessi messaggi con e senza lettura concorrente della chat, anche con la chat che legge in un ciclo stretto; la passività si prova con spie e conteggi e con `wal_checkpoint(PASSIVE)` che dopo la lettura ritorna `busy=0` e `log == checkpointed` (così non resta nessuna snapshot aperta), **non** con il cronometro;
- test AST: `quick_chat_readers.py` non importa né chiama `Hub`, `Gate.ask`, `add_message`, `set_setting`, `note_action`, `ContextBroker.request`, `attach`, `write`, `recall`, `search`, `purge_expired`, e nessun modulo degli agenti importa `quick_chat_readers` o `quick_chat_store`.

## 6. Permessi, gate, registro e rischi

**Chi è la chat per il sistema.** Un agente sintetico `ryzhuk-quick-chat` dalla funzione `permissions.quick_chat_agent(store)` (nuova), con la stessa logica di `assistant_agent` (`permissions.py:761`): livello effettivo = min(memorizzato, generale di oggi); la chat non è mai più permissiva del generale. Il capo vede e cambia i livelli nel pannello dei permessi.

**Letture** (memoria, quaderno, progetti, stato degli agenti, sessioni): capacità nuova `chat_lettura` (gruppo «Chat rapida», `default=ON` perché è lettura passiva e redatta; spegnibile dal capo). Il controllo di `chat_lettura` (`permissions.state` legge `store.setting`, cioè `Store._lock`, `permissions.py:706`) si fa **una sola volta all'apertura della chat**, fuori dalla finestra della lettura passiva. Le letture **non** si scrivono nel registro firmato (`store.note_action` scrive `audit` sotto `Store._lock` e chiama `Ledger.write`, `store.py:1014-1052`): l'evento «cosa si è letto» (fonte, ora, non il contenuto) va nella tabella `chat_sources` di `chat_rapida.db`, e il riquadro mostra da lì l'elenco delle fonti.

**Azioni** (qualsiasi cosa che scrive, invia, avvia, cambia): ogni azione passa da **`Gate.ask`**, anche se la capacità fosse a «libero» (decisione Q2: agisce solo dopo l'ok del capo), **ma prima `Gate.allows`**: con la capacità **spenta (OFF)** l'azione è un rifiuto con `note_action` «rifiutato», senza chiedere nulla (il capo non può approvare dal riquadro quello che il pannello ha spento: sarebbe un aggiramento di `Gate.check`, `gate.py:144-151`); con ASK o ON si va a `Gate.ask`. La chiamata è `Gate.ask(agent, key, detail, alert_detail="chat rapida: un'azione aspetta il tuo ok", public_detail="chat rapida: azione <tipo> chat <chat_id> rif <riferimento>")`; `public_detail` è **nuovo** (estensione di `gate.py`, QC4: `Request` lo conserva accanto a `detail`, `Request.as_dict(public=True)` lo usa al posto di `detail` e `Gate.ask` pubblica quella forma; `pending` tiene il `detail` completo; **`Gate.waiting(public=False)`** (`gate.py:200-202`, oggi `r.as_dict()` con il `detail` completo) prende un parametro `public`: con `public=True` usa `as_dict(public=True)`, dove `detail = self.public_detail if self.public_detail is not None else self.detail` (una richiesta normale di un agente, senza `public_detail`, mostra il `detail` di oggi: il comportamento non cambia; una richiesta della chat mostra solo `public_detail`; l'admin vede sempre il dettaglio completo, perché per lui si chiama `public=False`). Lo si chiama con `public=True` su tutti i percorsi che mostrano le attese a chi non è admin: `snapshot(public: bool)` (`server.py:429`) passa `public` a `HUB.gate.waiting(public=...)` (`server.py:448`); `_events` (`server.py:6122`) chiama `snapshot(public=True)`, perché `/events` non controlla `is_admin`; `_state` (`server.py:562`) chiama `snapshot(public=not is_admin())`; `GET /api/panel` (`server.py:1952`) usa `public=not is_admin()`. Il chip della plancia (`web/index.html:2293`) usa solo `agentName` e `label`, quindi non cambia; il dettaglio esatto per l'admin passa da `GET /api/panel` e dalla rotta admin della chat; `Gate.check` lo inoltra come già fa con `alert_detail`, ma **solo se non è `None`** (come oggi `alert_detail`, `gate.py:153-156`: i finti di `tests/test_recinto.py:305` e `tests/test_pg0b_gate_sso.py:40` hanno `ask(_agent, key, detail[, alert_detail])` e non accettano un argomento in più); senza il parametro il comportamento resta identico, e un test sul gate lo prova). `alert_detail`: esiste già (`gate.py:162`) e impedisce che `detail[:120]`, con argomenti e testo da salvare, esca verso webhook, ntfy, Pushover e posta (`alerts.notify`, `gate.py:162-175`). Nel riquadro compare una richiesta con il dettaglio esatto (strumento, argomenti redatti), letto con `GET /api/chat-rapida/<id>/approvazioni/<richiesta>` (solo admin), non dal flusso; il capo risponde con `POST .../approva` che chiama `Gate.answer`. Senza risposta entro `attesa_approvazione` (120 s di base) vale no. L'agente sintetico **non ha mai** capacità a «libero» per le azioni: il controllo sta nel servizio, non nel livello, quindi un livello cambiato per errore non toglie la richiesta. Ogni azione, approvata o negata, scrive una riga firmata nel registro (`ledger.py`). **Registro `audit`: solo il riassunto pubblico.** Ogni `note_action` di un'azione della chat (rifiutato, approvato, negato) scrive come `detail` soltanto un riassunto pubblico (strumento, esito, id della richiesta di approvazione), mai prompt, argomenti o risultati; la chat non usa `Gate.check` con il `detail` completo ma chiama `note_action` lei stessa con quel riassunto. Il dettaglio completo resta solo nella conversazione salvata in `chat_rapida.db`, leggibile con la rotta admin. **Chiusura della falla esistente:** `GET /api/audit` (`server.py:3690`) e la lista `audit` di `GET /api/panel` (`server.py:1953`) non controllano `is_admin` e restituiscono `detail` e `why` (`store.py:1080`); la spec prescrive che a chi non è admin restituiscano righe senza `detail` e senza `why` (solo `at`, `agentName`, `kind`, `outcome`); l'admin le vede complete.

| Azione | Capacità | Ok del capo | Registro |
|---|---|---|---|
| leggere memoria, quaderno, progetti | `chat_lettura` (controllata all'apertura) | no (è lettura) | `chat_sources` (non il registro) |
| leggere sessioni e stato degli agenti | `chat_lettura` (controllata all'apertura) | no, ma **solo** via `quick_chat_readers` (sezione 5) | `chat_sources` (non il registro) |
| scrivere in memoria o nel quaderno | `chat_scrittura` | sì, sempre | sì |
| ogni strumento **dell'elenco chiuso** della chat che scrive o invia (`invia_a_agente`, `scrivi_in_stanza`, scrittura in memoria e quaderno) | la capacità propria dello strumento | sì (OFF = rifiuto, ASK/ON = `Gate.ask`) | sì |

**Elenco chiuso degli strumenti della chat:** `elenca_agenti`, `elenca_stanze`, lettura di memoria, quaderno, progetti, stato e sessioni (via `quick_chat_readers`), ricerca nelle conversazioni (via `quick_chat_readers`), `invia_a_agente`, `scrivi_in_stanza`, `scrivi in memoria`, `scrivi nel quaderno`. Avviare, mettere in pausa o fermare sessioni, comandi di shell, terminali e desktop **non** sono nel catalogo di `mcp_server` (`:41-75`) e **non** sono in questa spec: tappa successiva, dopo la spec ambienti-sessioni.

Con il freno generale tirato (`Gate.paused`, `gate.py:79`) la chat può rispondere ma ogni azione è rifiutata subito.

### 6.1 Dati, percorsi e controlli (privacy)

| Dato | Percorso nel codice | Controllo | Criterio |
|---|---|---|---|
| Messaggi del capo e contesto letto → provider | `providers.run` (`:1183`) → `egress.outbound` (`egress.py:559`) con destinazione `provider <nome>` | filtro d'uscita già in `run`; un test lo conferma per la chat | 15 |
| Risposte e messaggi nell'archivio | `quick_chat_store.py` (nuovo, verificato in QC0) | si salva solo il redatto (`guardrails.redact`) | 16 |
| Letture degli agenti e delle memorie → contesto del modello | `quick_chat_readers.py` (nuovo, verificato in QC3) → `guardrails.redact` → `egress.outbound` | **limite dichiarato** (sezione 5, punto 5): con un modello remoto esce redatto verso il provider; con un modello locale resta sul computer | 11, 15 |
| Dettaglio di un'azione → avvisi esterni | `Gate.ask` → `alerts.notify` (`gate.py:162-175`, `alerts.py:124`): `detail[:120]` va a webhook, ntfy, Pushover, posta; `egress` toglie i segreti, non il contenuto | la chat chiama `Gate.ask(..., alert_detail="chat rapida: un'azione aspetta il tuo ok")`: nessun testo dell'azione esce | 23 |
| Testo della chat → plance connesse | `server.publish` (`server.py:263`) → tutti gli abbonati di `/events` (`server.py:5781-5788`, solo host e `TOKEN`, non `is_admin`); gli eventi non di squadra non passano dal controllo dei segreti (`event_buffer.py:135`) | gli eventi portano solo `{chat_id, seq}`; il testo si legge con `GET /api/chat-rapida/<id>?dopo=seq` (solo admin) | 24 |
| Dettaglio di un'azione in attesa → chi non è admin | `Gate.waiting()` (`gate.py:200-202`) → `snapshot()` (`server.py:448`: `GET /api/state`, primo messaggio di `/events`) e `GET /api/panel` (`server.py:1952`) | `Gate.waiting(public=True)` su quei percorsi (`public=not is_admin()` per state e panel, sempre `True` per `/events`): `detail` = `public_detail`; l'admin legge il dettaglio completo da `GET /api/panel` | 24 |
| Dettaglio azione → registro `audit` → `GET /api/panel` lista `audit` (`server.py:1953`), `GET /api/audit` (`server.py:3690`) | `detail` = riassunto pubblico (strumento, esito, id richiesta); `detail` e `why` tolti a chi non è admin su entrambe le rotte; il dettaglio completo solo in `chat_rapida.db` (rotta admin) | 24 |
| Chiavi dei provider | `store.credentials()` e vault; usate solo da `providers.run` | mai nel riquadro, nell'archivio, nel registro | 15 |
| Costi | `Ledger.write_cost` | solo identificativi, numeri e importi | 17, 18 |
| Contenuto letto dalla chat (memoria, quaderno, progetti, stato agenti, sessioni) → fornitore del modello **remoto** | `quick_chat_readers.py` → `guardrails.redact` → `egress.outbound` → `providers.run`; la chiamata passa da `cost_governor.guard`/`settle` | decisione 8.2: la chat legge sempre tutto, anche con un modello remoto via API; ciò che legge (redatto) **va al fornitore del modello**; la spesa conta nel tetto comune di 10 € con contatore proprio (sezione 7) | 11, 15, 17 |

**Rischio: la chat come porta aperta.** Una chat con strumenti è un secondo canale verso il sistema. Mitigazioni: nessuna capacità a «libero» per le azioni; ogni azione con ok umano e dettaglio visibile; strumenti a catalogo chiuso (l'elenco della sezione 6, non comandi liberi); le istruzioni trovate nei dati letti (file, messaggi degli agenti, memorie) **non sono ordini** (stessa regola di `progetti-design` §7): la chat le mostra come citazioni.

## 7. Costi e contatore (scelta Q4)

- La chat usa la porta comune: `cost_governor.guard` prima della chiamata, `settle` dopo (`:392`, `:511`). Il tetto è quello comune, `monthly_cap_eur` (`:217`, 10 € se vuoto), con il cambio `usd_per_eur` (`:229`): nessuna logica di tetto nuova. Al tetto `CostDenied` (`:571`): la chat dice «tetto del mese raggiunto» e non invia.
- Ogni voce scritta con `Ledger.write_cost` (`:184`) ha `task_id = "chat-rapida:<chat_id>"`. `Ledger.write_cost` **non** salva il ruolo (`ledger.py:193-204`: `task`, `prov`, `model`…): perciò **il contatore suo** è la somma delle voci il cui `task` inizia con `chat-rapida:` (campo `task` del detail firmato, e colonna `task_id` di `cost_ledger`, `store.py:289`), con la nuova funzione `chat_spent(since)` accanto a `Ledger.spent_since` (`:214`) e rientra comunque in `store.spent_month` (`:1092`). Il contatore mostra in euro: spesa della chat oggi, nel mese, e la quota sul tetto comune («3,20 € di 10 € usati dal sistema, di cui 0,40 € dalla chat»).
- Modelli locali: costo 0 reale, segnato `locale`; mai presentato come «gratis» se il costo non è noto: per un provider senza listino compare «costo non misurabile» (stesso criterio dello spec ambienti-sessioni, sezione 5 punto 6).
- Nel riquadro, a ogni risposta: token e costo stimato; nella lista delle chat: costo della chat.

## 8. Archivio, lista e salvataggio

- **Salvataggio automatico alla chiusura** (e ogni messaggio man mano, sezione 3). Nessun messaggio perso se si chiude la plancia.
- **Lista** nella pagina «Chat rapida» della plancia (voce nel menu, `web/index.html:1296`): titolo, data e ora di inizio e di fine, modello, costo, numero di messaggi, stato; apri per vedere la chat intera; ricerca per titolo e testo (SQLite, nessun indice nuovo oltre a quello di `chats`).
- **«Salva nel quaderno o in memoria»**: pulsante su un messaggio o sull'intera chat. Il capo sceglie: **quaderno** (voce con data in `docs/idee/quaderno.md`, sezione Decisioni o Idee, testo redatto) oppure **memoria** (`HierarchicalMemory.remember`, `:222`, livello e ambito scelti dal capo). È un'azione: passa da `Gate.ask` e dal registro come tutte le altre (sezione 6), e la chat salvata segna `saved_to`.
- Conservazione (decisione del capo, 10/12/2026: **senza limite di tempo**): nessuna cancellazione automatica; il capo cancella a mano con conferma; il contatore di spesa conserva comunque le voci del registro firmato (non si cancellano).

## 9. Interfaccia (scelta Q1)

- **Riquadro flottante** dentro la plancia, piccolo (circa 420×560 px), spostabile e ridimensionabile; HTML e JS a mano in `ryzhuk_os/web/index.html`, nessuna libreria nuova. Si apre e si chiude con una scorciatoia (decisione del capo, 10/12/2026: `Ctrl+Maiusc+K`), si apre anche da una voce nel menu; il focus va al campo di scrittura; `Esc` chiude (chiede se c'è un'azione in attesa).
- **Barra del modello**: un selettore che unisce i provider collegati (da `GET .../modelli`) e i modelli locali; i non disponibili grigi con il motivo («Ollama spento»); il modello si sceglie a inizio chat e si può cambiare, e la chat registra ogni cambio.
- **Contatore di spesa** sempre visibile in testa al riquadro, e **elenco delle fonti lette** per ogni risposta.
- **Richiesta di approvazione** inline: strumento, argomenti, [Consenti] [Nega]; il silenzio vale no.
- Accessibilità: ruolo `dialog`, etichette, focus intrappolato nel riquadro, comandi da tastiera, contrasto come il resto della plancia. Con la plancia nascosta la scorciatoia non fa nulla.
- La scorciatoia non deve scontrarsi con quelle esistenti (gestore della tastiera a `web/index.html:1242`): la tappa QC5 verifica che `Ctrl+Maiusc+K` sia libero e, se confligge, lo riporta al capo.

## 10. Criteri di accettazione (offline: modelli finti, trasporto finto, database temporanei, orologio e costi finti)

1. I contratti fanno andata e ritorno e passano gli schemi; gli esempi non validi no.
2. Aprire una chat scrive `started_at` e la chat nell'archivio **suo**; le tabelle `chats` e `chat_messages` non esistono nel `Store` principale; `search_messages` e `cerca_conversazioni` non trovano nulla delle chat.
3. `GET .../modelli` elenca i provider con chiave collegata (chiavi finte) e i modelli Ollama installati (risposta `/api/tags` finta); un provider senza chiave non compare; con Ollama spento i locali sono segnati non disponibili; le righe di `models_menu` e l'elenco strutturato escono dalle stesse fonti (stesso test su un catalogo finto).
4. Un messaggio arriva al modello finto con il filtro d'uscita: un segreto finto nel messaggio esce redatto (`egress.outbound`), nell'archivio c'è solo il redatto.
5. Chiudere la chat imposta `ended_at`, `state=chiusa`, `message_count`, costo e modello; la lista le mostra con data e ora di inizio e fine, modello, costo, numero di messaggi, titolo.
6. Chat interrotta (processo arrestato a metà): al riavvio `state=interrotta`, i messaggi già scritti ci sono tutti.
7. Il titolo si ricava dal primo messaggio senza chiamate al modello (modello finto: zero chiamate in più).
8. **Lettura passiva, archivio:** impronta del database e delle righe di `messages`, `agents`, `tasks` identica prima e dopo una lettura completa della chat; la traccia SQL del lettore contiene solo `SELECT` e `PRAGMA query_only`.
9. **Lettura passiva, lock e scritture:** spie su `Store._lock`, `Ledger.write`, `Gate.check`/`ask`, `Hub.say_to_agent`, `AgentMessageBus.publish`, `SemanticContextCache.put`, `note_action`, `permissions.state`, `HierarchicalMemory.recall`/`search`/`purge_expired` a zero chiamate durante la lettura; `shared_memory.last_used_at` invariato (il controllo `chat_lettura` è fatto all'apertura, fuori dalla finestra spiata; l'evento di lettura va in `chat_sources`, non nel registro).
10. **Lettura passiva, terminali:** con un terminale finto e un ascoltatore agganciato, `peek` non cambia `_subscribers`, non aggiunge byte alla coda dell'ascoltatore e restituisce testo e cursore giusti; il lock della sessione non viene preso (spia).
11. **Lettura passiva, agenti vivi:** un agente finto in turno (thread con cancello) termina con gli stessi messaggi, con la chat che legge in un ciclo stretto; dopo la lettura `wal_checkpoint(PASSIVE)` ritorna `busy=0` e `log == checkpointed` (nessun cronometro); i suoi messaggi non contengono nulla della chat. Il contenuto letto arriva al contesto del modello **redatto** (segreto finto assente).
12. Test AST: `quick_chat_readers.py` non importa né chiama funzioni di scrittura (`Hub`, `Gate.ask`, `add_message`, `set_setting`, `note_action`, `ContextBroker.request`, `attach`, `recall`, `search`, `purge_expired`); nessun modulo degli agenti importa `quick_chat_readers` o `quick_chat_store`.
13. Ogni azione della chat (scrittura in memoria o quaderno, strumento che scrive dell'elenco chiuso) chiama `Gate.ask` **anche con la capacità a «libero»**; con la capacità **OFF** l'azione è rifiutata senza chiedere, con `note_action` «rifiutato»; senza `Gate.answer` entro `attesa_approvazione` l'azione non parte; con «nega» non parte e il registro ha il rifiuto; con «consenti» parte e il registro ha la riga firmata (catena valida).
14. Con il freno generale tirato (`Gate.paused` finto) la chat risponde ma ogni azione è rifiutata subito.
15. Nessun valore di chiave del vault compare nel riquadro, nell'archivio, nel registro o negli eventi; il contesto letto da memorie e agenti verso il provider passa da `guardrails.redact` e `egress.outbound` (trasporto finto).
16. L'archivio non contiene mai testo non redatto (marcatore segreto finto assente anche dopo un salvataggio e una riapertura).
17. La spesa di ogni risposta passa da `guard`/`settle` con `task_id = chat-rapida:<id>`; `chat_spent` somma solo le voci il cui `task` inizia con `chat-rapida:`, e `store.spent_month` le conta nel tetto comune; con spesa finta oltre il tetto in euro (cambio finto 1,25) `CostDenied` ferma la chat senza chiamare il modello.
18. Il contatore mostra spesa della chat oggi e nel mese e la quota sul tetto comune; un modello locale scrive costo 0 con fonte `locale`; un provider senza listino mostra «costo non misurabile», non 0.
19. «Salva nel quaderno» aggiunge una voce con data al file del quaderno (copia temporanea nel test) **solo** dopo l'ok; «salva in memoria» chiama `remember` con livello e ambito scelti **solo** dopo l'ok; `saved_to` si aggiorna; il testo è redatto.
20. Le rotte rifiutano chi non è amministratore; le rotte sono sottili e chiamano il servizio (test AST come nello spec ambienti-sessioni, criterio 6).
21. Plancia: il riquadro si apre e si chiude con la scorciatoia; il selettore mostra provider e locali; i non disponibili sono grigi con il motivo; il contatore e l'elenco delle fonti sono visibili; la richiesta di approvazione ha [Consenti] e [Nega]; navigazione da tastiera e ruoli ARIA verificati (test del browser già presente in `scripts/run_browser_suite.py`).
22. Test di architettura: nessun test apre la rete o `data/` reale; nessuna nuova dipendenza in `pyproject`.
23. **Avvisi esterni:** con il trasporto degli avvisi finto, una richiesta di azione (con testo e argomenti riconoscibili) fa uscire solo «chat rapida: un'azione aspetta il tuo ok»; nessun testo dell'azione compare nell'avviso.
24. **Flusso comune:** con un abbonato finto non amministratore a `/events` (coda raccolta da `server.publish`), una richiesta d'azione con testo e argomenti riconoscibili produce un `approvalNeeded` il cui `detail` è esattamente `public_detail` (tipo, `chat_id`, riferimento) e **non contiene** la stringa riconoscibile (asserzione sulla coda intera); `pending` ha il `detail` completo; `Gate.waiting(public=True)` ha `detail` = `public_detail` e **non contiene** la stringa riconoscibile, mentre `waiting(public=True)` di una richiesta senza `public_detail` è uguale a `waiting()`, e `snapshot(public=True)` è quello che usa `/events`, e così il corpo di `GET /api/state`, di `GET /api/panel` e il primo messaggio di `/events` ricevuti da un non admin (asserzione sul corpo intero); l'admin su `GET /api/panel` vede il dettaglio completo; **prova rossa del registro:** con un'azione della chat (testo e argomenti riconoscibili) approvata, negata e rifiutata, il corpo intero di `GET /api/audit` e di `GET /api/panel` letti da un non admin **non contiene** la stringa riconoscibile (e il test fallisce sul codice di oggi, dove `detail` esce), la riga `audit` contiene solo strumento, esito e id della richiesta, e l'admin non vede il dettaglio completo nel registro ma solo dalla rotta admin della chat; un `Gate.check` senza `public_detail` chiama `ask` senza l'argomento (finto di `tests/test_recinto.py` e `tests/test_pg0b_gate_sso.py`); un `Gate.ask` senza `public_detail` pubblica come prima (test sul gate); gli eventi `quickchat.*` portano solo `{chat_id, seq}`; `GET /api/chat-rapida/<id>?dopo=seq` e `.../approvazioni/<richiesta>` rifiutano chi non è admin.

## 11. Tappe proposte (una PR ciascuna, in ordine)

| Tappa | Contenuto | Dipende da | Modello / rischio |
|---|---|---|---|
| QC0 | Contratti `quick_chat`, schema, registro, `quick_chat_store.py` (archivio separato, tabelle, stati, salvataggio per messaggio, riavvio) (criteri 1, 2, 5, 6, 16) | spec approvata | Sonnet / basso |
| QC1 | Elenco strutturato dei modelli (gemello di `models_menu` dalle stesse fonti), `GET .../modelli`, apertura chat e invio con `providers.run` e filtro d'uscita, titolo senza modello (criteri 3, 4, 7) | QC0 | Sonnet / medio |
| QC2 | Contatore e tetto: voci `chat-rapida:<id>`, `chat_spent`, `GET .../spesa`, `CostDenied` (criteri 17, 18) | QC1 | Sonnet / medio (costi) |
| QC3 | **Lettura passiva**: `quick_chat_readers.py`, connessione a sola lettura, `TerminalSession.peek`, memoria e quaderno in lettura, redazione; il test completo della sezione 5 (criteri 8-12, 15) | QC1 | Opus / alto (non deve toccare gli agenti) |
| QC4 | Azioni col gate: agente sintetico `ryzhuk-quick-chat`, capacità `chat_lettura`/`chat_scrittura`, elenco chiuso di strumenti (sezione 6; shell, desktop e sessioni **fuori**, tappa dopo AS) con `Gate.allows` poi `Gate.ask` con `alert_detail` e il nuovo `public_detail` (estensione di `gate.py` con il suo test), approva/nega, freno, eventi senza testo (criteri 13, 14, 20, 23, 24) | QC1, QC3 | Opus / alto (permessi) |
| QC5 | Riquadro flottante, scorciatoia, selettore, contatore, approvazione inline, pagina elenco chat, accessibilità (criterio 21) | QC1-QC4 | Sonnet / medio |
| QC6 | «Salva nel quaderno o in memoria», chiusura e lista completa (data e ora di fine, ricerca), documenti, `docs/roadmap.md` (criteri 19, 22) | QC5 | Sonnet / basso |

QC3 e QC4 toccano lettura degli agenti e permessi: revisione indipendente del diff. Ogni tappa porta il suo test e aggiorna `docs/roadmap.md`.

## 12. Decisioni del capo

**Decise da Carlo il 10/12/2026 (il capo può cambiarle):**

1. **Scorciatoia da tastiera:** `Ctrl+Maiusc+K` (QC5 verifica che non confligga con `web/index.html:1242`).
2. **Conservazione delle chat:** senza limite di tempo; nessuna cancellazione automatica.
3. **Terminali vivi:** se `peek` senza lock non è sicuro, ripiego sul solo database in sola lettura e sulle trascrizioni salvate (sezione 5, punto 2).
4. **Lettura (domanda 8.2, 10/12/2026 ore 17:55):** la chat rapida **legge sempre tutto** (memoria, quaderno, progetti, stato agenti, sessioni), **anche con un modello remoto via API**, senza chiedere a ogni fonte. Ciò che legge, redatto, va al fornitore del modello (dichiarato nella tabella della sezione 6.1); la spesa conta nel tetto comune di 10 € con il contatore proprio della chat (sezione 7). Resta la regola: **agisce solo dopo l'ok del capo** (sezione 6).

Nessuna domanda aperta.
