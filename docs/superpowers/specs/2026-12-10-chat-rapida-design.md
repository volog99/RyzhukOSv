# Chat rapida — spec di design (10/12/2026)

Stato: **da approvare**. Le quattro scelte del capo (sezione 1) sono prese; restano le domande aperte della sezione 12. Fase 3 del flusso (solo documenti, niente codice).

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
| Strumenti verso fuori | `mcp_server.py:tools_list` (`:92`), `call_tool` (`:164`), `dispatch` (`:219`): `elenca_agenti`, `elenca_stanze`, `invia_a_agente`, `scrivi_in_stanza`, ricerca delle conversazioni | catalogo di strumenti con argomenti e risultato testuale | gli strumenti **di sola lettura** si riusano; quelli che scrivono passano da `Gate.ask` sempre (Q2) |
| Memoria condivisa | `hierarchical_memory.py:HierarchicalMemory` (`:119`): `recall` (`:456`), `search` (`:485`), `remember` (`:222`), permessi di livello `can_read`/`can_write` (`:56`, `:68`) | lettura e scrittura per livello e ambito | per la chat: attore sintetico con `can_read` ampio, `can_write` solo dopo l'ok |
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

Eventi dal vivo sul flusso esistente (`server.py:_events`, `:6111`): `quickchat.chunk`, `quickchat.approval`, `quickchat.cost`. Errori in italiano con codice stabile. Idempotenza: `POST .../messaggio` accetta `request_id`.

**Titolo:** si ricava dal primo messaggio dell'utente (primi 60 caratteri, già redatti), senza chiamare un modello; il capo può rinominarlo dalla lista. Nessuna chiamata supplementare e quindi nessuna spesa nascosta.

## 5. Sola lettura passiva delle sessioni e degli agenti (scelta Q2)

Il capo vuole vedere cosa fanno gli agenti **senza** che si fermino, se ne accorgano o ci parlino. Definizione:

> Lettura passiva = nessun messaggio, nessun lock condiviso, nessuna scrittura nei file o nello stato degli agenti, nessun effetto sulla loro cache o sui loro turni.

Modulo `quick_chat_readers.py`, con le sole funzioni di lettura che la chat può usare per gli agenti. Regole di costruzione, ognuna con un controllo nel test:

1. **Archivio dati dell'applicazione: connessione propria a sola lettura.** `Store` apre il database in WAL (`store.py:664`, `:671`) e ogni lettura di `Store._rows` prende `self._lock` (`:788`), lo stesso lock che serve alle scritture degli agenti: una lettura lunga della chat potrebbe far attendere un agente. Il lettore apre quindi **un'altra connessione** `sqlite3.connect("file:<db>?mode=ro", uri=True)` con `PRAGMA query_only=ON`: in WAL i lettori non bloccano lo scrittore e non scrivono. Ammesse solo `SELECT` (i messaggi dei thread, `agents`, `todos`, `tasks`, `cost_ledger`). Se il file non si apre in sola lettura, la funzione dice «non leggibile» e **non** ripiega su `Store`.
2. **Terminali: `peek` senza ascoltatore.** `TerminalSession.attach` aggiunge un ascoltatore (`terminal_sessions.py:142`) e prende il lock della sessione: non si usa. Si aggiunge un metodo `peek(cursor)` che **legge soltanto** la trascrizione già redatta (`transcript`, stringa) e il cursore, senza registrare nulla, senza lock e senza toccare `_subscribers`; se la lettura incrocia un taglio (`_dropped`) restituisce il testo disponibile e il cursore nuovo. L'elenco viene dallo stesso metodo che il manager già espone (`list_sessions`, `:250`), esteso con un `snapshot_unlocked` che non prende `_lock`; se non è possibile senza lock, la chat legge **solo** dal database in sola lettura e dalle trascrizioni salvate, mai dal processo vivo (domanda aperta 12.4).
3. **Niente bus, niente broker, niente cache.** La chat non chiama `ContextBroker.request` (scrive nella `SemanticContextCache` e pubblica sul bus: `context_broker.py:72`, `context_cache.py:25`), né `Hub.say_to_agent*`, né `invia_a_agente`/`scrivi_in_stanza` come lettura. Un nome di funzione di scrittura nel modulo dei lettori fa fallire il test AST.
4. **Memoria e quaderno: solo lettura.** `HierarchicalMemory.recall`/`search` (`:456`, `:485`) con un attore sintetico a sola lettura; il quaderno è un file letto da disco; i progetti dalla stessa connessione a sola lettura. Nessun «segna come letto», nessun contatore di uso.
5. **Il capo vede quello che vedrebbe: ma redatto.** Quello che la chat legge passa da `guardrails.redact` prima di entrare nel contesto del modello e poi da `egress.outbound` verso il provider scelto (come ogni uscita, `providers.py:1183`). **Limite dichiarato:** ciò che la chat legge degli agenti e delle memorie va al provider scelto per rispondere; con un modello locale resta sul computer. Il riquadro mostra «questa chat ha letto: …» con l'elenco delle fonti.
6. **Nessun effetto sulle loro chiamate al modello.** La chat usa una sua richiesta con il proprio `agent` sintetico: non condivide con gli agenti il contesto di conversazione né la cache di prompt del provider, e non è mai inserita nei loro messaggi.

**Il test che lo dimostra** (criteri 8-12, tutto offline, database temporaneo, agente finto «in turno»):
- impronta del file del database e delle righe di `messages`, `agents`, `tasks` prima e dopo una lettura completa della chat: **identiche**;
- traccia delle istruzioni SQL della connessione del lettore (`set_trace_callback`): solo `SELECT` e `PRAGMA query_only`; zero `INSERT/UPDATE/DELETE`;
- spie su `Store._lock`, `Ledger.write`, `Gate.check`/`ask`, `Hub.say_to_agent`, `AgentMessageBus.publish`, `SemanticContextCache.put`, `store.note_action`: **zero chiamate**;
- terminale finto con un ascoltatore: lunghezza di `_subscribers` e contenuto di `transcript` invariati dopo `peek`; la coda dell'ascoltatore dell'agente non riceve nulla in più;
- un agente finto che sta eseguendo un turno (thread con un cancello) prosegue e termina nello stesso tempo e con gli stessi messaggi con e senza lettura concorrente della chat, anche con la chat che legge in un ciclo stretto;
- test AST: `quick_chat_readers.py` non importa né chiama `Hub`, `Gate.ask`, `add_message`, `set_setting`, `note_action`, `ContextBroker.request`, `attach`, `write`, e nessun modulo degli agenti importa `quick_chat_readers` o `quick_chat_store`.

## 6. Permessi, gate, registro e rischi

**Chi è la chat per il sistema.** Un agente sintetico `ryzhuk-quick-chat` dalla funzione `permissions.quick_chat_agent(store)` (nuova), con la stessa logica di `assistant_agent` (`permissions.py:761`): livello effettivo = min(memorizzato, generale di oggi); la chat non è mai più permissiva del generale. Il capo vede e cambia i livelli nel pannello dei permessi.

**Letture** (memoria, quaderno, progetti, stato degli agenti, sessioni): capacità nuova `chat_lettura` (gruppo «Chat rapida», `default=ON` perché è lettura passiva e redatta; spegnibile dal capo). Le letture si scrivono nel registro come evento (cosa si è letto, non il contenuto).

**Azioni** (qualsiasi cosa che scrive, invia, avvia, cambia): ogni azione passa da **`Gate.ask` sempre**, anche se la capacità fosse a «libero» (decisione Q2: agisce solo dopo l'ok del capo). Nel riquadro compare una richiesta con il dettaglio esatto (strumento, argomenti redatti); il capo risponde con `POST .../approva` che chiama `Gate.answer`. Senza risposta entro `attesa_approvazione` (120 s di base) vale no. L'agente sintetico **non ha mai** capacità a «libero» per le azioni: il controllo sta nel servizio, non nel livello, quindi un livello cambiato per errore non toglie la richiesta. Ogni azione, approvata o negata, scrive una riga firmata nel registro (`ledger.py`).

| Azione | Capacità | Ok del capo | Registro |
|---|---|---|---|
| leggere memoria, quaderno, progetti | `chat_lettura` | no (è lettura) | evento |
| leggere sessioni e stato degli agenti | `chat_lettura` | no, ma **solo** via `quick_chat_readers` (sezione 5) | evento |
| scrivere in memoria o nel quaderno | `chat_scrittura` | sì, sempre | sì |
| ogni strumento di `mcp_server.call_tool` che scrive o invia | la capacità propria dello strumento | sì, sempre | sì |
| avviare, mettere in pausa, fermare sessioni di agenti | `sessioni_controllo` e simili (spec ambienti-sessioni) | sì, sempre | sì |
| comandi di shell, terminali, desktop | come nella spec ambienti-sessioni | sì, sempre + regole dei comandi | sì |

Con il freno generale tirato (`Gate.paused`, `gate.py:79`) la chat può rispondere ma ogni azione è rifiutata subito.

### 6.1 Dati, percorsi e controlli (privacy)

| Dato | Percorso nel codice | Controllo | Criterio |
|---|---|---|---|
| Messaggi del capo e contesto letto → provider | `providers.run` (`:1183`) → `egress.outbound` (`egress.py:559`) con destinazione `provider <nome>` | filtro d'uscita già in `run`; un test lo conferma per la chat | 15 |
| Risposte e messaggi nell'archivio | `quick_chat_store.py` | si salva solo il redatto (`guardrails.redact`) | 16 |
| Letture degli agenti e delle memorie → contesto del modello | `quick_chat_readers.py` → `guardrails.redact` → `egress.outbound` | **limite dichiarato** (sezione 5, punto 5): ciò che si legge va al provider scelto, non al locale | 11, 15 |
| Chiavi dei provider | `store.credentials()` e vault; usate solo da `providers.run` | mai nel riquadro, nell'archivio, nel registro | 15 |
| Costi | `Ledger.write_cost` | solo identificativi, numeri e importi | 17, 18 |

**Rischio: la chat come porta aperta.** Una chat con strumenti è un secondo canale verso il sistema. Mitigazioni: nessuna capacità a «libero» per le azioni; ogni azione con ok umano e dettaglio visibile; strumenti a catalogo fisso (quelli di `mcp_server`, non comandi liberi); le istruzioni trovate nei dati letti (file, messaggi degli agenti, memorie) **non sono ordini** (stessa regola di `progetti-design` §7): la chat le mostra come citazioni.

## 7. Costi e contatore (scelta Q4)

- La chat usa la porta comune: `cost_governor.guard` prima della chiamata, `settle` dopo (`:392`, `:511`). Il tetto è quello comune, `monthly_cap_eur` (`:217`, 10 € se vuoto), con il cambio `usd_per_eur` (`:229`): nessuna logica di tetto nuova. Al tetto `CostDenied` (`:571`): la chat dice «tetto del mese raggiunto» e non invia.
- Ogni voce scritta con `Ledger.write_cost` (`:184`) ha `task_id = "chat-rapida:<chat_id>"` e `role = "chat-rapida"`; così **il contatore suo** è la somma delle voci con quel ruolo (nuova funzione `chat_spent(since)` accanto a `Ledger.spent_since`, `:214`) e rientra comunque in `store.spent_month` (`:1092`). Il contatore mostra in euro: spesa della chat oggi, nel mese, e la quota sul tetto comune («3,20 € di 10 € usati dal sistema, di cui 0,40 € dalla chat»).
- Modelli locali: costo 0 reale, segnato `locale`; mai presentato come «gratis» se il costo non è noto: per un provider senza listino compare «costo non misurabile» (stesso criterio dello spec ambienti-sessioni, sezione 5 punto 6).
- Nel riquadro, a ogni risposta: token e costo stimato; nella lista delle chat: costo della chat.

## 8. Archivio, lista e salvataggio

- **Salvataggio automatico alla chiusura** (e ogni messaggio man mano, sezione 3). Nessun messaggio perso se si chiude la plancia.
- **Lista** nella pagina «Chat rapida» della plancia (voce nel menu, `web/index.html:1296`): titolo, data e ora di inizio e di fine, modello, costo, numero di messaggi, stato; apri per vedere la chat intera; ricerca per titolo e testo (SQLite, nessun indice nuovo oltre a quello di `chats`).
- **«Salva nel quaderno o in memoria»**: pulsante su un messaggio o sull'intera chat. Il capo sceglie: **quaderno** (voce con data in `docs/idee/quaderno.md`, sezione Decisioni o Idee, testo redatto) oppure **memoria** (`HierarchicalMemory.remember`, `:222`, livello e ambito scelti dal capo). È un'azione: passa da `Gate.ask` e dal registro come tutte le altre (sezione 6), e la chat salvata segna `saved_to`.
- Conservazione: nessuna cancellazione automatica; il capo cancella a mano con conferma; il contatore di spesa conserva comunque le voci del registro firmato (non si cancellano).

## 9. Interfaccia (scelta Q1)

- **Riquadro flottante** dentro la plancia, piccolo (circa 420×560 px), spostabile e ridimensionabile; HTML e JS a mano in `ryzhuk_os/web/index.html`, nessuna libreria nuova. Si apre e si chiude con una scorciatoia (domanda aperta 12.1 sul tasto), si apre anche da una voce nel menu; il focus va al campo di scrittura; `Esc` chiude (chiede se c'è un'azione in attesa).
- **Barra del modello**: un selettore che unisce i provider collegati (da `GET .../modelli`) e i modelli locali; i non disponibili grigi con il motivo («Ollama spento»); il modello si sceglie a inizio chat e si può cambiare, e la chat registra ogni cambio.
- **Contatore di spesa** sempre visibile in testa al riquadro, e **elenco delle fonti lette** per ogni risposta.
- **Richiesta di approvazione** inline: strumento, argomenti, [Consenti] [Nega]; il silenzio vale no.
- Accessibilità: ruolo `dialog`, etichette, focus intrappolato nel riquadro, comandi da tastiera, contrasto come il resto della plancia. Con la plancia nascosta la scorciatoia non fa nulla.
- La scorciatoia non deve scontrarsi con quelle esistenti (gestore della tastiera a `web/index.html:1242`): la tappa QC5 le elenca e sceglie un tasto libero.

## 10. Criteri di accettazione (offline: modelli finti, trasporto finto, database temporanei, orologio e costi finti)

1. I contratti fanno andata e ritorno e passano gli schemi; gli esempi non validi no.
2. Aprire una chat scrive `started_at` e la chat nell'archivio **suo**; le tabelle `chats` e `chat_messages` non esistono nel `Store` principale; `search_messages` e `cerca_conversazioni` non trovano nulla delle chat.
3. `GET .../modelli` elenca i provider con chiave collegata (chiavi finte) e i modelli Ollama installati (risposta `/api/tags` finta); un provider senza chiave non compare; con Ollama spento i locali sono segnati non disponibili; le righe di `models_menu` e l'elenco strutturato escono dalle stesse fonti (stesso test su un catalogo finto).
4. Un messaggio arriva al modello finto con il filtro d'uscita: un segreto finto nel messaggio esce redatto (`egress.outbound`), nell'archivio c'è solo il redatto.
5. Chiudere la chat imposta `ended_at`, `state=chiusa`, `message_count`, costo e modello; la lista le mostra con data e ora di inizio e fine, modello, costo, numero di messaggi, titolo.
6. Chat interrotta (processo arrestato a metà): al riavvio `state=interrotta`, i messaggi già scritti ci sono tutti.
7. Il titolo si ricava dal primo messaggio senza chiamate al modello (modello finto: zero chiamate in più).
8. **Lettura passiva, archivio:** impronta del database e delle righe di `messages`, `agents`, `tasks` identica prima e dopo una lettura completa della chat; la traccia SQL del lettore contiene solo `SELECT` e `PRAGMA query_only`.
9. **Lettura passiva, lock e scritture:** spie su `Store._lock`, `Ledger.write`, `Gate.check`/`ask`, `Hub.say_to_agent`, `AgentMessageBus.publish`, `SemanticContextCache.put`, `note_action` a zero chiamate durante la lettura.
10. **Lettura passiva, terminali:** con un terminale finto e un ascoltatore agganciato, `peek` non cambia `_subscribers`, non aggiunge byte alla coda dell'ascoltatore e restituisce testo e cursore giusti; il lock della sessione non viene preso (spia).
11. **Lettura passiva, agenti vivi:** un agente finto in turno (thread con cancello) termina con gli stessi messaggi e senza ritardo oltre una tolleranza fissa, con la chat che legge in un ciclo stretto; i suoi messaggi non contengono nulla della chat. Il contenuto letto arriva al contesto del modello **redatto** (segreto finto assente).
12. Test AST: `quick_chat_readers.py` non importa né chiama funzioni di scrittura (`Hub`, `Gate.ask`, `add_message`, `set_setting`, `note_action`, `ContextBroker.request`, `attach`); nessun modulo degli agenti importa `quick_chat_readers` o `quick_chat_store`.
13. Ogni azione della chat (scrittura in memoria o quaderno, strumento che scrive, avvio di sessioni) chiama `Gate.ask` **anche con la capacità a «libero»**; senza `Gate.answer` entro `attesa_approvazione` l'azione non parte; con «nega» non parte e il registro ha il rifiuto; con «consenti» parte e il registro ha la riga firmata (catena valida).
14. Con il freno generale tirato (`Gate.paused` finto) la chat risponde ma ogni azione è rifiutata subito.
15. Nessun valore di chiave del vault compare nel riquadro, nell'archivio, nel registro o negli eventi; il contesto letto da memorie e agenti verso il provider passa da `guardrails.redact` e `egress.outbound` (trasporto finto).
16. L'archivio non contiene mai testo non redatto (marcatore segreto finto assente anche dopo un salvataggio e una riapertura).
17. La spesa di ogni risposta passa da `guard`/`settle` con `task_id = chat-rapida:<id>`; `chat_spent` somma solo le voci della chat, e `store.spent_month` le conta nel tetto comune; con spesa finta oltre il tetto in euro (cambio finto 1,25) `CostDenied` ferma la chat senza chiamare il modello.
18. Il contatore mostra spesa della chat oggi e nel mese e la quota sul tetto comune; un modello locale scrive costo 0 con fonte `locale`; un provider senza listino mostra «costo non misurabile», non 0.
19. «Salva nel quaderno» aggiunge una voce con data al file del quaderno (copia temporanea nel test) **solo** dopo l'ok; «salva in memoria» chiama `remember` con livello e ambito scelti **solo** dopo l'ok; `saved_to` si aggiorna; il testo è redatto.
20. Le rotte rifiutano chi non è amministratore; le rotte sono sottili e chiamano il servizio (test AST come nello spec ambienti-sessioni, criterio 6).
21. Plancia: il riquadro si apre e si chiude con la scorciatoia; il selettore mostra provider e locali; i non disponibili sono grigi con il motivo; il contatore e l'elenco delle fonti sono visibili; la richiesta di approvazione ha [Consenti] e [Nega]; navigazione da tastiera e ruoli ARIA verificati (test del browser già presente in `scripts/run_browser_suite.py`).
22. Test di architettura: nessun test apre la rete o `data/` reale; nessuna nuova dipendenza in `pyproject`.

## 11. Tappe proposte (una PR ciascuna, in ordine)

| Tappa | Contenuto | Dipende da | Modello / rischio |
|---|---|---|---|
| QC0 | Contratti `quick_chat`, schema, registro, `quick_chat_store.py` (archivio separato, tabelle, stati, salvataggio per messaggio, riavvio) (criteri 1, 2, 5, 6, 16) | spec approvata | Sonnet / basso |
| QC1 | Elenco strutturato dei modelli (gemello di `models_menu` dalle stesse fonti), `GET .../modelli`, apertura chat e invio con `providers.run` e filtro d'uscita, titolo senza modello (criteri 3, 4, 7) | QC0 | Sonnet / medio |
| QC2 | Contatore e tetto: voci `chat-rapida:<id>`, `chat_spent`, `GET .../spesa`, `CostDenied` (criteri 17, 18) | QC1 | Sonnet / medio (costi) |
| QC3 | **Lettura passiva**: `quick_chat_readers.py`, connessione a sola lettura, `TerminalSession.peek`, memoria e quaderno in lettura, redazione; il test completo della sezione 5 (criteri 8-12, 15) | QC1 | Opus / alto (non deve toccare gli agenti) |
| QC4 | Azioni col gate: agente sintetico `ryzhuk-quick-chat`, capacità `chat_lettura`/`chat_scrittura`, strumenti di `mcp_server` con `Gate.ask` sempre, approva/nega, freno (criteri 13, 14, 20) | QC1, QC3 | Opus / alto (permessi) |
| QC5 | Riquadro flottante, scorciatoia, selettore, contatore, approvazione inline, pagina elenco chat, accessibilità (criterio 21) | QC1-QC4 | Sonnet / medio |
| QC6 | «Salva nel quaderno o in memoria», chiusura e lista completa (data e ora di fine, ricerca), documenti, `docs/roadmap.md` (criteri 19, 22) | QC5 | Sonnet / basso |

QC3 e QC4 toccano lettura degli agenti e permessi: revisione indipendente del diff. Ogni tappa porta il suo test e aggiorna `docs/roadmap.md`.

## 12. Domande aperte per il capo

1. **Scorciatoia da tastiera.** Quale combinazione? Proposta: `Ctrl+Maiusc+K` (da verificare che non confligga con quelle di `web/index.html:1242`); alternativa `Ctrl+Spazio`.
2. **Chat di sola conversazione senza strumenti.** Una chat può nascere «senza strumenti» (solo risposta, nessuna lettura di agenti) per i momenti in cui non vuoi che il contenuto di agenti e memorie vada a un provider esterno? Consiglio: sì, interruttore nel riquadro, spento di base per le letture se il modello è remoto e acceso se è locale.
3. **Letture verso provider remoti.** Il contenuto che la chat legge (memoria, sessioni) va, redatto, al provider scelto (limite dichiarato, sezione 5, punto 5). Va bene così, oppure con un modello remoto la chat deve chiedere un ok la prima volta per ogni fonte?
4. **Terminali vivi.** `peek` senza lock richiede di leggere una stringa che il terminale modifica: se la prova mostra che non si può senza lock, la chat legge solo dal database e dalle trascrizioni salvate (mai dal processo vivo, un po' in ritardo). Accetti questo ripiego?
5. **Cancellazione delle chat.** Conservazione senza limite (consigliato) o cancellazione automatica dopo N giorni?
