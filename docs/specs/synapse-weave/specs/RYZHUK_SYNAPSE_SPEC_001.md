# RYZHUK SYNAPSE — Specifica di progettazione

**ID:** RYS-SPEC-001  
**Versione:** 0.1 — Proposta di ricerca e implementazione  
**Data:** 6 novembre 2026  
**Destinazione:** modulo nativo di Ryzhuk OS, per utilizzo personale, non destinato alla commercializzazione  
**Stato:** progettazione; nessun componente è dichiarato implementato

## 0. Sintesi per il proprietario

Synapse propone un **ambiente cognitivo condiviso** al quale più modelli AI possono accedere nello stesso momento. Non è una chat tra agenti e non è un insieme di database che si sincronizzano: esiste **un solo stato canonico**, aggiornato con transazioni, al quale ogni agente accede attraverso viste selettive.

Esempio: Claude individua un difetto in un modulo. Il difetto viene registrato una sola volta, con prova e versione del codice. GPT, che sta valutando i test, vede il cambiamento al suo prossimo punto di lettura senza interrogare Claude. DeepSeek può contestarlo, ma non cancellarlo silenziosamente: il sistema conserva entrambe le ipotesi finché una prova o una decisione le risolve.

**Tre promesse realistiche:**
1. Conoscenza, obiettivi e lavoro condivisi in tempo reale a livello di stato esterno.
2. Minore trasmissione ridondante di testo grazie a viste mirate e cache riutilizzabili.
3. Tracciabilità completa: chi ha scritto cosa, sulla base di quale prova, con quali effetti.

**Tre cose da non promettere:**
1. Una mente neurale unica tra provider proprietari: non sono esposti pesi, attivazioni e ragionamento interno.
2. KV cache di Claude, OpenAI e altri servizi liberamente esportabile o convertibile via API.
3. Un raddoppio automatico della finestra di contesto o un risparmio garantito di token.

---

## 1. Problema che si vuole risolvere

Negli orchestratori comuni un agente riceve un riepilogo, elabora, invia un messaggio a un altro agente, che deve elaborare ancora. Ne risultano:

- trasmissioni ripetute di informazioni;
- conoscenza divergente e obsoleta;
- conflitti non espliciti;
- token e latenza spesi per ripetere passaggi già eseguiti;
- difficoltà a sapere se gli agenti stanno lavorando sulla stessa versione del progetto.

Synapse introduce il concetto di **Cognitive State Fabric**: l'esecuzione dei modelli rimane distinta, ma il riferimento a fatti, obiettivi, stato operativo e prove è unico.

### Differenza tra “ambiente comune” e “sincronizzazione”

- **Sincronizzazione:** Agent A possiede uno stato, Agent B ne possiede una copia; un processo riconcilia le differenze.
- **Synapse:** lo stato ufficiale vive una sola volta nel kernel. Gli agenti ricevono proiezioni temporanee *on demand*. Non hanno copie autonome della verità ufficiale.
- Le finestre di contesto interne dei modelli sono per natura snapshot temporanei: non possono aggiornarsi retroattivamente mentre un'inferenza remota è in corso.

---

## 2. Principi di progetto e vincoli

1. **Local-first.** Il kernel e la memoria autorevole devono poter restare sul computer dell'utente.
2. **Nativo in Ryzhuk OS.** Non dipendere da un framework esterno come orchestratore primario; implementare i moduli essenziali nel codice del progetto.
3. **Unica fonte autorevole.** Un ID, una versione e una cronologia per ogni unità condivisa.
4. **Modelli sostituibili.** Il modello non definisce lo schema della memoria.
5. **Verità verificabile.** Distinguere fatti provati, osservazioni, ipotesi, decisioni, promesse e risultati di strumenti.
6. **Aggiornamenti immediati, utilizzo ai checkpoint.** Il kernel propaga le notifiche in diretta; un modello legge al successivo punto operativo consentito.
7. **Costo misurato.** Nessun beneficio economico dichiarato senza confronto empirico con una baseline.
8. **Autonomia soggetta a controllo.** Spese, segreti, contatti esterni, pubblicazioni e cambi in produzione continuano a richiedere le approvazioni configurate dal proprietario.
9. **Privacy e sicurezza by design.** Le informazioni esterne o prodotte dai modelli sono dati non fidati; non diventano automaticamente istruzioni.
10. **Non duplicare il pensiero nascosto.** Il ragionamento privato dei modelli non viene richiesto né assunto accessibile. Sono condivisi solo motivazioni sintetiche, decisioni, ipotesi e prove esposte lecitamente.

---

## 3. Architettura logica

```mermaid
flowchart TB
    UI[Utente / Pannello Ryzhuk OS] --> K[Synapse Kernel]
    K --> J[Event Journal e transazioni]
    K --> M[Cognitive Cell Store]
    K --> R[Attention Router]
    K --> C[Cache Mesh]
    K --> G[Policy Gate e audit]
    R <--> A[Model Runtime: Claude]
    R <--> B[Model Runtime: GPT]
    R <--> D[Model Runtime: DeepSeek]
    R <--> L[Model Runtime: modelli locali]
    C --> S[Semantic / Tool Cache]
    C --> P[Prefix Cache Registry]
    C --> X[Local KV Lab - sperimentale]
    K --> O[Osservabilità e costi]
```

**Il kernel non contiene un LLM:** contiene le regole e lo stato. I modelli sono motori di calcolo intercambiabili che leggono e propongono aggiornamenti.

### Moduli

| Componente | Responsabilità | Realizzabilità |
|---|---|---|
| Synapse Kernel | Coordinare sessioni, autorizzazioni, versioni e transazioni | Immediata |
| Cognitive Cell Store | Conservare unità semantiche condivise | Immediata |
| Event Journal | Registrare ogni modifica e notificare gli iscritti | Immediata |
| Attention Router | Dare a ogni modello solo i dati pertinenti | Immediata, ottimizzazione progressiva |
| Conflict Engine | Rilevare contraddizioni e mantenere ipotesi concorrenti | MVP con regole; fase AI successiva |
| Cache Mesh | Riutilizzare risposte deterministiche, output strumenti e prefissi | Immediata per alcune categorie |
| Cross-Model KV Lab | Tradurre/testare cache neurali tra modelli locali | Ricerca sperimentale, non produzione |
| Model Runtime | Gestire API/CLI/inferenza locale e checkpoint | Dipende dall'interfaccia disponibile |
| Policy Gate | Imporre permessi e approvazioni | Obbligatoria dal primo MVP |
| Control Panel | Mostrare contesto, stato, eventi, costi e conflitti | MVP semplice |

---

## 4. La novità centrale: Cognitive Cells + Attention Leases

### 4.1 Cognitive Cells

Invece di salvare grandi dialoghi, Synapse salva **celle cognitive** tipizzate e collegate:

- `fact` — dato supportato da una fonte;
- `hypothesis` — supposizione non confermata;
- `decision` — scelta approvata, con responsabile;
- `objective` — risultato da raggiungere;
- `task` — unità di lavoro;
- `observation` — segnale ricevuto da ambiente o strumenti;
- `artifact` — file, commit, test o altro risultato;
- `constraint` — limite operativo o requisito;
- `conflict` — due asserzioni incompatibili;
- `lesson` — regola derivata da un risultato verificato.

Ogni cella include: `id`, `kind`, `project_id`, `content`, `source`, `provenance`, `confidence`, `validity`, `dependencies`, `permissions`, `version`, `created_at`, `updated_at`.

Le celle non sovrascrivono silenziosamente la cronologia; la versione nuova conserva il legame con la precedente.

### 4.2 Attention Leases (idea progettuale originale)

Ogni agente ottiene una **concessione di attenzione** che definisce, per un intervallo limitato:

- *ambito:* repository, file, incarico, sottoprogetto;
- *scopo:* progettare, testare, confrontare, correggere;
- *massimo contesto:* budget di token disponibile;
- *frequenza di aggiornamento:* ad esempio al termine di ogni chiamata tool;
- *criticità:* quali eventi devono interrompere l'attività;
- *permessi:* quali celle può leggere, proporre o modificare.

Esempio: il modello che esegue test non riceve l'intera storia dello sviluppo, ma solo requisito attivo, file interessati, ultimi commit, test recenti e difetti aperti. Il kernel fornisce riferimenti e un riepilogo minimo; il dettaglio è letto soltanto quando necessario.

### 4.3 Invalidation Cascade

Ogni cella può dipendere da altre celle. Quando un fatto viene smentito o un file cambia:

1. la cella originale cambia stato/versione;
2. il kernel identifica le celle dipendenti;
3. marca quelle interessate come `stale` (da riverificare), senza eliminarle;
4. invia un evento ai soli agenti che hanno una concessione pertinente;
5. il modello rilegge o rivaluta al prossimo checkpoint sicuro.

Questo è il nucleo della collaborazione in diretta: **nessun agente deve ricordarsi di avvisare manualmente gli altri**.

### 4.4 Read Receipts e checkpoint

Ogni lettura annota: agente, vista, versione, timestamp, token consegnati. All'azione successiva il sistema può verificare se l'agente sta ancora operando su uno snapshot valido. Se una dipendenza critica è cambiata, può bloccare un'azione o far ripianificare.

---

## 5. Stato condiviso, consistenza e concorrenza

Il sistema adotta tre meccanismi:

- **Event log append-only:** ogni cambiamento è registrato e riproducibile.
- **MVCC / optimistic concurrency:** la scrittura dichiara la versione letta; se è superata, riceve `version_conflict`.
- **Policy per tipo di oggetto:** aggiornamenti additivi possono convivere; decisioni e autorizzazioni richiedono regole più rigide.

### Regola di contrasto

Se due modelli producono conclusioni incompatibili sullo stesso difetto, Synapse non sceglie arbitrariamente il modello più prestigioso. Crea un conflitto con entrambe le prove e assegna una verifica a un modello o a un test deterministico. Le decisioni che richiedono approvazione umana non vengono mai risolte da un voto automatico.

### Livelli di consistenza

- **Forte** per autorizzazioni, stato attività, spese e versioni condivise.
- **Eventuale con invalidazione** per indici di ricerca, viste derivate e consigli contestuali.
- **Snapshot esplicito** per ciascuna inferenza LLM, perché non è possibile modificare in modo sicuro a metà generazione il contesto di un'API remota.

---

## 6. Cache Mesh — tre livelli non intercambiabili

### Livello A — Semantic / Tool Result Cache (condivisibile)

Conserva output di strumenti, analisi deterministiche, sintesi verificate, hash di file, risultati dei test, indici e risposte riutilizzabili quando i requisiti sono equivalenti.

Ogni risultato ha una **cache key** costruita almeno da: input canonico, versione del file o sorgente, versione dello strumento, permessi e ambito di privacy. Prima di riutilizzare un risultato il kernel verifica validità, provenienza e dipendenze. Le risposte generative non sono considerate sempre corrette solo perché semanticamente simili.

### Livello B — Prompt/Prefix Cache (specifica del provider)

Il kernel organizza un prefisso stabile per massimizzare le cache native esposte dai provider. I provider decidono autonomamente se una richiesta ottiene un *cache hit*. Le loro tariffe, TTL e criteri non sono sotto il controllo totale di Synapse.

**Non trasferibile liberamente tra servizi:** un prefisso cached su un provider non equivale a una cache fisica condivisa con gli altri.

### Livello C — Neural/KV Cache Pool (solo modelli locali compatibili; sperimentale)

Laboratorio opzionale per server di inferenza locali. Possibili studi:

- trasferimento KV tra istanze dello stesso modello;
- trasformazioni tra modelli della stessa famiglia con compatibilità valutata;
- trasformazioni cross-family con mappatura e ricalcolo selettivo, solo se empiricamente valide.

Ogni coppia di modelli richiede un profilo di compatibilità, dati di calibrazione e misure di accuratezza. Si attiva **solo** se supera test di qualità e velocità; altrimenti si rifà il prefill normale.

**Esclusioni:** nessuna lettura o esportazione implicita della KV cache proprietaria di Claude/GPT tramite abbonamento o API. Nessun accesso al ragionamento interno nascosto.

---

## 7. Protocollo Synapse interno (proposta)

Endpoint o messaggi equivalenti per il kernel nativo:

| Operazione | Scopo |
|---|---|
| `synapse.open_session` | Avvia un incarico e assegna i permessi |
| `synapse.acquire_attention` | Ottiene una vista, un budget e una versione |
| `synapse.read` | Legge celle per ID, query o dipendenze |
| `synapse.propose` | Propone una cella o una revisione |
| `synapse.commit` | Conferma una transazione con controllo versioni |
| `synapse.subscribe` | Riceve notifiche di eventi pertinenti |
| `synapse.resolve_conflict` | Registra una risoluzione motivata |
| `synapse.checkpoint` | Valida lo snapshot prima dell'azione successiva |
| `synapse.cache.lookup` | Cerca un risultato valido e riutilizzabile |
| `synapse.cache.store` | Scrive un risultato con ambito, TTL e provenance |
| `synapse.get_usage` | Restituisce misure reali di costi/token/latency |

### Esempio di cella

```json
{
  "id": "cell_bug_018",
  "kind": "observation",
  "project_id": "ryzhuk-os",
  "content": "Il test di recovery fallisce sul commit abc123",
  "source": {"actor": "claude-agent-1", "artifact": "test-log-874"},
  "confidence": 0.98,
  "validity": "current",
  "dependencies": ["commit:abc123", "test:recovery"],
  "permissions": {"read": ["project:ryzhuk-os"], "write": ["role:test-reviewer"]},
  "version": 3,
  "updated_at": "2026-11-06T11:00:00Z"
}
```

### Esempio di evento

```json
{
  "type": "cell.updated",
  "seq": 219,
  "cell_id": "cell_bug_018",
  "old_version": 2,
  "new_version": 3,
  "affects": ["task:fix-recovery", "task:run-ci"],
  "action": "mark_stale_and_refresh_at_checkpoint"
}
```

**Nota:** ogni evento ha un sequence number monotono e supporta resume da `seq`: se il client si disconnette non perde eventi. Lo stream di notifica non è il database autorevole: per lo stato definitivo si interroga il kernel.

---

## 8. Caso operativo: sviluppo multi-modello in Ryzhuk OS

1. Il proprietario chiede: "Verifica il modulo heartbeat, correggi i problemi e testa la recovery".
2. Il kernel crea l'obiettivo e le celle-task in uno stato unico.
3. Claude legge il codice e registra una criticità con commit e log.
4. DeepSeek controlla le possibili cause, legge direttamente la stessa cella e aggiunge un'ipotesi verificabile.
5. GPT prepara i test sulla stessa versione dell'obiettivo; un evento gli segnala quando il codice cambia.
6. Se due agenti propongono modifiche concorrenti, la transazione segnala il conflitto.
7. Gli strumenti di build producono risultati con hash e provenienza; il sistema li rende riutilizzabili senza rifare test se gli input non sono cambiati.
8. Le azioni di merge, deploy, spese o pubblicazione passano dal gate di autorizzazione pertinente.
9. Il pannello mostra simultaneamente chi lavora, cosa sta leggendo, versione, risultati, blocchi, costi e ragioni delle decisioni.

**Risultato desiderato:** non serve che il proprietario inoltri messaggi avanti e indietro tra i modelli. Ogni agente mantiene la propria inferenza ma usa gli stessi dati autorevoli.

---

## 9. Sicurezza e controllo del proprietario

- Permessi minimali: ogni agente legge e modifica soltanto ciò che richiede il suo incarico.
- Credenziali in archivio cifrato, mai salvate nelle celle cognitive in chiaro.
- Filtro anti prompt-injection: contenuto di pagine web, file o risposte di modelli resta non fidato e non può modificare policy o autorizzazioni.
- Firma/log delle decisioni di spesa e delle modifiche sensibili.
- Approvazione obbligatoria per spese, contratti, credenziali, pubblicazioni, contatti commerciali, modifiche produzione e auto-modifiche delle regole di sicurezza, salvo autorizzazioni esplicite e granulari del proprietario.
- Pulsante *Stop* che disabilita nuovi lavori e nuove azioni esterne, lasciando consultabile il registro.
- Snapshot e backup cifrato, test periodici di ripristino.
- Partizioni di progetto: nessuna fuga di informazioni verso altri progetti o modelli non autorizzati.
- Audit di ciò che è stato **effettivamente inviato** a ciascun provider cloud.

---

## 10. Costi e prestazioni: ipotesi da verificare

Synapse **non raddoppia** la finestra di contesto nativa dei modelli. Permette a un gruppo di modelli di lavorare su una base informativa condivisa esterna, potenzialmente molto più grande della finestra di ciascuno, usando recupero mirato.

Possibili riduzioni:
- meno riepiloghi ripetuti;
- meno output di strumenti ricomputati;
- meno contesto irrilevante inserito nei prompt;
- più riutilizzo di prefissi tramite i meccanismi nativi di ciascun provider.

Possibili aumenti:
- chiamate supplementari per ricerca, selezione e verifica;
- token spesi per correggere conflitti e verificare ipotesi;
- overhead di routing, indicizzazione e gestione eventi;
- spese API indipendenti dai normali abbonamenti ChatGPT Plus / Claude Max.

### Metriche obbligatorie

- `input_tokens`, `output_tokens`, `cached_input_tokens`, `cache_write_tokens` dove esposti dal provider;
- costo API effettivo per incarico e per risultato riuscito;
- costo della selezione delle viste;
- tempo da evento a disponibilità nel kernel e da evento a lettura del modello;
- qualità del risultato su benchmark di sviluppo reali;
- numero di decisioni basate su dati obsoleti;
- conflitti risolti correttamente;
- accuratezza della cache rispetto a riesecuzione senza cache.

**Obiettivo sperimentale, non garanzia:** su una batteria di almeno 30 incarichi rappresentativi ottenere almeno il 20% in meno di token di input non riutilizzati, senza riduzione significativa della correttezza e senza aumento del costo totale. Se fallisce, adattare o disattivare l'ottimizzazione.

---

## 11. Piano realizzativo

### Fase 0 — Contratti e test di baseline

- Fissare gli schemi `Cell`, `Event`, `Lease`, `Snapshot` e `Policy`.
- Registrare costi, consumo token, qualità e latenza del flusso multi-agente attuale.
- Definire i permessi granulari per i runtime dei modelli.

**Uscita:** contratti versionati, suite di test e baseline riproducibile.

### Fase 1 — MVP nativo (senza componente neurale)

- Implementare kernel locale, database SQLite con WAL, journal append-only, revisioni atomiche e indici FTS5.
- Implementare `read`, `propose`, `commit`, `subscribe`, `checkpoint`.
- Implementare Attention Leases e notifiche per argomento.
- Implementare un pannello minimale in italiano con timeline, celle, agenti, versioni, conflitti e costo.
- Integrare due runtime (uno cloud, uno locale/simulato) con test di sostituzione.

**Uscita:** due agenti possono operare sullo stesso stato vivo, con controllo delle scritture e riavvio senza perdita di dati.

### Fase 2 — Memoria efficiente e cache sicura

- Cache di risultati tool/hash + invalidazione per dipendenze.
- Viste adattive calibrate su budget token.
- Registro di prefissi e uso delle cache API per i provider che le espongono.
- Gestione strutturata delle contraddizioni e verifica con test.

**Uscita:** una valutazione A/B che dimostri o smentisca il vantaggio reale.

### Fase 3 — Integrazione con Ryzhuk OS

- Usare il router di Ryzhuk OS per assegnazione lavori; kernel Synapse come sottosistema di stato.
- Connettere alle funzioni native già previste: heartbeat, recovery, worker, audit, controllo permessi, pannello.
- Evitare due registri concorrenti: il kernel Synapse custodisce lo stato cognitivo, il runtime OS custodisce lo stato processi; gli ID sono incrociati.

**Uscita:** esecuzione di un incarico end-to-end con modello multiplo e tracciamento costi.

### Fase 4 — Cross-Model Neural Cache Lab (R&D opzionale)

- Attivabile solo per modelli locali compatibili e un ambiente isolato.
- Scegliere una coppia di modelli con supporto verificabile nel motore di inferenza.
- Confrontare normale prefill, cache same-model e cache cross-model.
- Testare qualità, accuratezza, memoria VRAM/RAM, latenza ed errori con fallback automatico.
- Non portare la funzione in produzione se degrada la qualità o non fa risparmiare risorse.

**Uscita:** report sperimentale, non una promessa di compatibilità universale.

---

## 12. Criteri di accettazione prioritari

| ID | Test | Risultato richiesto |
|---|---|---|
| AC-01 | Agenti A e B leggono la stessa cella | Identico ID e versione autorevole |
| AC-02 | A aggiorna una cella | B riceve notifica e verifica la nuova versione al checkpoint |
| AC-03 | A e B scrivono sulla stessa versione | Nessuna perdita silenziosa, conflitto esplicito |
| AC-04 | Modifica del commit sorgente | Risultati di test dipendenti marcati stale |
| AC-05 | Cache di risultato non più valido | Cache miss e riesecuzione controllata |
| AC-06 | Un agente prova a cambiare policy non autorizzata | Scrittura rifiutata e audit |
| AC-07 | Kernel riavviato dopo crash | Ripristino coerente da journal/snapshot |
| AC-08 | Agente disconnesso e poi rientrato | Recupero eventi dal sequence number |
| AC-09 | Due fornitori cloud e uno locale | Nessuna promessa indebita di KV condivisa tra i provider |
| AC-10 | Confronto con baseline | Report costi/token/qualità senza valori inventati |
| AC-11 | Modello usa stato superato prima di deploy | Gate blocca o forza riverifica |
| AC-12 | Un contenuto esterno contiene istruzioni malevole | Nessuna escalation di privilegi |

### SLO proposti (da misurare, non dati di prestazione già ottenuti)

- Propagazione evento kernel → subscriber locale: obiettivo p95 inferiore a 250 ms.
- Nessuna modifica autorizzativa applicata senza registro/audit.
- Nessuna perdita silenziosa di scritture concorrenti.
- Consistenza forte per le transazioni di stato critico.

---

## 13. Piano tecnico minimo adatto all'hardware iniziale

- **Computer locale:** kernel, SQLite WAL, ricerca FTS5, event stream e pannello; nessuna GPU necessaria per il kernel.
- **RTX 5060 8 GB:** modello locale di dimensioni ragionevoli per test e classificazione; non ipotizzare che possa ospitare simultaneamente grandi modelli e grandi KV cache.
- **Due VPS Ubuntu da 4 GB RAM:** opzionali per runtime, dashboard remota sicura o test; non necessari per la prima prova del kernel.
- **Tecnologie minimali:** Python, SQLite, HTTP locale o Unix domain socket, SSE/WebSocket per notifiche, test automatici. Librerie esterne soltanto se il loro valore supera costi di manutenzione e rischi.
- **Codice di integrazione provider:** interfaccia runtime minima dentro Ryzhuk OS; l'accesso ai cloud richiede comunque le API/CLI ufficialmente disponibili, non accesso interno ai loro modelli.

---

## 14. Rischi aperti e decisioni progettuali

| Rischio | Contromisura |
|---|---|
| “Real-time” interpretato come modifica del pensiero di un LLM in corso | Distinguere aggiornamento kernel da checkpoint di lettura |
| Memoria condivisa inquinata da falsità o istruzioni malevole | Provenienza, prove, livelli di fiducia, policy e revoca |
| Aumento di chiamate API | Misurazione per incarico, cache, limiti economici e A/B |
| Conflitti frequenti tra agenti | Transazioni, regole per oggetto, verifiche automatiche |
| Eccesso di contesto fornito ai modelli | Attention Leases e selezione con budget |
| Cache non valida dopo cambi di versione | Content-addressing, dependency graph e TTL |
| KV cross-model con accuratezza degradata | Quality gate e fallback al prefill normale |
| Mancanza di accesso API da un abbonamento consumer | Configurare canali di accesso supportati e costi separati |

---

## 15. Che cosa è veramente nuovo, e che cosa no

Non è nuovo in assoluto: memoria condivisa, blackboard, event sourcing, MVCC, cache dei prompt, caching dei tool, trasferimento KV sperimentale.

**L'ipotesi progettuale distintiva di Synapse** è unire:

1. stato canonico condiviso invece di memoria per agente replicata;
2. Attention Leases sensibili a incarico, autorizzazione, costo e momento operativo;
3. invalidazione a cascata delle dipendenze cognitive;
4. checkpoint obbligatori prima di azioni rilevanti;
5. cache multi-livello con compatibilità dichiarata e verificate;
6. osservabilità completa delle versioni **effettivamente viste** dai modelli.

L'originalità è un **progetto di integrazione e un meccanismo di gestione cognitiva**, non la prova che nessuno nel mondo abbia costruito un sistema simile. Un'analisi di anteriorità dedicata sarebbe necessaria per affermazioni di unicità assoluta.

---

## 16. Fonti di fattibilità e stato della ricerca (consultate il 6 novembre 2026)

- Letta, memoria condivisa e blocchi tra agenti: https://docs.letta.com/tutorials/attaching-detaching-blocks/
- Google Research, blackboard multi-agent (2025): https://research.google/pubs/blackboard-multi-agent-systems-for-information-discovery-in-data-science/
- OpenAI, prompt caching: https://developers.openai.com/api/docs/guides/prompt-caching
- Anthropic, prompt caching: https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- Cross-Model KV Cache Transfer (2026): https://arxiv.org/abs/2608.03893
- HeteroFold, cross-family KV Transfer (2026): https://arxiv.org/abs/2609.32259
- RaReCache, ricalcolo selettivo (2026): https://arxiv.org/abs/2610.11358
- vLLM, KV transfer: https://docs.vllm.ai/en/latest/api/vllm/config/kv_transfer/

---

## 17. Decisione raccomandata

**Avviare solo Fasi 0 e 1** e non tentare subito una cache neurale universale. L'MVP deve dimostrare, con due modelli, che la rete cognitiva condivisa migliora continuità, aggiornamento e controllo rispetto a uno scambio di messaggi. Solo dopo introdurre ottimizzazione dei token e ricerca sul trasferimento di stati KV.

**Definizione di successo della prima versione:**

> Più modelli lavorano contemporaneamente sullo stesso progetto, fanno riferimento alle stesse versioni verificate di dati e obiettivi, possono recuperare i cambiamenti senza inoltrare manualmente la cronologia e non eseguono azioni sensibili usando contesti obsoleti.