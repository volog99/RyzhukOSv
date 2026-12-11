# Ryzhuk OS — registro delle modifiche

## 11 dicembre 2026

Segreti dei vecchi ganci svuotati (decisione del capo 18.1): la pulizia `segreti-ganci` (`ryzhuk_os/pulizie.py`, fuori dalla catena delle migrazioni di schema, con un marcatore suo nella tabella `pulizie`) svuota una volta sola la colonna `event_hooks.secret` dei database vecchi, con `secure_delete` e travaso del WAL. Tabella e righe restano; un guasto non blocca l'avvio né le migrazioni e la pulizia si riprova al successivo. Limite dichiarato: i segreti di ganci cancellati prima possono restare nelle pagine libere del database (li toglierebbe un VACUUM, non deciso), e le copie già fatte in `data/salvataggi/` li contengono ancora.

## 10 dicembre 2026

Tolti i ganci in uscita (G1, decisione del capo, domanda 12.1): modulo `events.py`, le 5 chiamate a `dispatch`, le rotte `GET/DELETE /api/events/hooks` e il codice dello Store. La tabella `event_hooks` non viene più creata; nei database vecchi resta, ma nessuno la legge.

## 7 dicembre 2026

Recuperati i lavori dei rami del backup in `main`. Pubblicati il [rapporto di integrazione](docs/implementation/BACKUP-BRANCH-INTEGRATION-2026-12-07.md), lo [stato delle funzioni](docs/STATO-SVILUPPO.md) e il [catalogo dei documenti](docs/README.md). Il manuale completo è in `docs/MANUALE.md` e la pagina iniziale contiene il primo avvio.

## 2026-10-06 — Model Artifact Attestation

- Added SHA-256 and provenance attestation before any model artifact can enter Candidate.
- Remote artifacts require an explicit RemoteComputeLease identifier.
- Candidate responses now expose the attestation record.
- Existing Stable/Recovery/Release Gate protections remain unchanged.
- No additional infrastructure cost; attestation is local validation.

## 2026-10-06 — Real Training Governance
- training local_gpu reale collegato al Candidate pipeline;
- SHA-256 dell'adapter usato come hash dell'artefatto reale;
- golden evaluation genera evidenza per il Release Gate senza promozione automatica;
- fixture e training reale condividono le stesse regole Candidate/Stable/Recovery.

## 2026-10-06 — Governed Model Pipeline
- collegato Model Lab a Compute Router e RemoteComputeLease;
- Candidate/Stable/Recovery ora passano dal ponte governato;
- release protetta da review, evidenze e approvazione proprietario;
- aggiunte API compute-plan e release-candidate;
- nessun nuovo costo infrastrutturale.


## Unreleased — 6 ottobre 2026

### Compute & Weight Lab

- Router locale/remoto hardenizzato con decisione deterministica VRAM/RAM e `RemoteComputeLease` obbligatoria per il remoto.
- Aggiunto bridge reale GGUF/quantizzazione basato sul convertitore llama.cpp pinned esistente, con checksum e pubblicazione solo Candidate.

### Connector Governance

- Aggiunto admission layer separato dal transport MCP: discovery in quarantena, verifica sicurezza/licenza, approvazione esplicita, disable e update.
- Admission in produzione limitata a operazioni read-only.
- Stato e audit history serializzabili con snapshot/restore senza nuovo database.
- Nessun connettore viene avviato o eseguito dal layer di governance.


## Unreleased — 6 ottobre 2026

### Marketplace discovery governata

- Discovery online metadata-only collegata all'Official MCP Registry v0.1.
- Discovery read-only di repository GitHub per candidati MCP/skill.
- Controllo versioni remote senza aggiornamento automatico.
- Preflight obbligatorio prima dell'installazione: HTTPS, host pubblico, limite dimensione, checksum, UTF-8, formato `SKILL.md` e licenza.
- Gli aggiornamenti riportano sempre il package in quarantena e richiedono nuova verifica e approvazione.
- Nessuna installazione o esecuzione automatica di codice scoperto online.

## 1.16.0 — 26 settembre 2026

### Rinomina e pacchetti 4–9

- Rinomina `agenthub` in `ryzhuk_os` (package, comando `ryzhuk-os`, variabili
  `RYZHUK_OS_*`, nome visibile «Ryzhuk OS»; ADR-059).
- Pacchetti registrati con superfici reali: **Model self-management**
  (`ryzhuk_os/model_management.py`, `model_gateway.py`, `model_routing.py`),
  **Compute & Desktop** (`ryzhuk_os/compute/`, tabelle `compute_leases` e
  `compute_control`), **Project Intelligence** (`ryzhuk_os/project_intelligence/`),
  **Model Lab** (`ryzhuk_os/model_lab/`) e **Remote Agency**
  (`ryzhuk_os/remote_agency.py`).
- Quality gate verde su `.venv` Python 3.14.7: ruff, format e mypy verdi;
  `unittest` esegue 1664 test (OK, skipped=11).
  `python -m scripts.verify_compute_control` → PASS 30, FAIL 0.

## 1.15.0 - 22 settembre 2026

### Incremento 0 - fondamenta riproducibili

- Quality gate riproducibile (`python -m scripts.quality_gate`): lint, format,
  typecheck e test senza rete ne' chiavi.
- Lifecycle esplicito dello Store: `close()` idempotente, context manager e
  chiusura deterministica delle risorse SQLite.
- CI su Python 3.10-3.13 e baseline prestazionale (`scripts/benchmark_baseline.py`).

### Incremento 1 - contratti versionati

- Package `ryzhuk_os.contracts`: contratti immutabili, tipizzati e JSON con
  `schema_version` per WorkOrder, Artifact, Evidence, CapabilityLease,
  PolicyDecision, ModelDescriptor ed EventEnvelope.
- `ContractRepository` SQLite non distruttivo: le tabelle `contract_records` e
  `domain_events` vengono aggiunte senza perdere messaggi, agenti o impostazioni.
- Adapter missione-WorkOrder: le missioni esistenti continuano a funzionare e
  ogni missione produce un WorkOrder versionato.

### Migrazione e rollback

La migrazione e' automatica e non distruttiva. Tornare alla versione precedente
lascia le nuove tabelle inutilizzate, senza rimuoverle.

## 1.14.0 — 21 settembre 2026

### Ryzhuk OS e' anche un server MCP

Finora Ryzhuk OS era solo un **client** MCP: parlava con server esterni per dare
strumenti ai suoi agenti. Ora fa anche il giro opposto ed **espone se stesso
come server**, cosi' Claude Desktop, Cursor o un altro Ryzhuk OS possono chiamare
i suoi agenti e le sue stanze come strumenti qualunque.

- **`mcp_server.py`.** Gli strumenti `elenca_agenti`, `elenca_stanze`,
  `invia_a_agente`, `scrivi_in_stanza` e `cerca_conversazioni`, con lo schema
  degli argomenti che un client legge. Il protocollo parla JSON-RPC 2.0 su
  HTTP (lo stesso trasporto del client `HttpConnector`), con `server/discover`
  e `initialize` come stretta di mano, `tools/list` e `tools/call`.
- **Rotte.** `POST /api/mcp/rpc` (l'endpoint JSON-RPC) e `GET /api/mcp/status`
  (stato, indirizzo e strumenti). Tutto passa da `store` e `hub` come qualunque
  altra rotta: valgono permessi, freno e registro.
- **Manopola.** «Server MCP» nel pannello (Canali), accesa di suo: da li' si
  spegne del tutto l'endpoint.
- **CLI.** `python -m ryzhuk_os.cli mcp-server` stampa endpoint, stato e
  strumenti, con le istruzioni per il client.

### Ritentativi sugli errori transitori

Prima di cadere sulla riserva, un errore transitorio — `429`, `5xx`, timeout di
rete — ora viene **ritentato** con un'attesa che cresce (mezzo secondo, poi un
secondo, poi due). Un errore definitivo — chiave sbagliata, modello inesistente
— non si ritenta: ripetere un no non lo trasforma in un si'.

- **`ProviderError.retryable`.** Ogni errore dichiara se conviene riprovare:
  connessione caduta e stati `408/409/425/429/5xx` sono transitori, il resto no
  (`transient_status`). Anche litellm riporta il suo `status_code`.
- **`Hub._provider_call`.** Ciclo di ritentativi con backoff esponenziale
  prima del passaggio alla riserva; `_retries_for` fissa il predefinito a due
  per gli agenti `api` e a zero per `terminal`/`browser`, regolabile con
  `--param retries=N` (fino a 5).

### Catalogo MCP esteso

Il catalogo curato passa da 21 a 29 connettori. Le nuove voci (pacchetti
verificati su npm il 21/09/2026): **GitLab**, **Context7** (documentazione),
**Atlassian** (Jira + Confluence), **Tavily** e **Perplexity** (ricerca web),
**Puppeteer** (browser), **MySQL** (sola lettura) e **Google Drive**.

3 test nuovi sul catalogo: ogni voce ha i campi che la pagina legge, nessun
nome o chiave doppia.

### La conoscenza scarica le pagine e cita le fonti

- **`parsers.py`.** `strip_html` (tag ed entita' via) e `fetch_text` (scarica
  una pagina e ne estrae il testo, HTML o puro).
- **`knowledge.py`.** `ingest_url(url, title)` scarica e indicizza una pagina;
  la colonna `documents.url` conserva la fonte, che torna nelle citazioni
  (`search`, `context_for`, `full_context`) accanto al titolo.
- **Rotte.** `POST /api/knowledge/ingest` (`url` o `urls`, con errori per
  singolo indirizzo) e comando `python -m ryzhuk_os.cli knowledge-ingest <url>`.

7 test nuovi (RAG da URL, citazioni, strip dell'HTML).

### Avvisi su più canali e webhook in uscita

- **`alerts.py`.** Accanto a webhook e ntfy, gli avvisi partono anche verso
  **Pushover** (utente + token applicazione) ed **email SMTP** (host, porta,
  login, mittente, destinatario). Ogni canale gira su un filo a parte, come
  prima: un avviso perso non ferma il lavoro.
- **`events.py`.** Un bus di eventi in uscita: `messaggio`, `missione` e
  `riserva` (più qualunque altro via `POST /api/events/emit`) raggiungono i
  webhook configurati, con firma `X-Hub-Signature` (HMAC-SHA256) se il gancio
  ha un segreto.
- **Tabella `event_hooks`** e rotte `GET/POST /api/events/hooks`,
  `DELETE /api/events/hooks/<id>`; impostazioni nel gruppo «Avvisi».

9 test nuovi (Pushover, email, firma HMAC, bus e rotte).

### Guardrail d'uscita e condivisione

- **`guardrails.py`.** `redact` maschera email, carte, IBAN, token e numeri;
  `blocked` segnala password/segreti/chiavi in chiaro; `scrub` fa entrambe le
  cose in un colpo. Rotte `POST /api/guardrails/redact` e `/check`, e manopola
  «Maschera i dati personali» (gruppo Sicurezza) che redige le risposte in
  lettura.
- **Condivisione.** Colonna `agents.shared` (migrazione inclusa): un operatore
  vede i suoi agenti più quelli che gli altri hanno marcato `shared`.

8 test nuovi (redazione, moderazione, rotta, condivisione).

### Embedding veri e servizi OpenAI-compatibili

- **`embeddings.py`.** `openai_embedder` (OpenAI o qualunque servizio con la
  stessa forma di `/embeddings`) e `ollama_embedder` (locale); `configure`
  legge le manopole `embedding_provider/model/key/base` e aggancia il modello
  scelto, con ripiego automatico sul vettore deterministico se il servizio non
  risponde.
- **`providers.py`.** Aggiunti **DeepInfra** e **Fireworks AI** al catalogo,
  con indirizzi predefiniti, modelli e guida: parlano OpenAI-compatibile,
  quindi non passano da litellm.

5 test nuovi (embedding veri e provider aggiuntivi).

### Il guscio: 8 sezioni, menu, ricerca e barra di stato

La griglia di 19 pulsanti, il pannello a schede e le finestre sovrapposte
lasciano il posto a un guscio unico, senza togliere nessuna funzione: le
finestre di oggi restano e vengono **ospitate come pagine**, non riscritte.

- **`SEZIONI`** (8 sezioni, 32 pagine) e **`PAGINE`** (come si monta ciascuna:
  `app`, `propria` o `ospitata`) sono un dato unico; `vai()`, `indietro()`,
  `modoPagina()` e le nuove regole di `openModal`/`closeModal` fanno la
  navigazione con `history.pushState` (deep link `#/sezione/pagina` e
  indietro/avanti del browser).
- **Barra in alto** (56 px): marchio RyzhukOS, ricerca comandi (Ctrl+K),
  spesa/tetto, permessi in attesa, avvisi, freno con fascia rossa, SSO.
- **Menu a sinistra** (244 px): le 8 sezioni con contatori e il pulsante
  «Nuovo»; sotto i 1100 px si riduce alle icone.
- **Testata** con briciole, titolo con riflesso, barra al neon animata e
  schede della sezione; **barra di stato** (24 px) con ramo, SSE, contatori,
  `#totals`, interruttore esperto e versione.
- **Pagine proprie**: Plancia › Oggi, Squadra › Agenti, Squadra › Stanze,
  Automazioni › Missioni. **Coda dei compiti** spostata in basso, sempre
  visibile.
- **`server.py`**: lo snapshot espone `version` (`ryzhuk_os.__version__`).

Versione 1.14.0 in `pyproject.toml` e `ryzhuk_os/__init__.py`; il titolo della
pagina diventa RyzhukOS. 9 test nuovi sul guscio (struttura, copertura dei
vecchi comandi, nessun binding appeso, id preservati, CRLF, versione).

64 test nuovi in totale (636 superati, 1 saltato).

### Correzioni al guscio

Il blocco 03 aveva promesso 32 pagine raggiungibili, il freno dalla barra e
l'editor dei file: una revisione nel browser vero ha mostrato che 27 pagine
ospitate restavano vuote, il freno si tirava ma non si toglieva e l'editor non
si apriva. Qui si riparano quei difetti e si aggiunge un test nel browser,
perche' i test che leggono il sorgente non li avevano visti.

- **Pagine ospitate visibili.** `montaPagina()` ora sposta `#sheet` dentro un
  contenitore `#paginaOspitata` (non lo lascia nel `#modal` nascosto), e lo
  riporta dentro la finestra quando si esce verso una pagina `app` o
  `propria`. Le 27 pagine di tipo `ospitata` tornano raggiungibili.
- **Freno e spesa letti da `/api/panel`.** Una nuova `caricaPannello()`
  riempie `paused`, `spentToday`, `waiting` e `impostazioni` (con
  `tetto_giorno`), all'avvio, dopo ogni snapshot, sugli eventi `panel` /
  `approvalNeeded` / `approvalDone` e ogni 60 s. Il freno manda
  `value: !paused` solo dopo aver letto lo stato vero: si tira e si toglie.
- **Pannello ospitato in tempo reale.** Gli eventi `panel`, `approvalNeeded`,
  `approvalDone` e `proposal` ridisegnano anche quando la pagina montata usa
  `schedaPannello` (voci `pannello: true` in `PAGINE`).
- **«Nuovo» senza finestre sovrapposte.** Un aiuto `ospita(sezione, pagina,
  funzione)` porta alla pagina elenco e apre il modulo ospitato; vale per
  Agente, Stanza e Missione, dal menu «Nuovo» e dai pulsanti «+ Nuovo …».
- **Editor dei file.** Tolta l'estensione `EditorView.placeholder` (non
  esportata dal bundle): l'editor ora si crea, e un file vuoto mostra un invito
  sopra il riquadro.
- **Ricerca dei comandi.** Punteggio su etichetta › dove › descrizione, con
  accenti normalizzati e ordine di `PAGINE` a parita'; «tracce» porta a Tracce.
  Aggiunti i 19 nomi della vecchia griglia e le 11 schede del pannello come
  voci che portano alla pagina nuova.
- **Plancia, elenchi e icone.** La Plancia usa `title`/`objective`, `boss` e
  `messages` delle missioni, mostra «Avvisi recenti» (ultimi 3 da
  `/api/alerts`) e riquadri come veri `<button>`; gli elenchi di agenti e
  stanze sono `<button>`, le stanze mostrano i nomi dei membri, le missioni
  distinguono «in corso / interrotta / conclusa» con «Riprendi» solo sulle
  interrotte; il menu usa 8 icone distinte e la campanella un tratto SVG.
- **Dettagli.** La scheda e la voce «Utenti» compaiono solo per
  l'amministratore; l'avvio scrive l'hash con `history.replaceState`; il
  riquadro avvisi si chiude con un clic fuori, `Esc` o un secondo clic sulla
  campanella, non piu' da solo.

`tests/test_guscio_browser.py` aggiunge il test nel browser (saltato senza
Playwright); `TestShellCoversOldButtons` controlla anche i 30 nomi di oggi in
`NOMI_VECCHI`.

## 1.13.1 — 21 settembre 2026

### Correzioni trovate con la mappa dell'interfaccia

Leggendo pulsante per pulsante l'interfaccia sono emersi comportamenti
sbagliati; questa versione li corregge tutti.

- **Le missioni hanno la loro scheda.** Selezionando una missione, a destra
  non compare piu' «Scegli un agente o una stanza»: ci sono capo, obiettivo,
  avvio, passaggi e lo stato (in corso, interrotta, conclusa), con
  «riprendi» per quelle interrotte. Anche l'intestazione della chat dice
  «interrotta» invece di «conclusa».
- **Una missione si puo' fermare.** Nuova rotta `POST /api/missions/{id}/stop`
  e `mission.stop()`: il capo non fa altre mosse, il lavoro in corso sul suo
  filo viene interrotto subito, chi aspettava la risposta di un agente smette
  di aspettare. Il filo si chiude con «Missione chiusa: fermata
  dall'operatore». Il pulsante «ferma» della chat funziona anche sulle
  missioni.
- **Gli allegati partono anche nelle stanze.** `POST /api/rooms/{id}/say`
  accetta `attachments` come la chat privata (anche un messaggio fatto solo
  di allegati); chi parla riceve le immagini e i file di testo dell'ultimo
  messaggio dell'operatore.
- **Il chip «… chiede: …» resta finche' il permesso e' aperto.** Prima
  spariva a ogni cambio di selezione. Le richieste aperte viaggiano anche
  nello snapshot (`waiting`), cosi' tornano dopo una riconnessione; un clic
  sul chip apre il pannello.
- **Il token di una chiave API non sparisce.** Viene mostrato dopo aver
  ridisegnato l'elenco, con un pulsante «copia».
- **Il Confronto non si riapre da solo.** Chiudere la finestra in qualunque
  modo (anche col clic sullo sfondo) o aprirne un'altra lo dimentica.
- **La ricerca apre solo cio' che ha una pagina.** Un risultato di un
  confronto apre il Confronto; un filo tecnico senza pagina lo dice invece di
  lasciare la schermata in uno stato non valido.
- **Editor di flusso:** ogni nodo elenca i suoi collegamenti con «togli», e
  durante un'esecuzione compare «ferma» (`/api/workflows/runs/{id}/stop`,
  che esisteva gia' ma non aveva un pulsante).
- **Playground:** il pulsante che tornava ai prompt si chiama «indietro»;
  «chiudi» ora chiude davvero.
- **Pulizia:** tolti da `renderMemory` gestori duplicati rimasti da una
  fusione; `__version__` allineato a `pyproject.toml`.

16 test nuovi (563 superati, 1 saltato).

## 1.13.0 — 21 settembre 2026

### L'arena classifica anche i modelli

La classifica Elo aveva una sola voce per agente; ora ogni preferenza muove
anche il rating del **modello** (provider/modello), in parallelo a quello
dell'agente.

- **`_model_key` e `ratings("model")`.** Un agente con provider e modello
  contribuisce alla classifica per modello; due agenti con lo stesso modello
  non si affrontano (sarebbe vincere contro se stessi). Gli agenti
  `terminal`/`browser` restano fuori: il loro «modello» non e' stabile.
- **`GET /api/arena?kind=model`** e comando `python -m ryzhuk_os.cli arena
  --modelli`.
- **UI.** Scheda «metrica» e modale del confronto mostrano entrambe le
  classifiche: per agenti e per modelli.

548 test, tutti verdi.

## 1.12.0 — 21 settembre 2026

### Gli agenti parlano con altri agenti (A2A)

- **`a2a.py`.** AgentCard, `message/send` e parsing dei messaggi nel protocollo
  Agent2Agent; `send_message` manda un messaggio a un agente esterno di cui si
  conosce la card.
- **Rotte.** `GET /api/a2a/cards` (gli agenti locali esposti) e
  `POST /api/a2a/rpc` (JSON-RPC `message/send` verso un agente locale, con
  risposta sincrona). Comandi `python -m ryzhuk_os.cli a2a-cards` e `a2a-send`.

### SSO anche dalla pagina

- Pulsante «SSO» in testata (compare solo se il provider e' configurato), e la
  lettura del token di sessione dalla URL al ritorno dal provider.

544 test, tutti verdi.

## 1.11.0 — 21 settembre 2026

### Le tracce parlano la lingua dei collettori

Gli `spans` interni ora si traducono in OTLP/JSON con gli attributi `gen_ai.*`
delle semantic conventions OpenTelemetry.

- **`telemetry.py`.** `span_to_otlp` e `build_otlp` convertono le tracce
  (agente, modello, strumenti) nel formato OTLP/JSON; `export` le invia a un
  collettore OTLP/HTTP (Jaeger, Tempo, Langfuse).
- **Rotte.** `GET /api/otel/traces` e `POST /api/otel/export`; comando
  `python -m ryzhuk_os.cli otel-export --url http://localhost:4318`.

### Si entra anche col provider (SSO/OIDC)

- **`sso.py`.** Flusso OIDC completo: discovery, authorize, scambio del code,
  verifica dell'id_token (HS256 e RS256 via JWKS), mappatura dei claim in un
  utente locale. Configurazione con variabili d'ambiente, segreto mai nel
  database.
- **Rotte.** `GET /api/sso/status`, `/api/sso/authorize`, `/api/sso/callback`;
  la callback crea la sessione e riporta alla pagina.

### La conoscenza legge i file

- **`parsers.py`.** Estrazione di testo da PDF, DOCX e immagini (OCR), con
  dipendenze opzionali caricate solo quando servono; i file di testo si
  leggono sempre.
- **Rotta** `POST /api/knowledge/import` e comando
  `python -m ryzhuk_os.cli knowledge-add <file>`; `GET /api/knowledge/parsers`
  dice quali parser sono disponibili.

### Avviso sul tasso di errori

- **Manopola** «Avvisa se il tasso di errori supera (%)»: quando la quota di
  chiamate finite in errore supera la soglia arriva un avviso, una volta ogni
  pochi minuti (`ErrorRateGuard`).

538 test, tutti verdi.

## 1.10.0 — 21 settembre 2026

### L'arena: il confronto diventa una classifica

Scegliere la risposta migliore in un confronto non era che una coppia di
addestramento; ora e' anche un **incontro d'arena**. Ogni agente porta un
punteggio **Elo** (si parte da 1500) che si muove a ogni preferenza: il
vincitore sale, gli altri scendono, tanto piu' quanto il risultato era
inatteso. Un confronto a tre vale tre incontri: il vincitore batte ognuno
degli altri.

- **`arena.py`.** La formula di Elo come funzioni pure (`expected`, `duel`):
  niente rete, niente stato, verificabile da sola.
- **Tabella `ratings`.** Rating, incontri, vittorie e sconfitte per agente,
  aggiornati da `decide_comparison`; un vincitore sconosciuto non tocca nulla.
- **Rotta `GET /api/arena`** e comando `python -m ryzhuk_os.cli arena`: la
  classifica ordinata, con modello e numero di incontri.
- **UI.** Il rating compare accanto a ogni risposta nel confronto; la
  classifica sta nella modale del confronto e nella scheda «metrica».

515 test, tutti verdi.

## 1.9.0 — 21 settembre 2026

### Valutare, non solo contare

La prova «valuta» misurava risposte, falliti, millisecondi e costo, e lasciava
fuori la parte che conta di piu': la qualita'. Ora la qualita' entra nei numeri.

- **Dataset di compiti.** Una raccolta con nome, rubrica e compiti (uno per
  riga), salvata nel pannello «valutazione» e riusabile. La scrivi tu, quando
  vuoi, non solo esportando il lavoro passato.
- **LLM-as-judge.** Un agente qualunque puo' fare il giudice: riceve la
  risposta e la rubrica e da' un punteggio da 0 a 10, con la motivazione. Il
  parsing del voto e' robusto: un giudice che non rispetta il formato non fa
  cadere la prova, semplicemente non assegna il voto.
- **Giudizio umano.** Ogni risposta si puo' correggere a mano (bottone
  «vota»): il tuo punteggio resta scritto accanto a quello del giudice. E' il
  pezzo che nessun conto puo' dare, e adesso ce l'hai.
- **Tabella con voto medio.** `valuta` (e la pagina) mostrano il voto medio
  per agente, accanto a risposte, falliti, millisecondi e costo.

Nuove rotte: `GET/POST/DELETE /api/eval-datasets` e
`POST /api/evaluations/<id>/annotate`; `POST /api/evaluations` accetta
`datasetId` e `judgeId`. Il comando `valuta` accetta `--dataset` e `--judge`.

409 test, tutti verdi.

### Ogni turno lascia una traccia

Il registro diceva **che** un agente aveva risposto e quanto era costato; ora
si vede **come**: una traccia ad albero, passo per passo.

- **Traccia per turno.** Ogni volta che un agente lavora nasce una traccia
  (una riga nel pannello, scheda «tracce»), con agente, domanda, costo e tempo.
- **Span modello.** Ogni chiamata al modello e' uno span con modello, token,
  costo e millisecondi; se il servizio non risponde, lo span porta l'errore.
- **Span strumenti.** Comandi, connettori, modifiche al codice, azioni sul
  desktop e compiti diventano span figli dello span modello che li ha chiesti.
- **L'albero nell'interfaccia.** «apri» mostra la traccia come albero: radice,
  modello, strumenti, ognuno con i suoi numeri.

Nuova tabella `spans` e rotte `GET /api/traces` e `GET /api/traces/<id>`.

414 test, tutti verdi.

### La salute del lavoro, in un colpo

Costo, latenza, qualita' ed errori: quattro numeri che prima andavano cercati in
quattro posti diversi, ora stanno in una scheda sola («metrica»).

- **Rotta `/api/metrics`.** Riassunto (risposte, costo, latenza media, token),
  costo per giorno e per modello, voto medio per agente, tasso di errori del
  modello.
- **Grafici a barre** nell'interfaccia: costo per giorno, costo per modello,
  qualita' per agente, senza librerie esterne.
- **Avviso di latenza.** Nuova manopola «Avvisa se una risposta supera (ms)»:
  una singola chiamata lenta manda un avviso, una volta ogni pochi minuti per
  non fare rumore. Il tasso di errori arriva dalle tracce (`spans`).

419 test, tutti verdi.

### La conoscenza cerca per significato

La conoscenza si consultava solo per parole in comune; ora ogni pezzo porta un
**vettore** (embedding) e la ricerca e' **ibrida**: le parole contano, ma conta
anche il significato.

- **`embeddings.py`.** Vettori deterministici (n-grammi di caratteri con
  l'hashing trick): niente rete, niente chiavi, funziona ovunque Python funziona.
  Un modello vero si puo' agganciare con `embeddings.set_embedder`.
- **Ricerca ibrida.** `search(..., mode="ibrida"|"parole"|"vettore")`: ogni
  risultato dice da quale strada arriva. Un **rerank** riordina con un segnale
  piu' fine (copertura e frequenza delle parole).
- **Contesto completo.** `full_context()` inietta tutta la base, per quando e'
  piccola e conviene non filtrare.
- **UI.** La modale «conoscenza» ha il selettore di modalita', mostra la strada
  di ogni risultato e il bottone «contesto completo». Rotta
  `POST /api/knowledge/context`.

425 test, tutti verdi.

### I prompt hanno versioni, deploy e un playground

La libreria dei prompt era solo un taccuino: salvi una frase e la richiami.
Ora un prompt e' una risorsa viva.

- **Versioni.** Ogni prompt tiene la storia delle sue versioni (`prompt_versions`);
  salvarne una nuova la mette in uso, e si puo' **tornare indietro** a una
  versione precedente (rollback) senza perdere niente.
- **Metriche per versione.** Le prove fatte nel playground finiscono in
  `prompt_runs`, aggregate per versione: quante prove, latenza media, costo.
- **Playground.** `POST /api/playground` prova un prompt su un modello **senza
  creare un agente** ne' sporcare una chat; restituisce testo, latenza, token e
  costo, e registra la prova.
- **UI.** La modale «prompt» ha i bottoni **versioni** (storia + rollback) e
  **playground** (prova contro un agente esistente).

432 test, tutti verdi.

### Chiavi per utente, pin, esportazione e dettatura

Le quattro cose che mancano quando un hub comincia a servire una squadra.

- **Chiavi API per utente.** Niente piu' token unico condiviso: ogni utente crea
  le sue chiavi (`api_keys`) con uno **scope** (`all` oppure `read`, di sola
  lettura). Il token in chiaro si vede una sola volta; nel database resta solo
  l'hash. Rotta `POST /api/keys`.
- **Pin e tag.** Agenti e stanze si possono **fissare in alto** e taggare
  (`conversation_labels`); il pannello a sinistra li ordina e mostra la spilla.
- **Esportazione.** `POST /api/export` scrive le conversazioni in **JSON o CSV**,
  gia' ripulite da chiavi e token; la modale «esporta» scarica il file.
- **Dettatura (STT).** Come la lettura, su Windows con SAPI5 (`stt.py`): il
  pulsante 🎤 compare solo dove il riconoscimento c'e'.

442 test, tutti verdi.

### Estendibilita': variabili, JSON, webhook e OpenAPI

Le ultime quattro strade per non restare chiusi in se stessi.

- **Variabili dinamiche.** Nei prompt (istruzioni, ruolo, messaggi, nodi dei
  flussi) i segnaposto `{{CURRENT_DATE}}`, `{{USER_NAME}}`, `{{AGENT_NAME}}`,
  `{{PROJECT_DIR}}` e gli altri si risolvono al momento dell'uso (`templates.py`);
  quello che non si conosce resta com'e', senza rompere niente.
- **Structured output.** `structured.py` scrive lo schema nella richiesta e
  ritrova il primo oggetto JSON valido nella risposta, dovunque sia (corpo,
  blocco di codice, rumore intorno).
- **Webhook per i flussi.** `POST /api/workflows/<id>/trigger` avvia un flusso
  da fuori; il testo in ingresso arriva al flusso come `{{INPUT}}`.
- **Scoperta OpenAPI.** `openapi.py` ricava le operazioni di un servizio dalla
  sua specifica (metodo, percorso, parametri); `POST /api/openapi/discover`.

457 test, tutti verdi.

## 1.8.0 — 20 settembre 2026

### Via il vincolo «solo libreria standard»

Il progetto ora dichiara le proprie dipendenze in `pyproject.toml` invece di
vantarsi di non averne. Le uniche due richieste davvero sono `tiktoken` e
`cryptography`; il resto (Playwright per l'agente `browser`, `litellm` per altri
servizi) resta facoltativo e caricato solo quando serve.

- **Token contati, non stimati.** `tiktoken` al posto del rapporto caratteri
  per token: budget di contesto e tagli diventano precisi, con ritorno al
  rapporto quando `tiktoken` manca.
- **Chiavi cifrate anche fuori da Windows.** `cryptography` (Fernet) al posto
  della sola codifica base64: su macchine senza DPAPI i segreti non restano
  piu' in chiaro, e la chiave vive in `data/fernet.key`.
- **I poteri del computer sono accesi davvero.** `schermo`, `mouse` e
  `tastiera` erano gia' scritti ma non collegati: ora le azioni desktop in una
  risposta vengono eseguite dentro il Gate, le schermate arrivano al modello
  che sa riceverle, e il pannello non li dichiara piu' «non disponibili».


## 1.7.0 — 20 settembre 2026

### Nove cose che mancavano al lavoro di tutti i giorni

**Coda di compiti, sempre in vista.** Una striscia fissa in cima alla pagina,
sopra le tre colonne: c'e' in ogni schermata e si muove da sola. Ogni compito
aperto — da te dal campo a destra, o da un agente con un blocco ```compito```
dentro una risposta normale — compare subito, come ogni cambio di stato e ogni
chiusura, con un lampo su cio' che si e' mosso. Quattro stati (da fare, in
corso, fatta, bloccata), in cima quello che sta succedendo adesso e in fondo
quello che e' chiuso. Un clic su un compito lo fa avanzare. Nuovo potere
`compiti` nel pannello, acceso di suo.

**Riserva automatica.** A un agente si puo' indicare un altro come riserva:
se il servizio non risponde, il turno passa alla riserva nello stesso momento,
la sostituzione e' scritta nel registro firmato e il costo viene addebitato al
modello che ha risposto davvero, non a quello che e' caduto.

**Ricerca nelle conversazioni.** Due o tre parole e si ritrova la riga detta
settimane fa, in qualunque filo, con il pezzo di testo intorno e le parole
evidenziate; un clic e si e' dentro quella conversazione. Le parole si sommano:
chi cerca «errore chiave» vuole le righe che contengono tutte e due.

**Avvisi.** Quattro fatti soltanto — una missione finita, un permesso da dare,
la spesa vicina al tetto, un servizio caduto sulla riserva — compaiono in alto
a destra e, se metti un indirizzo nel pannello, partono anche come POST verso
di esso. L'avviso di spesa arriva **prima** del muro, all'ottanta per cento, e
una volta sola per soglia.

**Confronto affiancato.** La stessa domanda a piu' modelli, nello stesso
momento, le risposte una accanto all'altra mentre arrivano. La preferenza che
esprimi resta scritta e — questa e' la parte che conta — esce con il materiale
di addestramento come coppia gia' etichettata da te.

**Agenti su orario.** Ogni N minuti, oppure a un'ora fissa tutti i giorni. La
prossima partenza vive nel database, quindi sopravvive a un riavvio; le
partenze perse mentre il programma era spento non si recuperano, perche'
eseguire dieci volte di fila un compito orario dopo una notte di spegnimento fa
danni invece che recuperare. Chi parte da solo passa dai permessi come
chiunque altro, e se il freno e' tirato il motivo resta scritto accanto
all'orario.

**Ripresa dopo riavvio.** Una missione interrotta si riconosce dal filo — non
ha scritto la sua ultima riga — e riparte dallo stesso filo con un bottone
«riprendi»: le mosse gia' fatte restano fatte e il capo se le ritrova davanti
invece di ricominciare.

**Allegati.** File e immagini si trascinano nel campo del messaggio. Le
immagini viaggiano come immagini verso i modelli che sanno riceverle (blocco
`image` per Anthropic, `image_url` per i compatibili OpenAI); i file di testo
finiscono nel messaggio, che costa molto meno di una figura e si legge meglio.
I file stanno sul disco in `data/allegati/`, non dentro il database.

**Comando `valuta`.** Rifa' gli stessi compiti — presi da `valutazione.jsonl`,
o scritti da te — con piu' agenti, e stampa una tabella: risposte, falliti,
millisecondi medi, costo. Misura quello che si puo' misurare e lo dice: la
qualita' della risposta non e' fra i numeri, e il comando lo scrive in fondo
alla tabella invece di far finta.

349 test, tutti verdi. Coda, ricerca, avvisi, confronto e orari verificati
anche con un browser vero, a pagina aperta, per essere certi che
l'aggiornamento in diretta ci sia davvero.

## 1.6.0 — 20 settembre 2026

### La pagina parla la lingua di Ryzhuk AI

L'interfaccia e' stata rifatta sui token del design system del sito: base
dark-navy (`#03060B` → `#0A1220` → `#141F32`), fondo a gradiente radiale,
accento al neon cyan → bianco → arancio, testo `#EAF6FB` su grigio-azzurro
`#7488A3`. Tre caratteri, ognuno al suo posto: **Space Grotesk** per i titoli,
**Manrope** per il testo, **JetBrains Mono** per numeri, chip e codice.

- **Il lockup** riprende il logo: cristallo sfaccettato e nome con l'edge al
  neon.
- **Le carte** degli agenti sono quelle del sito — fondo `#0D1626`, bordo
  `#1B2A41`, raggio 16 — e quella attiva porta l'anello di luce cyan.
- **I pallini di stato** sono i punti-luce del design system: cyan acceso per
  pronto, oro pulsante per al lavoro, rosso per guasto.
- **Gli interruttori a tre stati** del pannello prendono il colore dal
  pericolo del potere: cyan, oro, arancio.
- **I messaggi** hanno un tono per tipo: carta per l'agente, superficie per te,
  cyan per il sistema, oro per gli esiti dei comandi, verde per i riassunti,
  rosso per gli errori; la traccia del ragionamento e' tratteggiata.
- **Bottoni, campi e chip** seguono il capitolato: primario col gradiente al
  neon su testo scuro, campi con il bordo che si accende in cyan al fuoco,
  chip a pillola in mono da 11px.

**Un difetto trovato rifacendo la grafica**: la classe `agent` valeva sia per
le schede dell'elenco sia per i messaggi degli agenti, che si ritrovavano
disegnati dentro una carta cliccabile. Ora la regola e' ristretta alla colonna.
Via anche il bordo viola a sinistra della traccia, che era l'unico residuo di
un'altra mano.

## 1.5.0 — 20 settembre 2026

### Il lavoro svolto diventa materiale per i modelli

Nuovo modulo `dataset.py`, comando `export-dataset`, scheda «materiale» nel
pannello. Quattro file in `data/dataset/`:

- `sft.jsonl` — domanda e risposta, con token e costo di ciascuna;
- `strumenti.jsonl` — domanda, chiamata, **risultato vero**, conclusione: le
  tracce incomplete vengono scartate, perche' chi chiama e poi tace non
  insegna niente;
- `preferenze.jsonl` — coppie etichettate dai fatti: la modifica che ha
  passato i test contro quella che li ha fatti fallire, la risposta riuscita
  contro l'errore che l'ha preceduta;
- `valutazione.jsonl` — compiti con esito verificabile, millisecondi e costo.

Ogni riga dichiara da quale agente, servizio e modello viene. I testi passano
da una ripulitura che toglie chiavi (`sk-…`), token esadecimali, intestazioni
`Bearer` e `X-Hub-Token`, indirizzi di posta. Accanto ai file, un
`MANIFESTO.md` con il contenuto, la provenienza e cosa ricordare prima di
usarlo.

- **Test: da 261 a 277**, fra cui: una chiave che non esce di casa, una traccia
  senza conclusione che viene scartata, un rifiuto tenuto ma marcato come
  fallito, e ogni riga verificata come JSON valido.

## 1.4.0 — 20 settembre 2026

### I file del progetto, con l'editor

Riquadro «file»: albero della cartella scelta nel pannello, editor per
qualunque estensione, salvataggio con Ctrl+S. I binari vengono dichiarati, non
rovinati; `data/` resta fuori anche da dentro.

**Si vede in tempo reale cosa scrivono le AI**: la cartella viene guardata a
intervalli e la pagina avvisa di ogni file creato, modificato o sparito. Con
«segui le modifiche» il file aperto si ricarica da solo. Il salvataggio
rifiuta di sovrascrivere un file cambiato dopo l'apertura — cioe' quello su cui
ha appena scritto un agente.

### Il registro firmato

`data/registro.log`: una riga per azione, aggiunta in fondo, mai riscritta.
Ogni riga porta l'impronta della precedente e una firma HMAC con chiave locale,
quindi **cambiare una parola obbliga a rifare tutte le righe successive** — e
il controllo dice a quale riga la catena si e' spezzata.

Chi ha agito e' sempre distinguibile: `operatore` oppure il nome dell'agente
con servizio e modello. Si legge dal pannello, scheda «firmato», con l'esito
del controllo e l'impronta di testa da annotare fuori dal computer. Non esiste
nessuna rotta per scriverci dentro.

Detto chiaro nel codice e nella documentazione: su un computer dove sei
amministratore nessun file e' immodificabile. La promessa e' la
**rilevabilita'**, non l'impossibilita'.

### Due difetti trovati dai test, entrambi veri

- **Due registri sullo stesso file** producevano una catena spezzata senza che
  nessuno avesse manomesso niente: ora un file ha un solo scrittore per
  processo, e chi scrive rilegge l'ultima riga se il file e' cresciuto senza
  di lui.
- **L'aiutante di test** creava tutti i database in `/tmp`, quindi ogni store
  condivideva lo stesso registro fra esecuzioni diverse. Ora ogni store ha la
  sua cartella.

### Misure

- Nuovi moduli `ledger.py` e `files.py`; rotte `/api/files*` e `/api/ledger*`;
  scheda «firmato» nel pannello; manopola «Cartella del progetto».
- **Test: da 239 a 261**, fra cui: una parola cambiata a meta' registro, una
  riga cancellata, una riga aggiunta a mano senza la chiave, un salvataggio
  che rifiuta di sovrascrivere il lavoro di un agente.

## 1.3.0 — 20 settembre 2026

### Il pannello di controllo

Tutti i poteri in un posto solo, con tre stati invece di due — **spento /
chiede / acceso** — validi sia in generale sia per singolo agente. Il terzo
stato e' il motivo di tutto: un potere si concede per questa volta senza
concederlo per sempre, e se nessuno risponde entro il tempo previsto l'azione
non avviene. Il silenzio non e' un si'.

- **Quattordici poteri** governabili: rispondere, ricordare, scriversi la
  memoria, riassumere il passato, usare la cache, parlare nelle stanze,
  dirigere missioni, creare agenti, usare i connettori, eseguire comandi,
  modificare il codice, piu' schermo, mouse e tastiera (dichiarati non ancora
  disponibili: un potere non implementato resta spento anche se lo accendi).
- **Otto limiti**: freno generale, tetto di spesa al giorno e per missione,
  attesa per le approvazioni, giri di stanza, mosse di missione, riprese per
  turno, budget di contesto.
- **Registro**: ogni azione che passa da un permesso viene scritta, compresi i
  rifiuti. Un registro di soli successi non serve a capire niente.
- **Freno d'emergenza** e spesa del giorno sempre in cima al pannello.
- **Un rifiuto non blocca**: torna all'agente come informazione, con il motivo,
  e lui prova un'altra strada.
- Nuovi moduli `permissions.py` e `gate.py`; comandi `panel`, `allow`,
  `set-limit`, `stop-all`, `audit`.

### Gli agenti modificano Ryzhuk OS

Con il permesso `codice`, un agente legge il proprio sorgente, propone
modifiche e lancia i test. Si lavora a proposte: una proposta mostra la
differenza e non tocca niente. All'applicazione: copia dell'originale,
scrittura, test — **e se i test non passano il file torna com'era da solo**.
Ogni modifica applicata si annulla con un pulsante.

Perimetro stretto: solo i file del progetto, mai `data/`, mai fuori dalla
cartella, e il testo da sostituire deve essere unico nel file.

Nuovo modulo `selfedit.py`, tabella `proposals`, scheda «codice» nel pannello.

### Misure

- **Test: da 205 a 239**, fra cui: il silenzio che vale come no, un potere non
  implementato che non si lascia accendere, una modifica che rompe i test e si
  annulla da sola, una proposta scritta su una versione vecchia che viene
  respinta.
- Incarico pronto per DeepSeek in `docs/INCARICO-DEEPSEEK-01-computer.md` per
  schermo, mouse e tastiera.

## 1.2.0 — 20 settembre 2026

### Connettori: Ryzhuk OS e' un client MCP

Configuri un server MCP una volta — comando, ambiente, cartella — decidi quali
agenti possono usarlo, e quegli agenti si ritrovano nel prompt il catalogo dei
suoi strumenti, con gli argomenti che ciascuno vuole. Lo chiamano con un
blocco ```strumento```, leggono il risultato e proseguono. Gli stessi server che
usi in Cursor o altrove, senza una riga di codice per ciascuno.

- **Dual-era.** Il protocollo ha cambiato forma: fino a `2025-11-25` si apriva
  una sessione con `initialize`, dalla `2026-07-28` non c'e' piu' handshake e
  ogni richiesta porta versione, identita' e capacita' nel campo `_meta`. Il
  client sonda con `server/discover` e ripiega su `initialize` quando davanti
  c'e' un server della vecchia scuola, ricordandosi l'esito finche' il processo
  vive. Provato contro due server veri, uno per era.
- **Il recinto e' lo stesso di sempre**: un connettore che non e' stato dato a
  quell'agente, o uno strumento che non e' nel suo elenco, tornano `RIFIUTATO`
  con il motivo. Un connettore che non parte compare nel catalogo come «non
  disponibile» invece di far fallire il turno in silenzio.
- **L'ambiente e' protetto come una chiave** (dentro c'e' quasi sempre un
  token): pagina e API ne mostrano solo i nomi.
- Nuovo modulo `connectors.py`, tabella `servers`, rotte `/api/servers` con
  `probe`, comandi `servers`, `server-add`, `server-tools`, `server-remove`,
  pannello «connettori» nella pagina e spunte per agente nella sua scheda. Il
  capo di una missione puo' assegnare alla squadra i connettori esistenti.
- **Bug trovato e corretto durante la prova dal vivo**: in `server-add`
  l'opzione `--command` finiva nella stessa variabile del nome del
  sottocomando, che quindi non veniva mai riconosciuto. Ora il test lo copre.
- **Test: da 183 a 205.**

## 1.1.0 — 20 settembre 2026

### Gli agenti lavorano

Un agente qualunque — anche uno via API, che prima sapeva solo scrivere — puo'
eseguire comandi dentro una risposta, leggerne l'esito e riprendere da li'.
Fino a tre riprese per turno, poi il turno finisce comunque.

Il recinto e' la funzione, non un accessorio: interruttore per singolo agente,
**cartella di lavoro obbligatoria**, elenco di prefissi consentiti, un solo
comando per riga (niente `&&`, `;`, pipe, ridirezioni, backtick), nessuna shell
di sistema — il comando parte come lista di argomenti — tempo massimo, e tutto
scritto nel filo, rifiuti compresi. Un comando fuori elenco torna all'agente
come `RIFIUTATO` con il motivo.

Nuovo modulo `tools.py`, sezione «Comandi» nella scheda dell'agente, e il capo
di una missione puo' equipaggiare la squadra solo se quella missione ha i
comandi abilitati.

- I giri multipli dello stesso turno vengono **contati insieme** nel conto:
  due chiamate al modello sono due chiamate, e la tabella dei costi le somma.
- **Test: da 163 a 183**, fra cui: una concatenazione che non passa, un `rm`
  fuori elenco che viene rifiutato mentre il file resta al suo posto, e un
  agente che esegue solo comandi fermato dal tetto delle riprese.

## 1.0.0 — 20 settembre 2026

Quattro cose che un gruppo di agenti al lavoro non puo' non avere: sapere
quanto costa, ricordare, non riscrivere il passato a ogni turno, e decidere da
solo chi parla.

### Il conto vero

- Nuovo modulo `pricing.py`: ogni risposta viene prezzata quando viene salvata
  e porta con se' **da dove viene il numero** — `dichiarato` dal servizio,
  `listino`, o `sconosciuto`. Un totale fatto di stime non passa per un totale
  fatto di ricevute.
- Listino datato. Tariffe della cache dove esistono, derivate dal
  moltiplicatore dove non sono pubblicate. **La finestra di sconto DeepSeek e'
  applicata all'ora del messaggio**, non a quella in cui guardi la tabella.
- I prezzi OpenRouter si scaricano dal servizio (`POST /api/pricing/refresh`):
  446 modelli alla prova, e per quelli nessuna copia locale che invecchia.
- `GET /api/costs`, comando `costs`, e nella pagina il pulsante «costi» con il
  conto per agente e per giorno. Le risposte senza prezzo sono contate a parte
  e dichiarate.

### Memoria

- Nuovo modulo `memory.py`, due livelli come nelle architetture che funzionano
  (MemGPT/Letta): **appunti** sempre nel prompt, **archivio** cercato per
  parole solo quando il discorso lo tocca.
- L'agente se li scrive da solo con un blocco ```memoria``` dentro una
  risposta normale; li vedi e li correggi nella sua scheda o da CLI.
- Ricerca con FTS5 quando SQLite ce l'ha, `LIKE` quando non c'e': niente che
  smetta di funzionare su una macchina diversa.

### Compattazione

- Oltre una certa taglia la parte vecchia viene riassunta invece che persa. Il
  riassunto tiene decisioni, vincoli, questioni aperte e dati precisi, e viene
  **datato nel punto del taglio**, cosi' la coda recente resta testuale e il
  filo resta leggibile per intero.
- Lo scrive l'agente indicato in `summarizer`, altrimenti chi sta per parlare.
  Se il riassunto fallisce, non succede niente: la conversazione prosegue
  intera.

### Chi parla dopo

- La modalita' `auto` di una stanza finalmente esiste: **`@nome` instrada** il
  turno a chi e' stato nominato. L'istruzione c'era dalla prima versione e
  nessuno la ascoltava.
- `FINE` su una riga da sola chiude la stanza. Il tetto di 12 turni resta.

### Misure

- **Test: da 119 a 163.**
- Nuovi moduli: `pricing.py`, `memory.py`. Il progetto resta senza dipendenze.

## 0.5.0 — 20 settembre 2026

### Il capo sceglie davvero, e il potere si concede davvero

- **Un agente terminal creato dal capo ora funziona.** Prima i parametri che
  chiedeva venivano ignorati: nasceva senza comando, quindi inutilizzabile.
  Ora puo' impostarli, da una lista consentita (`command`, `cwd`,
  `timeoutSeconds`, `streamJson`, `temperature`, `maxTokens`,
  `contextBudget`, `cache`, piu' i quattro del browser). Quello che chiede
  fuori lista viene scartato e il rifiuto gli viene comunicato: non puo'
  toccare la credenziale o l'attivazione passando dai parametri.
- **Un agente browser** creato senza url, selettori e profilo viene rifiutato
  invece di nascere rotto.
- **Elenco dei servizi attivi nel briefing**: per ogni chiave salvata, il
  servizio, l'id e i modelli disponibili; piu' i modelli che Ollama ha
  davvero installato, chiesti sul momento. Il capo e' istruito a mischiare i
  servizi quando conviene.
- **Un solo elenco di modelli** (`providers.CATALOG`), servito nello snapshot
  e usato dalla pagina: era proprio la doppia lista ad aver lasciato
  `deepseek-chat` nel modulo di creazione.
- **`GET /api/models`** risponde per tutti i servizi, non solo per Ollama.
- **Nel modulo «+ missione»**: i poteri concessi sono due spunte esplicite
  (comandi e browser) con scritto cosa comportano, e sotto si vede l'elenco
  dei servizi fra cui il capo potra' scegliere.
- **Lo stato dell'agente creato viene verificato** con `probe()` invece di
  essere dato per buono: se manca il modello o la chiave, il capo lo legge
  subito e puo' rimediare.
- **Test: da 111 a 119.**

## 0.4.0 — 20 settembre 2026

### Un agente puo' dirigere gli altri

Si affida un obiettivo a un agente — dalla pagina con «+ missione», da riga di
comando con `mission` — e quello si costruisce la squadra: sceglie i modelli
fra quelli per cui esiste una chiave, crea gli agenti con ruolo e capacita', li
mette in una stanza, li fa lavorare, legge il risultato e decide la mossa
successiva. Si ferma quando dichiara concluso il lavoro o quando finisce le
mosse.

Il capo agisce scrivendo un blocco JSON dentro una risposta normale, non con le
funzioni native di un servizio: cosi' qualunque agente puo' fare il capo, anche
uno da riga di comando o una sessione browser.

**I limiti sono la parte importante**, e non sono suggerimenti nel prompt: sono
controlli nel codice. Niente agenti `terminal` o `browser` se non abilitati a
mano per quella missione; nessun accesso alle chiavi, solo il loro id; nessuna
cancellazione, al massimo uno spegnimento; un tetto su agenti creabili, mosse e
giri di stanza. Ogni azione e ogni rifiuto sono scritti nel filo della
missione.

- Nuovo modulo `ryzhuk_os/mission.py`, rotta `POST /api/missions`, comando
  `mission` nella CLI, elenco delle missioni e modulo di avvio nella pagina.
- `Hub.ask()` e `Hub.room_turn_now()`: una domanda su un filo qualsiasi e un
  giro di stanza che si puo' attendere.
- Le missioni si leggono dai loro stessi fili: nessuna tabella nuova, nessuna
  verita' duplicata.
- **Test: da 83 a 111**, compreso un direttore finto sotto copione che assembla
  la squadra, la fa lavorare e chiude, e la prova che un capo a cui si chiede
  la shell si sente dire di no.

## 0.3.0 — 20 settembre 2026

Meno token a parita' di contesto. Nessuna informazione tolta agli agenti: si
paga meno lo stesso materiale.

- **Cache del prompt.** Il prompt viene costruito a blocchi che crescono solo
  in coda, con il punto di taglio sull'ultimo blocco stabile e la parte
  volatile dopo. Su Anthropic il `cache_control` e' esplicito (rilettura a
  0,1× l'input, cache di 5 minuti che si rinnova a ogni uso); DeepSeek e
  OpenRouter cachano da soli e ora il loro consuntivo viene letto e mostrato.
  Sotto i 4.000 caratteri non viene chiesta, e `--param cache=no` la disattiva.
- **Taglio del contesto a scatti.** Quando si sfora il budget si scende al 60%
  invece che al pelo: si taglia di rado e in profondita', cosi' l'inizio del
  prompt resta identico a lungo e la cache regge. Tagliare a ogni turno
  significava buttarla via a ogni turno.
- **Conteggio onesto.** `tokensIn` comprende ora anche cio' che e' arrivato
  dalla cache (era contesto comunque), e accanto compare quanto e' stato
  riletto invece che ripagato — per messaggio e in totale.
- **Colonna `cache_read`** aggiunta con una migrazione esplicita: un database
  della versione precedente viene aggiornato all'avvio senza perdere nulla.
- **Elenco modelli DeepSeek** aggiornato anche nella pagina: `deepseek-v4-pro`
  e `deepseek-flash`.
- **Test: da 67 a 83**, compresi due provider messi alla prova contro un
  servizio HTTP locale che registra il payload, e la proprieta' che rende la
  cache possibile — due turni consecutivi della stessa stanza devono iniziare
  con gli stessi identici blocchi.

## 0.2.0 — 20 settembre 2026

Irrobustimento della prima versione. Nessun cambiamento all'interfaccia: la
pagina, la CLI e l'API restano quelle di prima, tranne il comando `set`
aggiunto e il parametro `timeoutSeconds`.

### Sicurezza

- **Host validato su ogni richiesta, pagina compresa.** Ascoltare solo su
  `127.0.0.1` non difende dal DNS rebinding: un sito qualunque puo' far
  puntare il proprio dominio a `127.0.0.1` e parlare con il server. La pagina
  era servita senza token e conteneva il token, quindi bastava leggerla per
  ottenere le chiavi del banco. Ora ogni richiesta con `Host` diverso da
  `localhost`, `127.0.0.1` o `::1` riceve 403.

### Correttezza

- **Nessun osservatore resta indietro in silenzio.** Quando la coda di un
  ascoltatore SSE si riempiva, i delta venivano scartati senza avvisare
  nessuno e la pagina mostrava uno stato che non esisteva piu'. Ora la coda
  viene svuotata, il flusso chiuso, e il browser riapre ricevendo uno
  snapshot completo. Il server dichiara anche l'intervallo di riconnessione
  (`retry:`) come previsto dalla specifica SSE.
- **Contesto tagliato a token, non solo a numero di messaggi.** Trenta
  messaggi lunghi saturavano la finestra di un modello piccolo senza che
  nessuno se ne accorgesse. Ora c'e' un budget stimato (`CONTEXT_BUDGET`,
  sovrascrivibile per agente con `contextBudget`), si taglia dal piu'
  vecchio, l'ultimo messaggio resta sempre e in stanza la trascrizione
  dichiara di essere stata tagliata.
- **Le virgolette nei comandi.** `shlex` veniva usato con le regole di
  Windows ovunque; ora segue la piattaforma.

### Risorse

- **Niente piu' descrittori persi.** Ogni risposta di un agente `terminal`
  lasciava aperti stdin, stdout e stderr.
- **Un comando che non finisce viene ucciso** dopo `timeoutSeconds` (600 di
  default), sorvegliato da un watchdog: un processo muto non poteva essere
  fermato dal controllo fra una riga e l'altra.
- **I job finiti non restano in memoria**, e una stanza conclusa non lascia
  la propria bandiera nel dizionario delle catene attive.

### Database

- **WAL, `synchronous=NORMAL`, `busy_timeout`**: un lettore non aspetta piu'
  chi sta scrivendo, e la CLI puo' leggere mentre il server scrive.

### Interfaccia e strumenti

- **`ryzhuk_os.cli set`**: fino a ora la riga di comando sapeva creare un
  agente ma non modificarlo, mentre l'API lo permetteva. I parametri passati
  con `--param` si aggiungono a quelli esistenti e i numeri restano numeri.
- **Costo "non dichiarato"** al posto di `$0.000` quando il servizio non
  dichiara nulla, coerentemente con il resto del progetto.
- **Modello DeepSeek aggiornato** nell'esempio del README: `deepseek-v4-pro`
  (i modelli attuali sono `deepseek-v4-pro` e `deepseek-flash`).

### Test

Da zero a **67 test** con la sola libreria standard: store, prompt, provider
terminale, hub, stanze, API HTTP, flusso SSE e CLI, piu' un percorso completo
dalla chiamata HTTP alla riga scritta su SQLite.
