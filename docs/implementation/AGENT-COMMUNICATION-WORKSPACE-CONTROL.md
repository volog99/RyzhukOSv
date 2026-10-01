# Agent Communication Layer e Workspace Control Panel

Stato: specifica tecnica completa  
Data: 2026-10-01  
Repo: `RyzhukAI/RyzhukOS`  
Collegato a:

- `docs/implementation/ROUTER-STUDIO-MODEL-INTELLIGENCE.md`
- `docs/implementation/DIVISION-AUTO-CONFIGURATOR.md`
- `docs/implementation/LOCAL-FORGE-GITEA-WORKSPACES.md`

## 1. Obiettivo

Ryzhuk OS deve permettere a piu modelli AI, divisioni e ruoli di lavorare insieme in modo efficace, economico e controllabile. Gli agenti non devono comunicare tramite chat lunghe o rileggere file interi. Devono usare workspace condivisi, messaggi strutturati, riferimenti ad artifact, patch mirate, indici del codice e broker di contesto.

Questa specifica definisce:

- come gli agenti comunicano tra loro;
- come lavorano su file senza rileggere tutto;
- come si modificano file grandi con patch sicure;
- come si indicizzano repo e workspace;
- come si controlla tutto da un pannello unico;
- come si riduce consumo token mantenendo qualita e sicurezza.

Nome modulo:

`Agent Communication Layer`

Nome pannello:

`Workspace Control Center`

## 2. Ricerca e basi tecniche

La progettazione usa pattern e standard reali:

| Riferimento | Idea utile | Uso in Ryzhuk OS |
| --- | --- | --- |
| MCP | Collegare AI a dati, tool e workflow esterni tramite risorse e strumenti | Esporre workspace, file, repo, task e patch come resources/tools. |
| A2A | Agenti interoperabili con task, messaggi, parti, artifact e contesto | Definire protocollo interno agent-to-agent. |
| OpenAI apply_patch | Modelli generano diff strutturati invece di riscrivere file | Patch Engine sicuro per modifiche AI. |
| Language Server Protocol | WorkspaceEdit, TextEdit, rename/create/delete, failure handling | Modifiche multi-file versionate e transazionali. |
| Tree-sitter | Parsing incrementale e syntax tree aggiornabile | Indice simbolico e lettura mirata di funzioni/componenti. |
| Yjs | Shared types e sync automatico per app collaborative | Stato collaborativo live per workspace e UI. |
| Automerge | CRDT local-first, merge automatico e storico cambiamenti | Workspace offline-first e convergenza tra agenti/device. |
| LangGraph persistence | Checkpoint e store per memoria breve/lunga | Stato agenti, resume, retry, human-in-the-loop. |

Fonti:

- MCP introduction: https://modelcontextprotocol.io/docs/2026-07-28/getting-started/intro
- Anthropic MCP announcement: https://www.anthropic.com/news/model-context-protocol
- A2A specification: https://google-a2a.github.io/A2A/specification/
- OpenAI apply_patch: https://developers.openai.com/api/docs/guides/tools-apply-patch
- LSP WorkspaceEdit: https://github.com/microsoft/language-server-protocol/blob/gh-pages/_specifications/lsp/3.17/types/workspaceEdit.md
- Tree-sitter: https://tree-sitter.github.io/
- Yjs shared types: https://docs.yjs.dev/getting-started/working-with-shared-types
- Automerge: https://github.com/facebookincubator/automerge
- LangGraph persistence: https://docs.langchain.com/oss/python/langgraph/persistence

## 3. Principi non negoziabili

- No full file by default: nessun agente riceve file interi se basta un range, simbolo o diff.
- Structured messages: gli agenti comunicano con messaggi tipizzati, non chat infinite.
- Artifact references: passare riferimenti a file/artifact, non contenuto copiato.
- Patch-first editing: modifiche tramite diff/patch, non overwrite completo.
- Context budgets: ogni richiesta ha limite token e motivo.
- Workspace as source of truth: stato, task, decisioni e artifact vivono nel workspace.
- Repo as product source: codice e file prodotto vivono in Gitea/Git.
- Review before merge: ogni modifica significativa passa da review e Owner Gate se rischiosa.
- Local-first: indicizzazione, cache, patch e broker devono funzionare in locale.
- Explainable: ogni scambio, patch e routing deve essere tracciabile.

## 4. Architettura

```mermaid
flowchart TD
    A[Workspace Control Center] --> B[Agent Message Bus]
    A --> C[Context Broker]
    A --> D[Patch Engine]
    C --> E[Workspace Index]
    C --> F[Repo Index]
    D --> G[Local Forge / Gitea]
    B --> H[Division Front Agents]
    B --> I[Project Coordinator]
    B --> J[Specialist Roles]
    A --> K[Governor]
```

### 4.1 Agent Message Bus

Canale interno per messaggi strutturati tra agenti, ruoli, divisioni e progetto.

### 4.2 Context Broker

Servizio che risponde a domande di contesto usando workspace, memoria, repo e indici.

### 4.3 Patch Engine

Applica modifiche file tramite diff sicuri, dry-run, validazione, backup e rollback.

### 4.4 Workspace Index

Indice di task, decisioni, file workspace, artifact, handoff, note e memoria.

### 4.5 Repo Index

Indice del codice: file tree, simboli, dipendenze, route, componenti, ownership, rischi.

### 4.6 Workspace Control Center

UI centrale per vedere e controllare comunicazioni, contesto, patch, workspace, repo e costi.

## 5. Agent Message Bus

Gli agenti devono scambiarsi messaggi piccoli e tipizzati.

### 5.1 Tipi messaggio

| Tipo | Uso |
| --- | --- |
| `intent_route` | Front Agent decide destinatario. |
| `task_assignment` | Direttore assegna task a ruolo. |
| `context_request` | Ruolo chiede informazioni al broker. |
| `context_answer` | Broker risponde con sintesi e fonti. |
| `handoff` | Passaggio lavoro tra ruoli/divisioni. |
| `artifact_created` | Segnala nuovo file/output. |
| `patch_proposal` | Propone modifica file. |
| `review_request` | Richiede review AI/Owner. |
| `review_result` | Esito review. |
| `blocker` | Segnala blocco. |
| `decision_record` | Registra decisione importante. |
| `cost_warning` | Avvisa consumo o limite. |

### 5.2 Schema messaggio

```json
{
  "message_id": "msg_01",
  "type": "handoff",
  "project_id": "pagina-donazioni",
  "task_id": "DON-014",
  "from": "copywriting.copywriter",
  "to": "web_dev.frontend_developer",
  "summary": "Testo hero approvato per tono emozionale.",
  "artifact_refs": ["project://pagina-donazioni/files/copy/hero-v2.md"],
  "context_refs": ["decision://pagina-donazioni/DEC-03"],
  "requested_action": "Inserire testo nella HeroSection senza cambiare layout pricing.",
  "max_context_tokens": 800,
  "priority": "normal",
  "requires_ack": true
}
```

### 5.3 Regole comunicazione

- Ogni messaggio deve avere `type`, `task_id` o `project_id`, `from`, `to`, `summary`.
- Gli artifact vanno referenziati con URI, non copiati.
- Se un agente vuole contenuto, deve fare `context_request`.
- Messaggi oltre limite devono essere compressi dal Broker.
- Ogni handoff deve dire cosa e gia stato fatto e cosa serve dopo.

## 6. Context Broker

Il Context Broker e il riduttore token principale. Deve rispondere a richieste mirate.

### 6.1 Input

```json
{
  "request_id": "ctx_01",
  "requester": "web_dev.frontend_developer",
  "task_id": "DON-014",
  "need": "capire dove modificare la CTA hero e quali vincoli rispettare",
  "allowed_sources": ["project_workspace", "repo_index", "division_memory"],
  "max_answer_tokens": 1000,
  "detail_level": "focused"
}
```

### 6.2 Output

```json
{
  "answer": "Modifica HeroSection in src/pages/DonationPage.tsx. La CTA deve usare 'Sostieni il progetto'. Non cambiare il blocco PayPal/IBAN. Mantieni tono premium emozionale.",
  "file_targets": [
    {"path": "src/pages/DonationPage.tsx", "symbol": "HeroSection", "lines": "80-145"},
    {"path": "src/styles/donation.css", "selector": ".hero-cta", "lines": "40-78"}
  ],
  "workspace_refs": ["brief.md#goal", "decisions.md#DEC-03"],
  "confidence": 0.88,
  "missing_info": [],
  "token_estimate": 410
}
```

### 6.3 Strategie broker

| Strategia | Descrizione |
| --- | --- |
| exact lookup | Recupera per ID preciso: task, decisione, artifact. |
| semantic search | Cerca per significato in workspace/repo. |
| symbol lookup | Trova funzione, componente, classe o route. |
| dependency lookup | Mostra file collegati al target. |
| diff lookup | Mostra cambi recenti rilevanti. |
| summary lookup | Restituisce sintesi compressa. |
| escalation | Se confidenza bassa, chiede info o usa modello migliore. |

## 7. Task Capsule

Ogni ruolo deve ricevere una capsula piccola, sufficiente per lavorare.

```json
{
  "task_id": "DON-014",
  "role": "frontend_developer",
  "goal": "Aggiornare CTA hero pagina donazioni",
  "acceptance_criteria": [
    "CTA visibile sopra la piega",
    "testo aggiornato",
    "nessuna modifica al blocco pagamenti",
    "layout mobile invariato o migliorato"
  ],
  "context_budget_tokens": 2500,
  "read_plan": [
    "brief.md#goal",
    "src/pages/DonationPage.tsx#HeroSection",
    "src/styles/donation.css#.hero-cta"
  ],
  "write_scope": [
    "src/pages/DonationPage.tsx",
    "src/styles/donation.css"
  ],
  "forbidden_scope": [
    "src/pages/Pricing.tsx",
    ".env"
  ],
  "output_contract": "patch_and_test_report"
}
```

## 8. Patch Engine

Il Patch Engine modifica file senza riscriverli interamente.

### 8.1 Formati supportati

| Formato | Uso |
| --- | --- |
| unified diff | standard review e Git. |
| structured patch | create/update/delete file con schema JSON. |
| LSP WorkspaceEdit | multi-file, text edits, rename/create/delete. |
| semantic edit | modifica per simbolo, poi tradotta in patch. |

### 8.2 Pipeline patch

1. Agente propone patch.
2. Patch Engine valida path e scope.
3. Dry-run su working tree.
4. Controllo contesto byte-exact o versioned edit.
5. Preview diff in UI.
6. Risk scanner.
7. Approvazione automatica solo se policy lo consente.
8. Applica patch su branch task.
9. Esegue formatter/test mirati.
10. Salva evento, diff e risultato.

### 8.3 Regole sicurezza

- Vietato overwrite completo salvo file nuovo o approvazione esplicita.
- Vietati path traversal e file fuori repo/workspace.
- Patch atomiche per file critici.
- Backup o commit pre-change prima di apply.
- Rollback disponibile.
- Se patch fallisce, restituire errore breve al modello.

### 8.4 Output patch result

```json
{
  "patch_id": "patch_01",
  "status": "applied",
  "files_changed": ["src/pages/DonationPage.tsx"],
  "insertions": 2,
  "deletions": 1,
  "tests_run": ["npm run test -- DonationPage"],
  "risk_level": "low",
  "preview_url": "forge://RyzhukAI/ryzhukai-net/pulls/7"
}
```

## 9. Repo Index

Il Repo Index permette editing mirato.

### 9.1 Indici richiesti

| Indice | Funzione |
| --- | --- |
| file tree | Elenco file e cartelle. |
| symbol index | Funzioni, classi, componenti, hook, route. |
| import graph | Dipendenze tra file. |
| route index | Pagine, API route, endpoint. |
| style index | CSS class, Tailwind usage, design tokens. |
| test index | Test collegati ai file. |
| ownership index | Divisione/ruolo responsabile. |
| risk index | File sensibili: auth, pagamenti, env, deploy. |
| recent diff index | Modifiche recenti. |
| semantic index | Ricerca naturale locale. |

### 9.2 Tree-sitter

Usare Tree-sitter per linguaggi supportati, perche e un parser incrementale capace di costruire e aggiornare syntax tree in modo efficiente. Serve per sapere dove sono componenti, funzioni e blocchi senza mandare tutto il file al modello.

Fallback:

- regex strutturate per linguaggi non supportati;
- LSP se disponibile;
- file outline generato da modello economico solo quando serve.

### 9.3 File read modes

| Modalita | Quando usarla |
| --- | --- |
| outline | Prima lettura file grande. |
| symbol | Modifica funzione/componente specifico. |
| range | Serve solo una sezione. |
| dependency slice | Serve contesto import/uso. |
| full file | Solo se file piccolo o indispensabile. |
| summarized full file | File grande ma serve visione generale. |

## 10. Workspace State con CRDT/Event Log

Per workspace avanzati serve stato collaborativo e recuperabile.

### 10.1 Scelta consigliata

- Event log append-only come fonte audit.
- SQLite per query UI e stato indicizzato.
- CRDT opzionale per documenti collaborativi live.
- Git/Gitea per codice e prodotto.

### 10.2 Yjs / Automerge

Yjs e adatto a editor collaborativi e shared types sincronizzati. Automerge e adatto a local-first, offline, merge automatico e storico cambiamenti.

Uso consigliato:

| Caso | Tecnologia |
| --- | --- |
| task board live | Yjs o event log + SQLite. |
| note collaborative | Yjs. |
| stato offline-first tra PC/mobile | Automerge o event log sincronizzato. |
| codice sorgente | Git, non CRDT. |
| patch AI su codice | Git branch + Patch Engine. |

Regola: non usare CRDT per sostituire Git nel codice. Usare Git per prodotti, CRDT/event log per workspace/state.

## 11. Observation Masking e log compression

I modelli non devono ricevere log interi.

Regole:

- Tool output vecchi vengono sostituiti con summary.
- Test log lunghi diventano failure digest.
- Chat agenti diventa decision/task history compressa.
- Si conserva sempre raw log nel workspace, ma non si invia tutto.

Esempio:

```json
{
  "raw_log_ref": "logs/test-run-2026-10-01.log",
  "digest": "2 test falliti in DonationPage: CTA text mismatch e mobile snapshot changed.",
  "relevant_lines": ["120-148", "260-272"],
  "send_to_model": true
}
```

## 12. Workspace Control Center

Pannello unico per tutte le nuove funzioni.

Percorso UI consigliato:

`Plancia Centrale > Workspace Control`

### 12.1 Sezioni principali

| Sezione | Scopo | Descrizione breve UI |
| --- | --- | --- |
| Overview | Stato generale workspace/agenti/repo | `Controlla lavori, agenti, repository e contesto attivo.` |
| Projects | Project Workspace | `Apri o crea spazi di lavoro per progetti.` |
| Divisions | Division Workspace | `Gestisci uffici AI, ruoli e luoghi di lavoro.` |
| Local Forge | Gitea/repository | `Versiona codice e file prodotto in locale.` |
| Agent Bus | Messaggi tra agenti | `Vedi come le AI si passano task e informazioni.` |
| Context Broker | Recupero informazioni | `Controlla cosa viene letto e quanti token consuma.` |
| Patch Center | Modifiche file | `Approva, rifiuta o confronta patch AI.` |
| Indexes | Indici workspace/repo | `Mantieni aggiornate mappe di file, simboli e memoria.` |
| Costs | Token e modelli | `Monitora consumo per progetto, divisione e ruolo.` |
| Governance | Permessi e Owner Gate | `Decidi cosa puo fare l'AI da sola.` |
| Audit | Log e storico | `Ricostruisci chi ha fatto cosa e perche.` |
| Settings | Config avanzata | `Configura limiti, cache, patch e sicurezza.` |

### 12.2 Overview

Mostrare:

- progetti attivi;
- workspace creati oggi;
- agenti attivi;
- messaggi agent-to-agent/minuto;
- patch in attesa;
- PR aperte;
- context requests;
- token risparmiati stimati;
- errori/bottleneck;
- stato Gitea;
- stato indici.

### 12.3 Agent Bus UI

Tabella messaggi:

| Campo | Descrizione |
| --- | --- |
| Tipo | Handoff, context request, review, patch. |
| Da/A | Agente mittente e destinatario. |
| Task | Task collegata. |
| Sintesi | Riassunto breve. |
| Token | Token stimati. |
| Stato | Inviato, letto, risposto, bloccato. |
| Fonti | Artifact/context refs. |

Azioni:

- apri messaggio;
- mostra catena task;
- comprimi conversazione;
- blocca agente;
- reinvia a ruolo diverso;
- crea decisione da messaggio.

### 12.4 Context Broker UI

Mostrare ogni richiesta:

- chi ha chiesto;
- cosa ha chiesto;
- fonti cercate;
- file/range letti;
- risposta inviata;
- token usati;
- token risparmiati stimati;
- confidence;
- missing info.

Controlli:

| Controllo | Descrizione UI |
| --- | --- |
| Max risposta | `Limita quanto contesto puo ricevere un agente.` |
| Fonti abilitate | `Scegli se puo leggere repo, workspace, memoria o log.` |
| Usa full file | `Permette lettura file intero solo quando necessario.` |
| Chiedi conferma su file sensibili | `Blocca letture di auth, pagamenti, segreti o deploy.` |
| Cache risposte | `Riusa risposte frequenti senza richiamare modelli.` |

### 12.5 Patch Center UI

Mostrare:

- patch proposte;
- file modificati;
- diff;
- rischio;
- test suggeriti/eseguiti;
- branch;
- PR collegata;
- reviewer;
- pulsanti `Approva`, `Rifiuta`, `Chiedi correzione`, `Applica in sandbox`, `Rollback`.

Descrizioni UI:

| Funzione | Descrizione |
| --- | --- |
| Dry-run | `Prova la patch senza modificare davvero i file.` |
| Scope check | `Verifica che l'AI tocchi solo file autorizzati.` |
| Risk scan | `Cerca modifiche pericolose prima dell'applicazione.` |
| Preview diff | `Mostra esattamente cosa cambiera.` |
| Rollback | `Torna allo stato precedente se qualcosa non va.` |

### 12.6 Indexes UI

Controlli:

| Indice | Descrizione UI |
| --- | --- |
| File tree | `Mappa cartelle e file dei repository.` |
| Symbol index | `Trova funzioni, componenti e classi senza leggere file interi.` |
| Semantic index | `Permette ricerca per significato nei progetti.` |
| Workspace index | `Collega task, decisioni, file e artifact.` |
| Risk index | `Segna file sensibili o pericolosi.` |
| Rebuild index | `Ricostruisce gli indici se sembrano obsoleti.` |

## 13. Token Budget Guard

Ogni agente e workflow deve avere limiti.

| Scope | Limite configurabile |
| --- | --- |
| agent message | max token per messaggio. |
| context answer | max token risposta broker. |
| task capsule | max token iniziali. |
| file read | max righe o simboli. |
| review | max diff/context. |
| project daily | max token/giorno. |
| division daily | max token/giorno. |

Se limite superato:

1. comprimi;
2. usa riferimenti;
3. chiedi conferma;
4. usa modello economico/local;
5. blocca se rischio alto.

## 14. Governance e sicurezza

Owner Gate obbligatorio per:

- full file read su file sensibili;
- patch su auth, payments, deploy, env;
- merge PR;
- cancellazione file;
- rename massivo;
- generazione segreti;
- sync verso GitHub/cloud;
- aumento token budget;
- disattivazione risk scanner.

Ogni azione deve registrare:

- chi l'ha richiesta;
- modello usato;
- fonti lette;
- file toccati;
- diff;
- costo stimato/reale;
- risultato;
- decisione Owner/Governor.

## 15. Data model

```sql
CREATE TABLE agent_messages (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL,
  project_id TEXT,
  task_id TEXT,
  sender TEXT NOT NULL,
  recipient TEXT NOT NULL,
  summary TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  token_estimate INTEGER,
  status TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE context_requests (
  id TEXT PRIMARY KEY,
  requester TEXT NOT NULL,
  project_id TEXT,
  task_id TEXT,
  need TEXT NOT NULL,
  sources_json TEXT NOT NULL,
  answer_json TEXT,
  confidence REAL,
  token_estimate INTEGER,
  created_at TEXT NOT NULL
);

CREATE TABLE workspace_indexes (
  id TEXT PRIMARY KEY,
  scope_type TEXT NOT NULL,
  scope_id TEXT NOT NULL,
  index_type TEXT NOT NULL,
  status TEXT NOT NULL,
  checksum TEXT,
  metadata_json TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE patch_proposals (
  id TEXT PRIMARY KEY,
  project_id TEXT,
  repository_id TEXT,
  task_id TEXT,
  proposer TEXT NOT NULL,
  patch_format TEXT NOT NULL,
  patch_json TEXT NOT NULL,
  risk_level TEXT NOT NULL,
  status TEXT NOT NULL,
  dry_run_result_json TEXT,
  applied_result_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE token_budget_events (
  id TEXT PRIMARY KEY,
  scope_type TEXT NOT NULL,
  scope_id TEXT NOT NULL,
  event_type TEXT NOT NULL,
  estimated_tokens INTEGER,
  saved_tokens INTEGER,
  model_id TEXT,
  metadata_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
```

## 16. API Ryzhuk OS

| Metodo | Path | Scopo |
| --- | --- | --- |
| POST | `/api/agents/messages` | Invia messaggio strutturato. |
| GET | `/api/agents/messages` | Lista messaggi bus. |
| POST | `/api/context/request` | Richiede contesto al Broker. |
| GET | `/api/context/requests` | Audit richieste contesto. |
| POST | `/api/tasks/:id/capsule` | Genera task capsule. |
| POST | `/api/patch/propose` | Propone patch. |
| POST | `/api/patch/:id/dry-run` | Simula patch. |
| POST | `/api/patch/:id/apply` | Applica patch con policy. |
| POST | `/api/patch/:id/rollback` | Rollback. |
| GET | `/api/indexes/status` | Stato indici. |
| POST | `/api/indexes/rebuild` | Ricostruisce indici. |
| GET | `/api/control/workspace` | Stato pannello controllo. |
| PATCH | `/api/control/policies` | Aggiorna limiti e permessi. |

## 17. Workflow esempio

### 17.1 Modifica sito senza rileggere tutto

1. Owner: `Rendi piu forte la CTA della pagina donazioni`.
2. Central Front Agent collega progetto esistente.
3. Project Coordinator crea task `DON-014`.
4. Context Broker trova file/simboli rilevanti.
5. Frontend role riceve Task Capsule.
6. Legge solo `HeroSection` e CSS collegato.
7. Propone patch piccola.
8. Patch Engine fa dry-run.
9. Reviewer legge diff + requisiti.
10. Test mirati.
11. PR Gitea.
12. Owner merge.

### 17.2 Handoff multi-divisione

1. Copy crea testo e artifact.
2. Handoff strutturato a Design.
3. Design produce note UI e artifact.
4. Handoff a Sviluppo Web.
5. Web modifica repo via patch.
6. QA rivede solo diff e output.
7. Project Workspace riceve risultato finale.

## 18. Implementazione a fasi

### T-COMM-01 - Agent Message Bus

Messaggi strutturati, schema, audit UI.

### T-COMM-02 - Context Broker MVP

Lookup task/decisioni/file refs con budget token.

### T-COMM-03 - Task Capsule Builder

Capsule per ruolo con read/write scope.

### T-COMM-04 - Patch Engine

Unified diff, dry-run, scope check, rollback.

### T-COMM-05 - Repo Index

File tree, symbol index, risk index, recent diff.

### T-COMM-06 - Workspace Index

Task, decisioni, handoff, artifact refs.

### T-COMM-07 - Control Center UI

Overview, Agent Bus, Context Broker, Patch Center, Indexes, Governance.

### T-COMM-08 - Token Budget Guard

Limiti, stime, cache, saved tokens.

### T-COMM-09 - CRDT/Event Log Workspace

Event log stabile, Yjs/Automerge opzionali per editing live.

### T-COMM-10 - Advanced Review Flow

Reviewer su diff mirato, Governor risk gate, Owner approval.

## 19. Acceptance criteria

La funzione e pronta quando:

- gli agenti comunicano con messaggi strutturati e tracciabili;
- un ruolo puo chiedere contesto senza ricevere file interi;
- un modello puo modificare un file grande leggendo solo simbolo/range rilevante;
- ogni patch passa da dry-run e scope check;
- il Patch Center mostra diff e rollback;
- il Context Broker mostra fonti, token e confidence;
- Repo Index trova funzioni/componenti/route;
- Workspace Control Center controlla tutte le nuove funzioni;
- token budget e governance sono applicati per progetto, divisione e ruolo;
- Gitea/Local Forge resta il posto dei file prodotto, non la memoria del lavoro;
- workspace e repo possono lavorare insieme senza duplicare contesto.

## 20. Decisione consigliata

Ryzhuk OS deve implementare un sistema ibrido:

- A2A-style interno per agenti e task.
- MCP-style resources/tools per workspace, file, repo e patch.
- Git/Gitea per file prodotto e storico codice.
- Patch Engine per modifiche piccole e sicure.
- Tree-sitter/LSP per leggere codice per simboli e range.
- SQLite/event log per audit e UI.
- Yjs/Automerge solo dove serve collaborazione live/local-first.
- Workspace Control Center come plancia unica per controllare tutto.

Questa architettura riduce token, migliora sicurezza, evita riletture inutili e permette a modelli diversi di lavorare insieme senza perdere controllo sui file.
