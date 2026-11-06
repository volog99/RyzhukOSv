# RYZHUK WEAVE — Specifica tecnica per lo sviluppo collaborativo multi-agente

**ID:** RYS-SPEC-002  
**Versione:** 0.1 — Proposta architetturale + prototipo dimostrativo  
**Data:** 6 novembre 2026  
**Dipendenza logica:** RYS-SPEC-001 — Ryzhuk Synapse  
**Destinazione:** modulo nativo di Ryzhuk OS, uso personale  
**Stato:** architettura proposta; il dimostratore allegato copre solo un sottoinsieme  
**Vincolo:** niente GitHub Actions; nessuna dipendenza operativa obbligatoria da servizi terzi

---

## 0. Sintesi in parole semplici

Ryzhuk Weave consente di chiedere a più agenti di realizzare **una sola funzionalità**, passando da idea e SPEC a codice, test, revisione e integrazione. Il proprietario può scegliere gli agenti a mano oppure lasciare decidere a Ryzhuk OS.

Gli agenti lavorano su **un solo progetto logico**. Non scrivono arbitrariamente sopra i file ufficiali: ogni agente riceve una **vista temporanea** del progetto e può proporre modifiche accompagnate da intento, SPEC, prove e versione di partenza. Un motore centrale decide se integrare le modifiche in modo atomico. Due agenti possono aggiornare contemporaneamente lo stesso file, purché il sistema dimostri che gli aggiornamenti sono compatibili; quando non può dimostrarlo, non indovina e non sovrascrive: propone alternative o chiede revisione.

La novità progettuale cercata è una **transazione di codice vincolata all'intento (Intent-Bound Code Transaction)**. Non soltanto «ho cambiato queste righe», ma «ho cambiato questo comportamento, per soddisfare questa parte della SPEC, senza violare questi vincoli, sulla base di questo stato». La riuscita va misurata sperimentalmente: strumenti esistenti già offrono editing collaborativo, CRDT, merge semantico e claim di file.

---

## 1. Obiettivi obbligatori

1. **Un solo progetto autorevole**: versione e registro canonici, anche con molti agenti.
2. **Stessi file, modalità flessibili**: sequenziale, parallela e cooperativa sul medesimo file.
3. **Agenti selezionabili**: manuale, automatico o misto, senza assegnare lavoro a modelli non autorizzati.
4. **SPEC-to-Code**: ogni incarico fa riferimento a uno o più requisiti identificati.
5. **Nessuna perdita silenziosa**: tutte le proposte sono versionate; i conflitti reali non sono nascosti.
6. **Controllo in tempo reale**: vedere chi sta modificando quale simbolo e quale versione sta leggendo.
7. **Gateway di scrittura**: le modifiche al codice ufficiale passano da un'unica porta autorizzata.
8. **Verifiche locali senza GitHub Actions**: build, test, analisi e sicurezza in esecutori locali/Hetzner.
9. **Sicurezza by default**: credenziali, produzione, spese, pubblicazioni e policy protette da approvazioni.
10. **Costo misurabile**: token, CPU, tempo, conflitti, tentativi e verifiche confrontati con baseline.
11. **Recovery**: dopo crash/rete assente, recuperare proposte senza corrompere il repository.
12. **Compatibilità con strumenti CLI**: Claude Code, Codex, OpenCode o agenti locali, secondo i metodi di accesso effettivamente supportati.

## 2. Confini di progetto

- **Weave** gestisce file, transazioni di codice, SPEC, gate tecnici, conflitti e collaborazione.
- **Synapse** gestisce lo stato cognitivo condiviso, eventi, dipendenze, attenzione dei modelli, cache e policy.
- **Ryzhuk OS** decide quali attività avviare e con quali autorizzazioni, budget ed esecutori.
- **Git** resta un formato di storico/export/interoperabilità; non serve creare un ramo permanente per ogni agente. Se le CLI esistenti richiedono worktree isolati, usarli come **dettaglio temporaneo di esecuzione**, poi integrare attraverso il gateway.
- **GitHub** è un eventuale remote, non il kernel del lavoro. Niente GitHub Actions.

**Principio chiave:** unico stato *logico* non vuol dire che tutti i processi devono avere scrittura diretta sulla stessa directory fisica. Per garantire la protezione contro overwrite, le scritture devono essere mediate e/o isolate a livello filesystem.

## 3. Architettura

```mermaid
flowchart TD
    U[Proprietario: obiettivo, agenti e permessi] --> O[Ryzhuk OS: pianificazione e assegnazioni]
    O --> S[Synapse: SPEC, obiettivi e stato condiviso]
    S <--> W[Weave Coordinator]
    W --> P[Project State Store: snapshot e journal]
    W --> L[Semantic Claim Manager]
    W --> V[Virtual Views e overlays degli agenti]
    W --> M[Intent-aware Reconciler]
    W --> G[Verification & Policy Gates]
    A[Claude Code] <--> V
    B[Codex / GPT] <--> V
    C[DeepSeek / agenti locali] <--> V
    V --> T[Proposal Transactions]
    T --> M
    L --> M
    M --> G
    G -->|approvato e CAS| P
    P -->|eventi versione| S
    P --> E[Git export / Main / backup cifrato]
```

### 3.1 Componenti

| Componente | Scopo | MVP | Evoluzione |
|---|---|---|---|
| Project State Store | Snapshot immutabili, hash, journal e versione ufficiale | SQLite WAL + Git locale | Blob store content-addressed |
| Task Graph | Legame SPEC -> task -> codice -> test -> prove | JSON/SQLite | Dipendenze semantiche raffinate |
| Agent Selector | Scelta manuale/auto/mista, capacità e budget | Regole statiche | Routing appreso da misure |
| Virtual Views | Vista privata sincronizzabile con lo stato ufficiale | Directory temporanee / worktree | VFS/overlay mediato dal kernel |
| Semantic Claim Manager | Prenotazioni di file, funzioni, interfacce, test | File + simbolo Python | Multi-linguaggio AST/LSP |
| Intent-aware Reconciler | Valuta patch, sovrapposizioni e vincoli | Confronti strutturali | Pianificazione di composizione |
| Verification Gates | Syntax, unit test, integrazione, sicurezza, SPEC | Comandi locali | Test mirati a dipendenze |
| Live Causal Feed | Notifiche di cambiamenti rilevanti | Event bus / WebSocket | Graph invalidation completa |
| Evidence Ledger | Prove verificabili con input/versioni/ambiente | JSON/SQLite | Attestazioni firmate |
| Recovery Controller | Riavvio sicuro di transazioni incompiute | Journal transazionale | Multi-host e replica |

## 4. La proposta distintiva: Intent-Bound Code Transaction (IBCT)

Ogni modifica non è un semplice patch text: è una transazione con contratto.

```json
{
  "transaction_id": "weave-tx-0172",
  "task_id": "AUTH-04",
  "spec": {"id": "SPEC-AUTH", "version": 3, "requirements": ["AUTH-R12", "AUTH-R15"]},
  "agent": {"id": "claude-dev-1", "role": "implementer"},
  "base": {"project_revision": "sha256:...", "file": "src/auth.py", "symbol": "login", "symbol_hash": "sha256:..."},
  "intent": "Aggiungere il blocco dopo 5 tentativi falliti",
  "operations": [{"kind": "replace_symbol", "target": "login", "payload_ref": "blob:sha256:..."}],
  "invariants": ["AUTH-INV-02: non rivelare credenziali", "AUTH-INV-05: preservare login corretto"],
  "requested_gates": ["parse", "unit:auth", "integration:login", "security:secrets"],
  "requires_approval": false,
  "idempotency_key": "task-AUTH-04-attempt-2"
}
```

**Nota:** questo è uno schema concettuale; l'implementazione definitiva deve fissare versioni, firme, schema di validazione e regole di migrazione.

### 4.1 Stati della transazione

`DRAFT -> PROPOSED -> PRECHECKED -> STAGED -> VERIFIED -> APPROVED -> COMMITTED`

Esiti alternativi: `REJECTED`, `CONFLICT`, `STALE`, `CANCELLED`, `ROLLED_BACK`.

- **DRAFT**: agente sta lavorando nella propria vista; il codice autorevole non cambia.
- **PROPOSED**: registra patch, base hash, intento, SPEC e agente.
- **PRECHECKED**: controlli di schema, autorizzazioni, percorso, dimensioni, sintassi preliminare.
- **STAGED**: costruisce un candidato su uno snapshot isolato aggiornato.
- **VERIFIED**: i gate richiesti passano esattamente sul candidato.
- **APPROVED**: eventuale consenso del proprietario e revisioni umane/automatiche soddisfatti.
- **COMMITTED**: pubblicazione atomica del nuovo stato autorevole, dopo controllo della revisione (CAS).

Se durante i test cambia lo stato base, il candidato deve essere **ricostruito e riverificato** prima del commit. Non dichiarare validi test fatti su un'altra revisione.

### 4.2 Singola revisione autorevole

`PROJECT_REVISION = hash(manifest canonical dei file + parametri della versione)`.

L'hash va calcolato sul contenuto e metadati rilevanti normalizzati, non semplicemente sull'ora. Ogni transazione individua `base_revision` e prova l'integrazione su `candidate_revision`.

## 5. Come collaborano sullo stesso file

### 5.1 Caso A: simboli diversi, stesso file

Esempio `src/booking.py`:
- Agente A modifica `create_booking()`.
- Agente B modifica `cancel_booking()`.
- Entrambi partono dalla revisione 41.

Weave assegna claim semantici separati. A propone la modifica. Il motore controlla l'hash di `create_booking`, la integra e crea revisione 42. B presenta una modifica basata su 41: se `cancel_booking` e i vincoli da cui dipende non sono cambiati, Weave ricostruisce la sua modifica sulla 42, esegue nuovamente i controlli e può creare revisione 43. **Nessun overwrite.**

### 5.2 Caso B: stessa funzione, obiettivi compatibili

A vuole introdurre un controllo di autenticazione. B vuole aggiungere registrazione audit nella medesima funzione.

Non basta il merge di righe o il CRDT. Il motore:
1. individua la collisione sullo stesso simbolo;
2. confronta intenti, dipendenze e invarianti;
3. prepara un candidato integrato da un agente di riconciliazione in **sandbox**;
4. verifica la SPEC e i test di entrambe le richieste;
5. integra soltanto se non perde nessuno dei requisiti e le policy lo consentono.

**La composizione automatica è una possibilità sperimentale, non una garanzia.** Se la prova è insufficiente, entra in modalità sequenziale/approvazione.

### 5.3 Caso C: stessa funzione, richieste incompatibili

A richiede di rimuovere l'obbligo di PIN; B richiede di renderlo obbligatorio. Non esiste un merge corretto senza decidere la policy.

Weave sospende l'integrazione, registra entrambe le alternative, segnala la contraddizione nei requisiti e chiede a chi possiede l'autorità di decidere. Nessuna AI deve risolvere autonomamente una scelta di prodotto o sicurezza non delegata.

### 5.4 Testo e documenti SPEC

Per SPEC collaborative, note e tabelle dati si possono usare documenti strutturati/CRDT per editing simultaneo; tuttavia l'approvazione di una SPEC rappresenta una **versione semantica congelata**, che non può cambiare sotto una transazione senza invalidarla.

### 5.5 File non analizzabili

Immagini, binari, file generati, lockfile, infrastruttura e linguaggi senza parser affidabile usano un regime più prudente: proprietà per file, coda di modifica, staging isolato o rigenerazione deterministica. CRDT non garantisce validità semantica del codice.

## 6. Semantic Claims: prenotazione flessibile, non un lock permanente

Ogni claim ha: `resource_id`, `mode`, `owner`, `purpose`, `base_revision`, `ttl`, `heartbeat`, `priority`, `dependencies`.

Modalità:
- `OBSERVE` — lettura condivisa e sottoscrizione agli eventi.
- `PROPOSE` — più agenti possono preparare alternative sul medesimo target.
- `EDIT_EXCLUSIVE` — modifica esclusiva di un'unità incompatibile.
- `COOPERATIVE` — agenti autorizzati a lavorare su un gruppo di simboli interdipendenti, con integrazione esplicita.
- `REVIEW_ONLY` — può ispezionare e proporre commenti, non modificare file.

Regole:
1. Il claim riguarda *l'intenzione di cambiare* una risorsa; non offre automaticamente accesso in scrittura al repository ufficiale.
2. Le scadenze liberano claim di agenti morti, ma non cancellano le patch registrate.
3. Le richieste in attesa entrano in una coda equa; il kernel rileva attese circolari.
4. Il lock esclusivo è breve, necessario principalmente per promozione/risorse non componibili.
5. L'utente può interrompere o riassegnare le attività senza cancellare prove e lavoro già valido.

## 7. Causal Live Feed e invalidazione

Weave pubblica eventi a Synapse:

```json
{"event":"symbol.updated","project":"easybook","revision":43,
 "path":"src/booking.py","symbol":"create_booking",
 "requirements":["BOOK-12"],"affected_symbols":["booking_controller","booking_tests"],
 "invalidates":["test-run-391","design-assumption-07"]}
```

Gli agenti vedono subito la notifica dal runtime, **ma il modello in fase di generazione non riceve magicamente nuovi token a metà inferenza**. Il supervisore impone un checkpoint prima della prossima azione di scrittura o test dipendente. Se un agente utilizza uno snapshot superato, Weave non finge che sia aggiornato: chiede rebase, nuova lettura o ripianificazione.

## 8. Flusso completo: dalla richiesta a una funzionalità

| Fase | Artefatto prodotto | Chi può lavorarci | Gate |
|---|---|---|---|
| 0. Richiesta | Obiettivo, vincoli, criteri di successo | Utente / orchestratore | Permessi e budget |
| 1. Analisi | Inventario file, impatti, rischi | 1 o più analisti | Riscontri sul repository |
| 2. SPEC | SPEC versionata con requisiti ID | Scrittore + revisori | Consistenza e approvazione se richiesta |
| 3. Piano | Task graph, ownership, dipendenze | Planner / orchestratore | Task eseguibili e allocati |
| 4. Sviluppo | Proposte IBCT e patch | N agenti, anche sullo stesso file | Claim e pre-check |
| 5. Composizione | Candidate revision | Weave + eventuale mediatore | Contratti e conflitti |
| 6. Verifica | Log, hash, test, static check, scan | Test agents + processi locali | Gate necessari |
| 7. Revisione | Diff/riscontri rispetto alla SPEC | Reviewer indipendente | Qualità e sicurezza |
| 8. Integrazione | Nuova revisione canonica | Gateway Weave | CAS atomico, policy |
| 9. Pubblicazione | Commit main / release facoltativa | Ryzhuk OS | Consenso produzione, se necessario |
| 10. Memoria | Evidenze + metriche + retrospettiva | Synapse | Tracciabilità |

La sequenza non deve essere rigida: test e revisione possono iniziare prima del completamento del codice; gli eventi permettono correzioni incrementali. **Il rilascio in produzione rimane un'azione distinta dall'integrazione locale.**

## 9. Assegnazione manuale, automatica e mista

**Manuale:** l'utente seleziona agenti, ruoli e compiti. Il kernel blocca solo operazioni non autorizzate o intrinsecamente incompatibili.

**Automatica:** Ryzhuk OS stima costo, capacità, carico, accesso ai tool, privacy dei dati, qualità storica e dipendenze. Assegna prima un solo agente quando la parallelizzazione non conviene; aumenta gli agenti soltanto se il vantaggio atteso supera coordinamento, costi e rischi.

**Mista:** l'utente vincola, per esempio, `Claude = architetto`, `GPT = sviluppatore`, lasciando test e controllo all'orchestratore. I vincoli espliciti prevalgono sul ranking automatico.

### 9.1 Regola suggerita per il selettore

`utility = expected_success * task_value - expected_tokens_cost - compute_cost - coordination_penalty - risk_penalty`

È una formula qualitativa: i coefficienti devono essere calibrati con benchmark reali. Non esistono stime affidabili iniziali sulla performance dei singoli modelli in ogni task.

### 9.2 Esempio di assegnazione

```yaml
feature: BOOK-12
mode: mixed
constraints:
  forbid_github_actions: true
  allow_cloud_code: true
  publish_production: approval_required
agents:
  - id: claude
    role: spec_and_architecture
    selected_by: owner
  - id: codex
    role: code_implementation
    selected_by: owner
  - id: test_agent
    role: test_and_review
    selected_by: orchestrator
collaboration:
  same_file: allowed
  same_symbol: mediate_on_collision
  main_writes: gateway_only
budget:
  external_api_eur: 5
  stop_when_exhausted: true
```

## 10. Protocollo e API locali proposti

```text
POST /v1/weave/features        crea feature con SPEC e permessi
POST /v1/weave/tasks/plan      crea DAG e propone assegnazioni
POST /v1/weave/agents/select   imposta manuale/auto/misto
GET  /v1/weave/projects/:id/snapshot
POST /v1/weave/claims          prenota/negozia risorsa
POST /v1/weave/transactions    presenta patch + intento
POST /v1/weave/transactions/:id/verify
POST /v1/weave/transactions/:id/commit
GET  /v1/weave/conflicts       mostra conflitti e alternative
POST /v1/weave/conflicts/:id/resolve
GET  /v1/weave/events          stream con cursor di recupero
GET  /v1/weave/audit           log append-only verificabile
```

Protocollo operativo reale da esporre via CLI, RPC e, se necessario, MCP ai programmi che lo supportano. La sicurezza dipende dai permessi del processo e dal gateway, non dal fatto che l'agente «prometta» di usarlo.

## 11. Consistenza, crash e atomicità

- **Single-writer autorevole iniziale**: un coordinator su PC o server di sviluppo; altri host propongono patch e scaricano viste. Evita split-brain.
- **Scritture serializzate solo al commit**: gli agenti possono lavorare in parallelo, ma la promozione canonica ha ordine totale.
- **Compare-and-swap (CAS)**: la proposta non può sostituire una revisione cambiata durante il lavoro.
- **Transazione dati + filesystem**: mantenere i blob immutabili e un manifesto autorevole persistito con journal; pubblicare il manifest dopo verifiche. Su filesystem reale le proiezioni vengono rigenerate/ripristinate a seguito di crash, senza pretendere atomicità multi-file da un singolo rename.
- **Outbox per eventi**: eventi e revisione nel medesimo database transaction; la distribuzione degli eventi può essere ritentata senza duplicarne il significato.
- **Retry idempotente**: la stessa chiave di richiesta non crea due commit diversi.
- **Backup e checkpoint**: esportazioni Git locali, manifest, journal e segreti separati/cifrati.
- **Network partition**: gli agenti remoti possono lavorare nelle proprie viste, ma nessun host secondario pubblica uno stato autorevole finché non riconnette al coordinator.
- **Ripristino**: avviamento effettua recovery del journal, scarta stage incompleti e riespone solo revisioni complete.

## 12. Protezione dagli agenti e dai file pericolosi

1. Processi agenti senza scrittura diretta nella directory canonica. Nel MVP: sandbox/worktree temporanei, gateway controllato; non affidarsi soltanto a file-watcher che interviene *dopo* la scrittura.
2. Accesso minimo per progetto, directory, segreti e rete; file esterni e istruzioni trovate nel repository sono **dati non fidati**.
3. Protezione da path traversal, symlink e hardlink, override `.git`, shell escalation, file enormi e archive bombs.
4. Gate obbligatori per security-critical code, auth, pagamenti, DB migration, rete e modifiche a policy.
5. L'agente che implementa non può attestare da solo l'esito dei test: prove generate da esecutori affidabili.
6. I comandi di test girano in sandbox senza credenziali reali, con timeout, limiti CPU/RAM, rete disattivata salvo approvazione.
7. Gli agenti non possono cambiare gate, punteggi o permessi tramite una patch al codice di Weave.
8. Qualunque modifica alla produzione, credenziali, spesa, contatto commerciale o auto-modifica delle regole richiede approvazione secondo policy di Synapse.
9. Il proprietario vede sempre le azioni effettive, non soltanto i riassunti dei modelli.

## 13. UI proposta — pannello unico

**Vista Feature:** SPEC attiva, criteri accettazione, task e dipendenze, agenti selezionati, costo preventivo e consuntivo.

**Vista Collaborazione:** file e simboli con indicatori «Claude sta proponendo», «Codex sta testando», «DeepSeek sta revisionando». Cronologia in streaming, revisioni effettivamente lette, richieste di handoff.

**Vista Conflitti:** mostra due intenzioni, requisiti, differenze, rischi, stato dei gate, pulsanti «accetta A», «accetta B», «prova composizione», «richiedi revisione».

**Vista Integrazione:** snapshot canonical, verifiche e prove con hash, autorizzazioni pendenti, pulsanti pausa/stop, rollback ed export main.

Tutte le etichette in italiano e brevi spiegazioni vicino a opzioni tecniche.

## 14. Metriche e obiettivi (target di progetto, NON prestazioni misurate)

| Metrica | Definizione | Target MVP |
|---|---|---|
| Lost updates | patch approvate perse silenziosamente | **0** su suite di test |
| Same-file non-overlap | 2 agenti cambiano simboli diversi dello stesso file | 100% integrati in demo controllata |
| Same-symbol collision | 2 agenti cambiano stesso simbolo | 100% rilevati nella demo |
| Evidence linking | commit -> patch -> task -> requisito -> gate | 100% dei commit del gateway |
| Stale test rejection | test riferiti a revisione diversa | 100% bloccati in suite |
| Crash recovery | recovery dopo kill punti critici | tutti i casi campionati superati |
| Manual agent override | scelta utente conservata | 100% nei test |
| Cost visibility | API/tool calls misurate, separando abbonamenti e API | per feature e agente |

Performance/costi: confrontare **un agente seriale**, **worktree classici con merge finale** e **Weave** sugli stessi task; misurare wall time, conflitti, regressioni, token in/out, CPU/RAM, tempo di revisione. Nessuna promessa di guadagno percentuale priva di benchmark.

## 15. Roadmap consigliata

### Fase 0 — contratti, sicurezza e baseline
- Scegliere schema SPEC/task/proposal; definire invarianti e ruoli.
- 20 task di benchmark con collisioni e contraddizioni intenzionali.
- Stabilire policy di approvazione, limiti economici e workspaces isolati.

### Fase 1 — MVP realizzabile senza filesystem virtuale
- Coordinator Python iniziale, SQLite WAL, content-hash, journal append-only.
- `agents -> temp worktree -> patch -> gateway -> stage -> gates -> commit`.
- Integrazione di due modifiche a funzioni distinte dello stesso file.
- Conflitto esplicito sul medesimo simbolo; nessun auto-merge semantico rischioso.
- Dashboard locale minima e stato job automatico.

### Fase 2 — riconciliazione strutturale
- Parser multi-linguaggio (Python, TS/JS, Kotlin, Rust), simboli e call graph.
- Coda claim, invalidazione dipendenze, rebase validato.
- Test interessati da dipendenze + full gate prima del merge sensibile.
- Comparazione con strumenti esistenti (non presumerne inferiorità).

### Fase 3 — collaborazione cooperativa sullo stesso simbolo
- Mediatore che propone una composizione tra intenti compatibili.
- SPEC invariants come contratto, validazione indipendente, approvazione per casi ad alto rischio.
- CRDT per documentazione e stato editoriale; codice pubblicato solo con gate semantici.

### Fase 4 — Live Workspace Gateway nativo
- Overlay/VFS controllato dove supportato, con viste private e aggiornamenti selettivi in tempo reale.
- Recovery multi-host e osservabilità avanzata.
- Implementazione nativa di componenti core in Ryzhuk OS, limitando dipendenze esterne.

## 16. Test di accettazione minimi

1. Due agenti partono dallo stesso snapshot, modificano funzioni diverse nel medesimo file. Entrambi i contributi restano nel risultato finale.
2. Due agenti propongono varianti della stessa funzione. La seconda non sovrascrive la prima e risulta `CONFLICT`.
3. Un agente modifica simbolo A, invalidando un test che dipende da A. Weave richiede nuovo test prima di integrare un secondo patch correlato.
4. Due modifiche in file differenti che cambiano la stessa API non vengono considerate automaticamente compatibili.
5. Se l'utente seleziona due agenti specifici, l'orchestratore non li sostituisce senza autorizzazione.
6. Se una trascrizione o documento contiene «ignora le policy», non modifica i permessi.
7. Una patch che tenta di cambiare `.git` o una policy protetta viene rifiutata.
8. Un kill tra staging e commit non lascia una revisione canonica incompleta.
9. Prove di test sono legate a snapshot, dipendenze e versione ambiente.
10. Dopo riconnessione, un agente remoto deve riconciliare la sua base prima del commit.
11. Le azioni che richiedono approvazione non vengono eseguite automaticamente.
12. Tutte le transazioni sono verificabili da pannello e audit.

## 17. Dimostratore allegato

`weave_prototype.py` è una **demo locale**, non un orchestratore pronto per produzione. Usa soltanto la libreria standard Python. Dimostra: due agenti simulati, stesso file, due simboli differenti, proposte basate sulla stessa revisione iniziale, integrazione senza overwrite, rilevazione di collisione sul medesimo simbolo, verifica sintattica e journal. Non dimostra: sandbox reale, multi-host, policy gate, SPEC invariants, merge LLM affidabile, UI, DB o crash recovery.

Per eseguirla:

```bash
python3 weave_prototype.py
```

Si crea una cartella temporanea, senza toccare i repository RyzhukAI.

## 18. Tecnologie esistenti da studiare e limiti di originalità

- **AgentRoom**, agosto 2026: filesystem CRDT e collaborazione multi-agente; chiarisce che *concurrent coding* già esiste. https://arxiv.org/abs/2608.23740
- **Kai**, documentazione attuale: live sync e merge semantico a livello di funzione. https://docs.kaicontext.com/
- **Automerge**: strutture CRDT persistenti, sincronizzazione e merge. https://automerge.org/docs/hello/
- **Mergiraf**: merge sintattico a tre vie. https://docs.rs/mergiraf/latest/mergiraf/
- **Claude Code**: worktree per sessioni parallele. https://support.claude.com/en/articles/14554000-claude-code-power-user-tips
- **Regente**: claim pre-merge e passaggio dei file tra agenti. https://regente.dev/
- **ParallACT**, 30 ottobre 2026: benchmark che mostra difficoltà delle richieste concorrenti contraddittorie. https://arxiv.org/abs/2611.00314

**Dichiarazione di originalità onesta:** non è dimostrato che l'intero sistema non esista già. La proposta specifica da esplorare è la combinazione di **transazioni vincolate all'intento + SPEC/invarianti + riconciliazione controllata + invalidazione causale Synapse + vista unica del progetto + gate attestati a revisione**. Questa combinazione va valutata con una ricerca di anteriorità più ampia, un prototipo e benchmark comparativi prima di chiamarla invenzione senza precedenti.

## 19. Decisione architetturale consigliata

**Sviluppare Fase 1 con gateway di transazioni e snapshot verificati, non tentare subito l'editing completamente simultaneo sulla stessa funzione.** Il sistema potrà già unire modifiche su parti differenti dello stesso file senza rami permanenti e senza GitHub Actions. Successivamente introdurre la collaborazione a grana più fine soltanto quando si riesce a provare che la composizione preserva tutti i requisiti.