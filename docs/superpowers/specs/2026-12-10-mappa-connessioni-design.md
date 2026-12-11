# Mappa delle connessioni — spec di design (10/12/2026)

Stato: **approvata dal capo l'11/12/2026**. Nessuna domanda aperta; le decisioni del 10/12/2026 sono nella sezione 12. Fase 3 del flusso (solo documenti, niente codice). Fonte dell'elenco dei nodi: `docs/superpowers/specs/2026-12-09-progetti-uscite.md` (A1-A9, B1-B13; B7 tolta).

Correzioni dell'11/12/2026 (approvate dal capo l'11/12/2026)
- B7 (webhook degli eventi) tolta: `events.py` non esiste, uscita «TOLTA (G1)» nella tabella delle uscite.
- `mappa_lettura`: capacità nuova (ON, con `is_admin`); «nessun nuovo permesso» diventa «nessun permesso che chieda ok».

## 1. Scopo e scelte del capo

Richiesta del capo (10/12/2026): una pagina della plancia con **RyzhukOS al centro** e i **punti di collegamento esterni attorno**, uniti da linee (anche nodo-nodo, aspetto «rete neurale»); **sopra ogni linea la velocità ↑/↓**; **al passaggio del mouse**: cosa esce, cosa entra, byte, valori redatti, ultimo contatto, latenza, errori, spesa, modulo da cui passa.

Anteprima approvata come idea: <https://claude.ai/artifact/1ayLoqyV6CpChWtEADYzCf>. A parole: sfondo scuro; al centro un nodo grande «RyzhukOS»; attorno, in cerchio, i nodi esterni (provider, Ollama locale, connettori, Telegram, webhook, ...) più piccoli, con la sigla e il nome; da ogni nodo una linea verso il centro e alcune linee tra nodi vicini che dicono «questi due parlano tra loro attraverso di noi» (aspetto di rete neurale). Le linee in **uscita** sono **viola** (`#C4B5FD`), quelle in **entrata** **ciano** (`#3DDCFF`), e hanno **spessore proporzionale al traffico** (più byte al secondo, linea più spessa); sopra ogni linea una piccola etichetta con le velocità, **↑** in uscita e **↓** in entrata (per esempio «↑ 1,2 kB/s ↓ 38 kB/s»). I nodi **spenti** (collegamento non configurato o fermo) sono **grigi** e le loro linee tratteggiate e sottili. Al passaggio del mouse su un nodo o su una linea si apre un **pannello di dettaglio** con i campi sopra.

Cosa significa «valori redatti»: il **numero** di valori sensibili tolti dal filtro d'uscita (`egress.py:outbound`) nelle richieste verso quel nodo. Si conta, **non si mostra mai** il valore tolto né il testo.

Scelta consolidata: **nessuna libreria grafica nuova**: SVG scritto a mano in `ryzhuk_os/web/` (come il resto della plancia, che è un solo `index.html` con la sua cartella `vendor/`).

Valore (uso personale): alto per il capo, che oggi non vede dove escono i dati; costo medio, perché i contatori in entrata non esistono. Fuori scopo: blocco del traffico dalla mappa (la mappa **osserva**, non decide: i permessi restano al gate), uso da telefono, storico di mesi.

## 2. Cosa esiste già e cosa manca

Tutti i riferimenti verificati su `main` il 10/12/2026.

| Pezzo | Dove | Fa | Manca |
|---|---|---|---|
| Filtro d'uscita | `ryzhuk_os/egress.py:outbound` (`:559`); log `LOG.info("uscita verso %s: %d byte riservati tolti")` | toglie segreti e credenziali dal testo verso un destinatario (`dest`) | **non conta niente**: la quantità tolta resta una variabile locale e va solo nel log; non restituisce i byte del testo uscito; non vede le risposte |
| Elenco delle uscite | `docs/superpowers/specs/2026-12-09-progetti-uscite.md`, tabelle A (`A1-A9`) e B (`B1-B13`), elenco delle primitive (`PRIMITIVE`) e scansione `tests/scansione_uscite.py` | 21 uscite con contenuto (B7 è «TOLTA (G1)»), punto per punto e a quale funzione appartengono; la scansione fa fallire ogni nuova riga non classificata | le righe riportano numeri di riga che si spostano: la mappa usa **ID e nome della funzione**, non la riga |
| Invio ai modelli | `providers.py:run` (`:1183`), `_open` (`:298`), `_terminal` (`:915`), `_browser` (`:1068`), `ollama_quick_test` (`:1241`) | A1-A4 | contatori di byte e latenza in entrata |
| Altri invii | `connectors.py:Connector._send` (`:178`), `HttpConnector._request` (`:322`); `mcp_server.py:dispatch` (`:219`); `assistant_proxy.py:forward` (`:264`), `open_event_stream` (`:323`); `channels.py:Telegram._call` (`:62`); `alerts.py:send`/`_email` (`:46`, `:94`), `notify` (`:124`); `telemetry.py:export` (`:134`); `a2a.py:send_message` (`:61`); `tools.py:run` (`:269`); `hub.py:run_terminal` (`:956`); `desktop.py:execute` (`:932`); `sso.py:exchange` (`:162`); `completion.py:fim_suggestions` (`:111`); `embeddings.py` (`:142`, `:168`); `role_eval.py:default_ask` (`:327`); `model_lab/eval_golden.py:ask_ollama` (`:48`) | B1-B6, B8-B13, A5-A9 | nessun contatore in entrata, nessuna latenza, nessun conteggio degli errori per nodo |
| Rete sicura | `safe_http.py:post` (`:65`), `get` (`:82`) | fetch di URL non fidati | nessun contatore |
| Spesa | `ledger.py:write_cost` (`:184`), `spent_since` (`:214`); `cost_governor.py:guard` (`:392`), `settle` (`:511`) | voci di costo con `provider` e `model` | legame «voce di costo → nodo» (si fa dal campo `provider` della voce, sezione 4) |
| Flusso dal vivo | `server.py:_events` (`:6111`), `SUBSCRIBERS` (`:245`), `snapshot` (`:429`) | eventi alla plancia con riconnessione | evento `connections.tick` |
| Pagina | `web/index.html`: menu `#menuVoci` (`:1296`), `renderMenu` (`:7816`) | pagine della plancia | la pagina «Mappa» |
| Chi è il capo | `server.py:is_admin` (`:366`) | solo l'amministratore vede la mappa | niente |

La lettura reale di byte e latenza **non esiste** in nessuno di questi punti: è il lavoro nuovo (sezione 4).

## 3. I nodi (dalla tabella delle uscite)

Un **nodo** è un punto di collegamento esterno, non un'uscita del codice: più uscite del codice possono finire nello stesso nodo (per esempio A1, A2 e A3 verso lo stesso provider). Una tabella **unica** nel codice, `ryzhuk_os/connection_nodes.py`, dichiara per ogni nodo `node_id`, nome, gruppo, le uscite della tabella (`A1`…`B13`) che lo alimentano e come si sa se è «acceso». La tabella **non nasce a mano**: un test confronta gli ID `A*`/`B*` della tabella del progetto con quelli dichiarati qui e fallisce se un'uscita nuova non ha nodo (stesso meccanismo di `tests/scansione_uscite.py`).

| Nodo | Gruppo | Uscite (tabella) | Acceso quando |
|---|---|---|---|
| Provider con chiave (uno per provider: Anthropic, OpenAI, DeepSeek, Together, …) | Modelli | A1 (`run`, quando il provider della chiamata ha una chiave), A5 (FIM), A6 (embedding remoto) | c'è una chiave collegata (`store.credentials()`) |
| Ollama locale | Modelli | A1 (quando il provider della chiamata è `ollama`), A4, A7, A8, A9 | ultimo contatto e ultimo esito registrati dal misuratore (`done`), o cache aggiornata dal lavoro esistente: **nessuna chiamata di rete** (`providers.installed_models`, `:1223`, fa `httpx.get` su `/api/tags`, `:1233-1235`: non si usa in `node_state()`) |
| Agenti CLI e browser | Agenti | A2, A3 | un agente `terminal` o `browser` è configurato |
| Connettori MCP (uno per server) | Strumenti | B1 (processo), B2 (HTTP) | il connettore è avviato |
| Server MCP di RyzhukOS (chi ci chiama da fuori) | Strumenti | B3 | ci sono richieste da fuori |
| Assistente locale | Locale | B4 (solo `127.0.0.1`) | il processo risponde |
| Telegram | Canali | B5 | token e canale configurati |
| Avvisi (webhook, ntfy, Pushover, posta) | Canali | B6 | almeno un canale di avviso |
| Telemetria OTLP | Osservabilità | B8 | endpoint configurato |
| Agenti A2A | Agenti | B9 | una carta A2A salvata |
| Shell e comandi degli agenti | Locale | B10, B11 | un terminale o comando in corso (rete libera se non c'è recinto: è proprio il tipo di uscita da mostrare) |
| Desktop (mouse e tastiera) | Locale | B12 | permessi `mouse`/`tastiera` non spenti |
| Accesso SSO | Servizi | B13 | SSO configurato |

I **gruppi** servono alla disposizione (sezione 7): modelli in alto, agenti e strumenti a lato, canali in basso, locale a sinistra. Le **linee nodo-nodo** si disegnano solo dove c'è un legame reale nei dati (decisione del capo, 10/12/2026): due nodi sono uniti se una stessa richiesta li attraversa davvero in sequenza, non per decorazione. La catena nasce in un punto preciso: `hub.py:1158`, subito dopo `connector.call`, si chiama `meter.chain(nodo del connettore, nodo del provider dell'agente)`; il gancio è in MC3a (sezione 11). Le linee decorative sono vietate: ogni linea ha un contatore dietro.

**Relazione uscita → nodi.** Un'uscita può alimentare più nodi: il nodo si risolve **dal punto di chiamata** (per A1, dal provider della chiamata). A2 e A3 stanno solo nel nodo «Agenti CLI e browser». Ogni ID ha almeno un nodo e una regola di risoluzione scritta nella tabella.

Le uscite **C** (sole letture), **D** (senza chiamanti) ed **E** (processi locali senza rete) restano fuori dalla mappa, come nella tabella delle uscite; una riga in più nella tabella (nuova uscita) senza nodo fa fallire il test.

## 4. Fonte dei dati e contatori

Contratti: `ryzhuk_os/contracts/connection_map.py` e `schemas/contracts/connection-map.schema.json` (come gli altri file di `schemas/contracts/`); test in `tests/contracts/`; registro in `.cline/memory/contract-registry.md` e `scripts/verify_contract_registry.py`.

**Regola d'oro: la mappa conosce solo destinazione, direzione, quantità e tempo. Mai il valore, mai il testo, mai l'indirizzo completo.** Un indirizzo può portare un segreto (il token del bot di Telegram sta nel percorso, `channels.py:62`): quindi la destinazione si risolve in un `node_id` della tabella dei nodi **dal punto di chiamata**, non dall'URL; se un URL non è in tabella il nodo è «sconosciuto» (contorno tratteggiato grigio `#2B3D50` più la sigla «?», senza un colore proprio; con id opaco `unknown-<n>` sull'evento e su `/events`, e il solo dominio registrabile (eTLD+1, visibile solo nelle rotte admin `GET /api/connessioni*`, calcolato con la Public Suffix List copiata come file di dati nel pacchetto e un parser minimo, senza libreria nuova: sezione 4) e non il nome host intero, che può contenere identificativi di tunnel o webhook; senza percorso né parametri) e il test di scansione lo segnala.

**Misuratore** nuovo: `ryzhuk_os/connection_meter.py`, un solo oggetto in memoria con una piccola API:
- `sent(node, module, nbytes, redacted=0)`: byte usciti dopo il filtro, quanti valori ha tolto il filtro;
- `received(node, module, nbytes)`: byte entrati;
- `done(node, module, ok, ms, error_kind="")`: fine della richiesta, durata in millisecondi, tipo di errore (`timeout`, `rifiutato`, `rete`, `http_4xx`, `http_5xx`; mai il messaggio);
- `chain(node_from, node_to)`: la richiesta passa da un nodo all'altro.
Contatori a **secchi di 1 secondo** nella RAM per gli ultimi 15 minuti (per le velocità ↑/↓ e il grafico minimo del pannello) e **totali per ora** salvati nello `Store` in una tabella `connection_totals(node, hour, bytes_out, bytes_in, calls, errors, redacted, cost_eur)`: numeri soltanto. Il misuratore non scrive nel ledger firmato (non è un evento di sicurezza) e **non può bloccare mai** una chiamata: ogni funzione è in un `try`, un errore del misuratore si ignora e si conta (`meter_errors`). Nessun lock tenuto durante la rete.

**In uscita** (esiste in parte). `egress.outbound` (`egress.py:559`) non cambia firma: si aggiunge un **accumulatore per thread aperto dal punto di invio** (`with egress.count_redactions() as c:` … `meter.sent(..., redacted=c.n)`), **mai azzerato da `outbound`**: `run` chiama `outbound` per `system` e per ogni messaggio (`providers.py:1198-1199`) e `map_strings` per ogni stringa, quindi un contatore azzerato a ogni chiamata perderebbe i conteggi. Conta quanti valori sono tolti (il `removed` oggi solo nel log, in byte). I **byte** sono quelli del testo **già uscito dal filtro** (`len(out.encode())`), misurati nel punto di invio (`_open`, `Connector._send`, …) dove si sa che la richiesta parte davvero, non dentro `outbound`, che può essere chiamato più volte per la stessa richiesta (sistema e messaggi) o per una prova a vuoto.

**In entrata** (manca ovunque). Per ogni punto di invio della tabella delle uscite si aggiunge **un solo gancio** sul ritorno, con lo stesso nodo dell'invio:
- risposte HTTP: `providers._open` (`:298`), `safe_http.post`/`get` (`:65`, `:82`), `HttpConnector._request` (`:322`), `assistant_proxy.forward` (`:264`), `a2a.send_message` (`:61`), `telemetry.export` (`:134`), `sso.exchange` (`:162`), `alerts.send` (`:46`), `channels.Telegram._call` (`:62`): `received` con la lunghezza del corpo (o dei pezzi del flusso man mano) e `done` con il tempo e l'esito;
- flussi: `providers.run` in streaming e `assistant_proxy.open_event_stream` (`:323`): `received` a ogni pezzo, senza copiare il testo;
- processi: `Connector._send` (`:178`) e le sue risposte sullo stdout; `tools.run` (`:269`), `hub.run_terminal` (`:956`) e i terminali: byte letti dal processo;
- chi ci chiama da fuori: `mcp_server.dispatch` (`:219`): `received` = corpo della richiesta, `sent` = risposta (nodo «Server MCP»);
- Ollama: le risposte di `providers._open` (`:298`) e di `embeddings` (`:142`, `:168`).
Il gancio è un **adattatore** (`meter.wrap_response(node, module, response)`), mai copia del contenuto: conta e passa. I punti con risposta già letta a blocchi contano la lunghezza e basta.

**Spesa per nodo** (nel riquadro di dettaglio, **non** sull'etichetta della linea: decisione del capo, 10/12/2026). Non è un contatore nuovo: si legge dal registro firmato: ogni voce di costo ha `prov` (`ledger.py:197`); la nuova `Ledger.spent_by_provider(since)`, accanto a `Ledger.spent_since` (`ledger.py:214`) e sulla stessa lettura incrementale (`_scan_costs`, `ledger.py:237`), somma per provider; il nodo prende il suo provider e si somma per mese (stessa fonte del contatore della chat rapida, spec `2026-12-10-chat-rapida-design.md`). La tabella `cost_ledger` non è scritta da nessuno (solo letta in `grafica_api.py:288`) e non si usa.

**Modulo da cui passa**: ogni gancio dichiara il nome del modulo (`providers`, `connectors`, `channels`, …) come costante; è un'etichetta fissa, non un percorso di file.

**Accesi/spenti.** La funzione `node_state()` per nodo legge dal `Store`, da `connectors.get` e dall'ultimo `done()` del misuratore (ultimo contatto e ultimo esito) **senza nessuna chiamata di rete**, nemmeno `providers.installed_models` (`providers.py:1223`) né `providers.installed_models_detailed` (`providers.py:1228`, `httpx.get` con timeout 3 s alla riga 1235; chiamanti diretti `dashboard.py:75`, `server.py:181`, `server.py:3931`, oltre a `installed_models` stessa, `providers.py:1225`): accesso = configurato; il «colore» (viola in uscita, ciano in entrata, sezione 7) è del traffico, il grigio è «spento».

## 5. API e rotte

Modulo `connection_map.py` (servizio) e rotte sottili in `server.py`, **solo del capo** (`is_admin`, `server.py:366`); le funzioni del servizio prendono `actor` come negli altri servizi.

| Rotta | Risposta |
|---|---|
| `GET /api/connessioni` | grafo: nodi (id, nome, gruppo, acceso, ultimo contatto), archi (da, a, direzione, velocità ↑/↓ negli ultimi 5 s, totale byte), catene |
| `GET /api/connessioni/<nodo>` | dettaglio: cosa esce (tipi e quantità, mai testo), cosa entra, byte totali oggi e nel mese, valori redatti (numero), ultimo contatto, latenza (mediana e p95 degli ultimi 15 min), errori per tipo, spesa del mese, moduli da cui passa |
| `GET /api/connessioni/<nodo>/serie` | serie a secchi (minuto, ora) per il piccolo grafico del pannello |

Evento dal vivo `connections.tick` sul flusso esistente (`server.py:_events`, `:6111`), **un messaggio ogni 2 secondi** solo se almeno un nodo è cambiato, con i soli archi cambiati; la pagina non fa polling. `server.publish` (`server.py:263`) manda a tutti i `SUBSCRIBERS` (`:245`), anche non amministratori: **scelta, il tick non porta valori sensibili**. Porta solo numeri (byte, conteggi) e id di nodo, come tutta la mappa (l'id di un nodo sconosciuto è opaco, `unknown-<n>`: il dominio non esce mai da `GET /api/connessioni*`, solo admin) (regola d'oro), e parte solo dopo un `GET /api/connessioni` recente (meno di 30 s) di un admin; senza quel `GET` non si compone nessun tick. Motivo: un SSE dedicato con `is_admin` obbligherebbe a toccare `server.py` più del necessario, mentre numeri e id di nodo non rivelano nulla oltre al fatto che il traffico c'è; l'abbonato non admin può quindi vedere il tick quando un admin ha la pagina aperta, ma mai altro. Errori in italiano con codice stabile.

**Cosa può vedere il pannello (privacy).** «Cosa esce» è una **descrizione fissa per tipo di uscita** (per esempio «prompt e messaggi della conversazione», «argomenti degli strumenti», «testo degli avvisi»), scritta nella tabella dei nodi a partire dalla colonna «Contenuto» della tabella delle uscite, mai il contenuto vero; accanto i **byte** e il **numero di valori redatti**. L'«ultimo contatto» è un'ora, la latenza un numero, l'errore un tipo: nessun testo libero entra nel pannello. Un test (criterio 11) lo prova con un segreto finto.

## 6. Permessi, gate, registro e rischi

- **Sola lettura e solo osservazione.** La mappa non ha pulsanti che cambiano permessi o bloccano canali; per agire il capo va alle pagine esistenti (permessi, connettori). Così non c'è nulla da far passare da `Gate` e nessun permesso che chieda ok: capacità nuova `mappa_lettura` (da creare in `ryzhuk_os/permissions.py`), `default=ON`, solo per l'amministratore (`is_admin`).
- **Il misuratore non apre la rete e non decide.** Non c'è modo che un contatore rifiuti o ritardi una chiamata (sezione 4); in caso di errore del misuratore la chiamata prosegue.
- **Rischio: il pannello come canale di fuga.** Una mappa che mostra testo diventa essa stessa una vista dei segreti. Per questo solo numeri, tipi ed etichette fisse; nessun URL con percorso; nessun nome di file; i nomi dei connettori vengono dalla configurazione (già nota al capo) e non dal traffico.
- **Rischio: costo di CPU.** I ganci stanno sul percorso di ogni chiamata. Budget: ogni gancio fa un'aggiunta a un contatore protetto da un piccolo lock a sé (mai lo stesso del `Store`) e basta; un test misura 10.000 chiamate finte entro la soglia del criterio 17.
- **Limite dichiarato.** Le CLI di agenti esterni che escono da sole (tunnel TLS, spec ambienti-sessioni sezione 5.1 punto 3) **non passano dai nostri ganci**: la mappa non le vede. Quando AS3b sarà fatto, il proxy di uscita contribuirà con host e byte (`meter.sent`/`received` dal proxy); fino ad allora il nodo «Agenti CLI e browser» segna «traffico della CLI non misurabile» e il capo lo vede scritto, non lo trova a zero. Lo stesso per il browser pilotato (A3) e per le uscite dei terminali sull'host: si vede il comando, non il traffico che ne nasce.
- **Registro.** Nessuna riga nel registro firmato per le letture della mappa; la mappa non produce eventi di sicurezza.

### 6.1 Dati, percorsi e controlli (privacy)

| Dato | Percorso nel codice | Controllo | Criterio |
|---|---|---|---|
| Byte e conteggi (usciti, entrati, valori redatti) | ganci su `providers._open` (`:298`), `Connector._send` (`:178`), ecc. (sezione 4) → `connection_meter` (nuovo, verificato in MC1); conteggio redazioni da `egress.outbound` (`egress.py:559`) | solo numeri; mai valore né testo; il misuratore non blocca | 3, 8, 11 |
| Nome host sconosciuto | punto di chiamata → nodo «sconosciuto» → `GET /api/connessioni*` (admin) e `/events` (tutti) | eTLD+1 solo nelle rotte admin; su `/events` e nel tick id opaco `unknown-<n>`; mai percorso, parametri o nome host intero | 11, 12, 14 |
| `connection_totals` | tabella nello `Store` (`store.py`, nuova in MC1) | colonne solo numeriche e id di nodo | 11, 18 |
| Evento `connections.tick` | `server.publish` (`server.py:263`) → tutti gli abbonati di `/events`, che controlla solo host e `TOKEN`, non `is_admin` | parte solo dopo un `GET /api/connessioni` recente di un admin; porta solo numeri e id di nodo (opaco `unknown-<n>` per gli sconosciuti), quindi può arrivare anche a non admin senza rivelare nulla | 11, 14 |
| Spesa per nodo | `Ledger.write_cost` (`ledger.py:184`, campo `prov` `:197`) → registro firmato → `Ledger.spent_by_provider` (nuova, accanto a `spent_since`, `ledger.py:214`) | solo importi e identificativi; letta nel riquadro di dettaglio | 6, 11 |

## 7. Interfaccia

Pagina «Mappa» nel menu (`web/index.html:1296`, `renderMenu` `:7816`); HTML, CSS e JS a mano nello stesso file; **nessuna libreria**.
- **Disegno SVG a mano**: un `<svg viewBox>` che si adatta alla finestra; il nodo centrale al centro; i nodi esterni su un cerchio, ordinati per gruppo (modelli in alto, strumenti e agenti a lato, canali in basso, locale a sinistra); le linee sono `<path>` curve; lo spessore va da 1 a 8 px con scala logaritmica sui byte al secondo degli ultimi 5 s, con una soglia minima visibile (una linea ferma ma accesa resta sottile, non sparisce); viola in uscita (`#C4B5FD`), ciano in entrata (`#3DDCFF`), grigio (`#2B3D50`) per i nodi spenti e per le linee senza traffico. Le due direzioni di un nodo sono **due linee affiancate** (una viola, una ciano), non una linea sola di due colori.
- **Animazione**: vedi lo stile qui sotto (particelle sulle linee con traffico recente); con `prefers-reduced-motion` niente animazione, restano spessore, cifre e forme.
- **Stile hi-tech (decisione del capo 9.1, 10/12/2026; anteprima v3 approvata: <https://claude.ai/artifact/1ayLoqyV6CpChWtEADYzCf>, colori presi dalle sue variabili CSS) - requisito.** Tema scuro quasi nero, testo chiaro, accenti netti, cifre in carattere monospace. Regola madre: **ogni effetto ha un trigger** (traffico, richiesta, errore, hover, clic) **e una voce nella legenda**; **a riposo niente si muove**, mai luci senza motivo. Colori: uscita viola `#C4B5FD`, entrata ciano `#3DDCFF`, degradato `#FFB949`, errore e fallito rosso `#FF5C5C`, spento grigio `#2B3D50`; non sono l'unico segnale (cerchio contro rombo, ↑/↓, stile del tratto). Questi codici esadecimali sono quelli che i test leggono nel DOM; l'anteprima v3 non è leggibile da questa sessione, quindi non sono verificati su di essa: li controlla il capo.
  - **Particelle:** la curva volume → particelle emesse per tick è copiata da Vizceral, `src/base/connectionView.js` (letto il 10/12/2026 dal file raw su GitHub, commit `85af133` di `master`) righe 148-163 (`interpolateY`, `mapVolume`), 165-190 (`mapVolumesToReleasesPerTick`; con volume ≤ 0 nessuna particella, `:170-172`) e 376-403 (`updateVolume`, `rateMap`: il punto `[10, secondsPerReleaseToReleasesPerTick(5)]` a `:394` vale `(1/5)/60 = 1/(5·60)` per tick; lega il volume alle particelle emesse per tick, non alla velocità) (Netflix, **Apache-2.0**; riga di provenienza `# Adattato da Netflix/vizceral src/base/connectionView.js (Apache-2.0)` nel codice e in `THIRD_PARTY_NOTICES.md`). Al massimo **12 particelle per linea**; si muovono solo se la linea ha avuto traffico negli **ultimi 5 s**.
  - **Errori:** una richiesta fallita è un **rombo rosso** (le riuscite sono cerchi). Soglie come Kiali: nodo/linea **degradato** con errori >0%, **fallito** da 10%; **nessun giudizio sotto 20 richieste** nella finestra (resta neutro; il 20 è una scelta di questa spec, non un valore di Kiali: basta a non colorare di rosso un nodo per 1 errore su 3 richieste).
  - **Anello segmentato per nodo:** tre archi proporzionali, riusciti, lenti, errori. **Lenta** = latenza maggiore di **2000 ms** (costante `SLOW_MS`): oltre 2 s la risposta si nota a occhio, ed è sotto il timeout di 3 s con cui si interroga Ollama (`providers.py:1235`), così una chiamata che sta per scadere non resta tra le «riuscite» normali. **Gli errori hanno la precedenza:** lente = riuscite con latenza maggiore di `SLOW_MS`; una richiesta lenta e fallita conta come errore (rombo rosso `#FF5C5C`), non come lenta.
  - **Zoom e dettaglio:** zoom con la rotella e pulsanti **+/−**; **tre livelli di dettaglio** (solo nodi; nodi e cifre; nodi, cifre e particelle ed etichette).
  - **Comandi e accessibilità:** pulsante **«Pausa dal vivo»** (congela disegno e cifre senza fermare la raccolta), **legenda** sempre raggiungibile, uso completo da **tastiera** (frecce tra i nodi, Invio per fissare il pannello, `+`/`−` per lo zoom, Esc per chiudere), `prefers-reduced-motion` rispettato, e per le CLI esterne la scritta **«non misurabile»** al posto di numeri inventati.
- **Etichette** sopra ogni linea: «↑ x/s ↓ y/s» in byte, kB o MB al secondo.
- **Pannello di dettaglio** al passaggio del mouse (e al focus da tastiera, e al tocco): si apre accanto al nodo o alla linea con cosa esce, cosa entra, byte (oggi e mese), valori redatti, ultimo contatto, latenza, errori, spesa, modulo da cui passa; un pulsante per fissare il pannello (il mouse può uscire dal nodo).
- **Aggiornamento** dal flusso eventi: la pagina aggiorna solo gli archi cambiati; senza connessione al flusso mostra «dati fermi alle HH:MM».
- **Accessibilità**: ogni nodo è un elemento focalizzabile con `aria-label` («Anthropic, acceso, in uscita 1,2 kB/s»), i colori non sono l'unico segnale (direzione anche con ↑/↓ e stile del tratto), tabella equivalente sotto il disegno («Vista elenco») con le stesse cifre per chi non vede il grafico.
- **Tanti nodi**: oltre 20 nodi il cerchio diventa a due anelli; i nodi spenti si possono nascondere con un interruttore.

## 8. Costi, prestazioni, dati

La mappa non costa denaro. Memoria: al massimo `nodi × 900 secchi × 6 numeri` (circa 1 MB con 20 nodi). Archiviazione: `connection_totals`, una riga per nodo e ora, conservata **90 giorni** (decisione del capo, 10/12/2026) e poi tolta da una pulizia all'avvio. Nessun contenuto dei messaggi in nessuna tabella.

## 9. Criteri di accettazione (offline: trasporto finto, orologio finto, nessuna rete)

1. I contratti fanno andata e ritorno e passano lo schema; gli esempi non validi no.
2. **Nodi dalla tabella:** ogni ID `A1-A9`, `B1-B6` e `B8-B13` della tabella delle uscite (B7, «TOLTA (G1)», è esclusa) compare in **almeno un nodo** di `connection_nodes.py`, con la regola di risoluzione scritta (A1: nodo dal provider della chiamata); una riga finta `A99` senza nodo fa fallire il test.
3. **Uscita:** una chiamata finta a `providers.run` con trasporto finto aumenta `bytes_out` del nodo del provider di `len(testo filtrato)`; i valori redatti contano il numero di segreti finti tolti, non i loro byte: con 2 segreti, uno in `system` e uno nei messaggi, il conteggio è 2 (l'accumulatore non si azzera a ogni `outbound`).
4. **Entrata:** la risposta finta (corpo di N byte, anche a pezzi) aumenta `bytes_in` di N; vale per ogni punto di gancio della sezione 4 (un test parametrizzato per gancio, trasporto finto).
5. **Latenza ed errori:** con orologio finto, `done` calcola i millisecondi; un timeout finto, un 500 finto e un rifiuto sono contati per tipo; la mediana e il p95 sono quelli attesi.
6. **Spesa:** prova rossa: oggi `Ledger.spent_by_provider` non esiste; con una voce di costo scritta con `Ledger.write_cost` (non nella tabella `cost_ledger`) la spesa del nodo è diversa da 0; le voci di costo finte per `provider` si sommano nel nodo giusto e nel mese giusto, in euro (cambio finto 1,25).
7. **Velocità:** con byte finti su secchi di 1 s, la velocità ↑/↓ negli ultimi 5 s è quella attesa; dopo 15 minuti i secchi vecchi spariscono.
8. **Il misuratore non blocca:** un `meter.sent` che alza un'eccezione finta non cambia la risposta della chiamata; `meter_errors` sale.
9. **Il misuratore non apre la rete e non tiene lock durante la chiamata** (test con spie sul lock del `Store` e su `socket`).
10. **Nodi spenti:** un connettore non avviato, Ollama spento e un canale senza token risultano `acceso=false` senza nessuna chiamata di rete (socket finto e `httpx` finto: zero connessioni; né `installed_models` né `installed_models_detailed` sono chiamate da `node_state()`).
11. **Privacy:** con un segreto finto nel prompt e nell'URL, nessuna risposta di `/api/connessioni*`, nessuna tabella `connection_totals` e nessun evento `connections.tick` contiene il segreto, il testo, un percorso d'URL o un nome di file; il Telegram con token nel percorso è un nodo «Telegram», senza token.
12. **Host sconosciuto:** una richiesta a un host non in tabella crea un nodo «sconosciuto» con id opaco `unknown-<n>` e, solo nelle rotte admin `GET /api/connessioni*`, il dominio registrabile (eTLD+1); il parser dà `example.co.uk` per `a.b.example.co.uk`, `example.com` per `x.example.com`, e un nome host intero con identificativo di tunnel non compare; il file `.dat` sta in `ryzhuk_os/data_files/public_suffix_list.dat` e il glob `"data_files/*.dat"` è aggiunto a `package-data` di `pyproject.toml:43`: un test apre il file con `importlib.resources.files("ryzhuk_os") / "data_files/public_suffix_list.dat"` e controlla che il glob di `package-data` lo comprenda; il file e il parser portano `# Adattato da tldextract`; `THIRD_PARTY_NOTICES.md` ha la riga della Public Suffix List (Mozilla, MPL-2.0, provenienza: publicsuffix.org); il test di scansione lo segnala. La licenza è solo un'annotazione, non una condizione.
13. **Rotte:** rifiutano chi non è amministratore; sono sottili e chiamano il servizio con `actor`; `GET /api/connessioni/<nodo>` ha tutti i campi richiesti dal capo (cosa esce, cosa entra, byte, valori redatti, ultimo contatto, latenza, errori, spesa, modulo).
14. **Evento dal vivo:** `connections.tick` esce al massimo ogni 2 s, solo se qualcosa è cambiato, e solo dopo un `GET /api/connessioni` di un admin negli ultimi 30 s; senza un `GET` admin recente non esce nessun tick; il tick, anche se un abbonato non admin lo riceve, ha solo chiavi numeriche e id di nodo (verificato sullo schema; un tick con un host sconosciuto finto non contiene il dominio ma solo `unknown-<n>`; con un segreto finto nel prompt e nell'URL assente); riconnettendosi il client riceve lo stato completo.
15. **Pagina:** viola `#C4B5FD` in uscita e ciano `#3DDCFF` in entrata (classi e attributi verificati nel DOM), spessore monotono rispetto al traffico, nodi spenti grigi con linea tratteggiata, etichette «↑/↓» sopra ogni linea, pannello al passaggio del mouse e al focus; con `prefers-reduced-motion` nessuna animazione; vista elenco con le stesse cifre (suite del browser, `scripts/run_browser_suite.py`).
16. **Limite dichiarato:** con una CLI esterna finta che esce da sola, il nodo mostra «traffico della CLI non misurabile» e non zero.
17. **Costo di CPU:** **pagina:** a riposo nessun `requestAnimationFrame` attivo (0 chiamate in 60 s); con traffico finto costante il tempo speso nei fotogrammi (somma misurata con `performance.now`) resta ≤ 10% dei 60 s, scelta di questa spec (a 60 fotogrammi al secondo sono 1,6 ms per fotogramma, un decimo del budget di 16,7 ms); **lato Python:** 10.000 chiamate finte con lo stesso traffico, su `main` senza ganci e sul branch con i ganci: rapporto dei tempi ≤ 1,2 (prova rossa: un gancio che scrive su disco a ogni chiamata la supera); nessun test apre la rete o `data/`; nessuna nuova dipendenza in `pyproject.toml`.
18. **Conservazione:** le righe di `connection_totals` più vecchie di 90 giorni (orologio finto) sono tolte all'avvio.
19. **Catene:** con un hub finto, un connettore finto e un provider finto, una chiamata di strumento dal punto `hub.py:1158` crea l'arco connettore → provider con il suo contatore; senza catena non c'è nessuna linea nodo-nodo.
20. **Stile hi-tech (suite del browser):** a riposo (nessun traffico negli ultimi 5 s) nessuna animazione attiva (zero particelle e zero animazioni CSS in corso nel DOM); con traffico finto ogni linea ha al massimo 12 particelle e solo se l'ultimo traffico è entro 5 s (orologio finto); un errore finto compare come rombo rosso e una riuscita come cerchio; con 19 richieste il nodo resta neutro, con 20 e errori >0% è «degradato» (`#FFB949`), con errori da 10% è «fallito» (rosso `#FF5C5C`); l'anello del nodo ha tre archi le cui lunghezze sommano al totale (riusciti, lenti, errori), e con una richiesta finta da 2001 ms l'arco «lenti» vale 1; la curva copiata da Vizceral dà volume 0 → 0 particelle per tick e volume 10 → 1/(5·60) per tick (verificato su `connectionView.js:385-394`); rotella e pulsanti +/− cambiano lo zoom e i tre livelli mostrano elementi diversi; «Pausa dal vivo» congela disegno e cifre e un secondo clic li riprende; ogni effetto presente nel DOM ha la sua voce nella legenda (test che confronta i due elenchi); la tastiera raggiunge ogni nodo e il pannello; con `prefers-reduced-motion` nessuna particella; una CLI esterna finta mostra «non misurabile»; il file porta la riga di provenienza Vizceral (Apache-2.0) e `THIRD_PARTY_NOTICES.md` la ripete.

## 10. Rapporto con le altre spec

- **Uscite e filtro** (`2026-12-09-progetti-uscite.md`): la mappa **consuma** la tabella e il filtro d'uscita; il test di scansione resta la fonte di verità; la mappa non lo duplica.
- **Ambienti e sessioni:** il proxy di uscita AS3b e i costi delle sessioni alimenteranno i nodi degli agenti esterni; la mappa non dipende da loro (fino ad allora «non misurabile»).
- **Chat rapida:** il contatore della chat e la spesa per nodo usano la stessa lettura del registro dei costi; la chat compare come uso del nodo del provider scelto, con modulo `quick_chat`.

## 11. Tappe proposte (una PR ciascuna, in ordine)

| Tappa | Contenuto | Dipende da | Modello / rischio |
|---|---|---|---|
| MC0 | Contratti `connection_map`, schema, registro; `connection_nodes.py` dalla tabella delle uscite con il test che la confronta (criteri 1, 2, 12) | spec approvata | Sonnet / basso |
| MC1 | `connection_meter.py` (secchi, totali per ora, tabella nello `Store`, pulizia a 90 giorni), contatore dei valori redatti in `egress.py`, e `public_suffix.py` con la Public Suffix List come file di dati nel pacchetto (`ryzhuk_os/data_files/public_suffix_list.dat`, glob `"data_files/*.dat"` aggiunto a `package-data` di `pyproject.toml`, riga 43; parser minimo `# Adattato da tldextract`; riga in `THIRD_PARTY_NOTICES.md` con provenienza e licenza) (criteri 7, 8, 9, 12, 18) | MC0 | Sonnet / medio |
| MC2 | Ganci in **uscita** e **entrata** sui punti di A1 e A4-A9 (modelli e Ollama, ciascuno con il suo file:riga della tabella: `providers.installed_models_detailed` (`providers.py:1235`, `httpx.get`; i suoi chiamanti diretti `dashboard.py:75`, `server.py:181`, `server.py:3931` e `installed_models`, `providers.py:1225`, passano dallo stesso gancio) per A4, `role_eval.py:349` per A8, `eval_golden.py:55` per A9, più `_open`, `run`, `embeddings`, `completion`); A2 e A3 solo in MC4 (criteri 3, 4, 5) | MC1 | Opus / medio (percorso caldo) |
| MC3a | Ganci su B1-B4: connettori, server MCP, assistente locale, e la catena `chain()` (criteri 3, 4, 5, 19) | MC2 | Sonnet / medio |
| MC3b | Ganci su B5, B6, B8, B9 e B13: Telegram, avvisi, telemetria, A2A, SSO (criteri 3, 4, 5, 11) | MC3a | Sonnet / medio |
| MC4 | Ganci su B10-B12 e agenti CLI/browser con il limite «non misurabile»; spesa per nodo e stato acceso/spento (criteri 6, 10, 16) | MC3b | Sonnet / medio |
| MC5 | Servizio e rotte `/api/connessioni*`, evento `connections.tick` (criteri 13, 14, 11) | MC4 | Sonnet / medio |
| MC6 | Pagina SVG a mano, pannello, vista elenco, accessibilità, documenti e `docs/roadmap.md` (criteri 15, 17, 20) | MC5 | Sonnet / medio |

MC2 tocca il percorso di ogni chiamata ai modelli: revisione indipendente del diff e prova di prestazioni (criterio 17, rapporto con ganci / senza ganci ≤ 1,2). Ogni tappa porta il suo test e aggiorna `docs/roadmap.md`.

## 12. Decisioni di Carlo

**Decise da Carlo il 10/12/2026 (il capo può cambiarle):**

1. **Nodi dei provider:** un nodo per provider (non un solo nodo «Modelli remoti»).
2. **Linee nodo-nodo:** solo dove una richiesta attraversa davvero due nodi (sezione 3); niente linee decorative.
3. **Conservazione:** totali orari tenuti 90 giorni.
4. **Spesa:** nel riquadro di dettaglio, non sull'etichetta della linea.
5. **Traffico delle CLI esterne:** «non misurabile» fino ad AS3b; il proxy di uscita resta nella sua spec e non si anticipa.
6. **Stile (domanda 9.1, 10/12/2026 ore 17:55):** stile hi-tech dell'anteprima v3 come requisito (sezione 7, criterio 20).

Nessuna domanda aperta.
