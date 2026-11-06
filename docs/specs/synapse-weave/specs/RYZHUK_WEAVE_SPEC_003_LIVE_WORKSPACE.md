# SPEC 003 — Ryzhuk Weave Live Workspace Protocol (LWSP)

**Data:** 2026-11-06 · **Stato:** proposta architetturale, non implementata · **Versione:** 0.2  
**Dipendenze:** SPEC 001 Synapse, SPEC 002 Weave · **Priorità:** P0 / fondamenta del MVP

## 0. Obiettivo in termini semplici

Permettere a due o più agenti di **lavorare sul medesimo progetto e perfino sullo stesso file**, simultaneamente o uno dopo l'altro, senza sovrascritture nascoste. La vista «progetto unico» è logica: ogni agente modifica una proiezione isolata del progetto, invia proposte e riceve le nuove revisioni. La sola autorità che promuove il codice è il **Workspace Gateway**.

**Non significa** che i processi dei diversi provider condividano un filesystem remoto scrivibile in modo incontrollato. Quella soluzione produrrebbe corruzioni e conflitti difficili da ricostruire.

## 1. Oggetti autorevoli

| Oggetto | Identità immutabile / versionata | Descrizione |
|---|---|---|
| `project` | `project_id` | Spazio di fiducia e configurazione di progetto |
| `snapshot` | `revision_id` (hash manifest canonico) | Versione ufficiale dei file, metadati e riferimenti |
| `blob` | SHA-256 contenuto byte | File o payload immutabile |
| `spec` | `spec_id`, `spec_revision`, `spec_hash` | Contratto requisiti congelato |
| `work_unit` | `task_id` | Unità pianificabile, con prerequisiti e gate |
| `proposal` | `transaction_id` | IBCT, proposta immutabile associata alla sua base |
| `claim` | `claim_id`, `fencing_token` | Permesso temporaneo di preparare interventi |
| `promotion` | `promotion_id` | Passaggio del puntatore ufficiale ad altro snapshot |
| `gate_receipt` | `receipt_id` | Prova che un controllo ha girato su uno specifico candidate hash |

Ogni path è relativo alla radice del progetto, normalizzato e confrontato con regole esplicite per piattaforma. I blob sono immutabili: cambiare file significa pubblicare una nuova revisione, non mutare lo storico.

## 2. Composizione fisica proposta

```text
Ryzhuk OS
  ├── Synapse Kernel (celle, dipendenze, invalidazione)
  ├── Agent Director (SPEC 004; task, scheduling, costi)
  └── Weave Workspace Gateway
       ├── Canonical Manifest Store (revisioni/metadata, SQLite WAL locale)
       ├── Content Addressed Blob Store (SHA-256, con GC sicuro)
       ├── Claim + Lease Service (fencing; expiration)
       ├── Proposal Inbox (patch IBCT e artefatti)
       ├── Fusion Engine (SPEC 005)
       ├── Verification Runner (SPEC 006)
       ├── Atomic Promotion (CAS con journal/outbox)
       └── Change Feed (cursor monotono, ri-lettura su gap)

Agente A → vista isolata A → proposal ┐
Agente B → vista isolata B → proposal ├→ gateway → snapshot verificato
Agente C → vista isolata C → proposal ┘
```

**MVP:** un singolo host autorevole con DB e blob su disco locale; worker su altri host parlano attraverso API autenticate, non montano il DB con NFS. Per SQLite WAL esiste un solo writer e il WAL è progettato per processi sullo stesso host (https://www.sqlite.org/wal.html). Una seconda macchina può essere solo worker/proposer, non secondo leader autorevole.

## 3. Regola di consistenza

- Lo snapshot `head` di un progetto è **singolo e serializzato**; nessun agente può scriverlo direttamente.
- Ogni proposta dichiara **base revision**, **SPEC hash**, **read set**, **write set**, **test set** e **intent**.
- La pubblicazione avviene con compare-and-swap su `head`: se cambia durante i test, la proposta non viene promossa; deve essere ricostruita su nuova base e riverificata.
- La visione in tempo reale è uno stream di eventi, **non** un mutamento nel contesto già inviato a una chiamata LLM. Al prossimo checkpoint prima dell'azione il runtime deve richiedere la revisione aggiornata.
- Una `accepted proposal` è **diversa** da `committed`: una patch approvata in una coda non è codice ufficiale finché la sua promozione non è persistita.

## 4. Protocollo di scrittura (MUST)

1. **Open**: il worker apre sessione autenticata per project/task e riceve `head_revision`, diritti e limiti.
2. **View**: materializza i file richiesti o un worktree alla revisione assegnata; per i file sensibili applica regole di accesso.
3. **Claim**: registra intenzione su simboli o file; il claim serve a pianificare, non concede accesso a `head`.
4. **Propose**: consegna una IBCT con blob patch immutabile, base/read/write set, test richiesti, evidenze ed `idempotency_key`.
5. **Preflight**: schema, permessi, path, dimensioni, hash, requisiti, dipendenze, segreti e collisioni.
6. **Reconcile**: verifica dipendenze rispetto all'head più recente, ricostruisce la candidate revision, apre la mediazione se necessario.
7. **Verify**: compilazione/test/scan in sandbox, su candidate hash esatto, con log e receipt indipendente.
8. **Approve**: controlli umani/policy previsti dalla sensibilità dei cambiamenti.
9. **Promote**: transazione DB atomica che verifica `expected_head`, aggiorna `head`, salva decisione, receipt e outbox evento.
10. **Project**: il working tree canonico, se presente, è una proiezione derivata dall'head. Può essere ripristinato dopo crash; non rappresenta l'autorità primaria.

## 5. Edizione dello stesso file: regole operative

| Tipo modifiche | Esempio | Politica |
|---|---|---|
| Simboli distinti, dipendenze stabili | due funzioni nel medesimo `.py` | `AUTO_CANDIDATE` + test su nuova head |
| Testo non eseguibile (SPEC in draft) | due sezioni documentazione | editing strutturato/CRDT opzionale; approvazione congela versione |
| Stessa funzione, interventi compatibili | controllo input + logging | composizione mediata, suite di entrambi + reviewer separato |
| Stessa funzione, requisiti contraddittori | PIN obbligatorio vs opzionale | `HUMAN_DECISION_REQUIRED` |
| Configurazione sicurezza, DB migration, lockfile, infra | manifest dipendenze | seriale + gate forti, senza merge automatico ingenuo |
| Binari, immagini, file generati, file senza parser | asset e build output | lock per file o rigenerazione; no fusione semantica |

I claim sullo stesso file possono coesistere in modalità `PROPOSE` o `COOPERATIVE`. I write lock `EDIT_EXCLUSIVE` sono corti e circoscritti alle risorse incompatibili; il commit è sempre serializzato.

## 6. Transazione e crash recovery

1. Scrivere blob e fsync secondo policy di durabilità; verificare hash.
2. Creare candidate manifest, eseguire gate e conservare receipt con `candidate_hash`.
3. Dentro **una transazione SQLite** controllare `expected_head`, appendere decisione e outbox e cambiare puntatore canonico.
4. Un dispatcher pubblica eventi outbox con delivery almeno una volta. I consumer deduplicano con `event_id`; `seq` permette replay dopo disconnessione.
5. Al riavvio: recuperare DB, verificare che tutti i blob referenziati esistano; transazioni non promosse restano in coda; la vista dei file è ricreabile.
6. Garbage collection solamente quando nessun manifest/receipt/snapshot/checkpoint autorizzato referenzia più i blob.
7. `rollback`: nuova promozione esplicita che punta a contenuti equivalenti allo snapshot passato; non cancellare audit e storico.

**Limite:** non esiste un singolo rename atomico che aggiorni simultaneamente decine di file fisici e il DB. Per questo l'autorità è il manifest atomico, non una cartella mutabile.

## 7. Claim lease e fencing

Per ogni claim: `resource`, `owner`, `mode`, `head_revision`, `lease_until`, `epoch`, `fencing_token`, `task_id`. L'epoch cresce quando il lease scade o viene riassegnato. I worker con un fencing token precedente **non possono** promuovere nuove proposte per quel claim. I payload già depositati rimangono disponibili e auditabili. Server time è autorevole; clock client non determina scadenza.

## 8. API v1 proposte

```text
POST /v1/weave/sessions                   → session + scopes + revision
GET  /v1/weave/projects/{id}/head         → canonical revision
GET  /v1/weave/projects/{id}/manifest/{rev}
POST /v1/weave/claims                     → claim_id + fencing_token
POST /v1/weave/claims/{id}/heartbeat
POST /v1/weave/transactions               → IBCT idempotente
GET  /v1/weave/transactions/{id}           → stato, evidenze, conflitti
POST /v1/weave/transactions/{id}/verify
POST /v1/weave/transactions/{id}/promote  → atomic CAS / rejection
GET  /v1/weave/projects/{id}/events?after=123
GET  /v1/weave/projects/{id}/diff?from=...&to=...
```

Risposte di errore stabili: `STALE_BASE`, `CLAIM_EXPIRED`, `FENCING_REJECTED`, `POLICY_DENIED`, `SPEC_STALE`, `DEPENDENCY_CHANGED`, `CONFLICT_UNRESOLVED`, `GATE_FAILED`, `RECEIPT_MISMATCH`, `APPROVAL_REQUIRED`, `HEAD_MOVED`, `BUDGET_EXCEEDED`, `INVALID_PATH`, `UNSUPPORTED_FILE_TYPE`. Ogni errore ha `retryable` booleano, `details` sanitizzati e `correlation_id`.

## 9. Protezioni di filesystem e cross-platform

- Rifiutare percorsi assoluti, `..`, null byte, symlink/hardlink pericolosi, device path, traversal via archivi, scrittura di `.git` e cartelle riservate.
- Norme esplicite per case-folding Windows/Linux; conflitti `foo.ts` vs `Foo.ts` sono bloccati in progetti cross-platform.
- Confronto byte per hash; preserve mode eseguibile / encoding / line endings come metadati del manifest, senza normalizzazioni implicite del contenuto.
- Evitare esecuzione di pre/post-hook Git non fidati durante materializzazione o merge.
- Rifiutare snapshot se la scansione rileva file speciali o risorse fuori quota.
- I test di agenti non ricevono segreti di sviluppo, produzione o credenziali GitHub.

## 10. Test di accettazione specifici

`WS-01` Due patch su simboli distinti dello stesso file conservano entrambe le modifiche, test passano.  
`WS-02` Due patch sulla stessa funzione non vengono mai sovrascritte silenziosamente.  
`WS-03` CAS concorrente: una sola promozione per expected head; perdente ricalcola.  
`WS-04` Crash tra scrittura blob e promozione non crea head parziale.  
`WS-05` Crash subito dopo promozione e prima della notifica: outbox riemette senza doppio commit.  
`WS-06` Lease scaduto: vecchio worker respinto anche se ritorna online.  
`WS-07` File binario o migration non ricevono un merge arbitrario.  
`WS-08` Modifica SPEC dopo i test invalida la receipt.  
`WS-09` Una modifica contenente symlink traversal o `.git` è bloccata.  
`WS-10` Prova di rollback ripristina contenuto precedente e conserva audit.

## 11. Non-obiettivi del MVP

Collaborazione live carattere-per-carattere dentro l'editor, filesystem virtuale con overlay kernel, multi-leader consensus, sincronizzazione neurale KV tra provider commerciali, editing non mediato del checkout ufficiale. Queste idee possono essere studiate **dopo** il gateway sicuro.

## 12. Domande da misurare

- Quante candidate revision richiedono ricostruzione dopo HEAD_MOVED?
- Tempo medio di promozione con 2, 4, 8 agenti; quanto si perde in contesa?
- Quante collisioni per simbolo generano modifiche compatibili dopo mediazione?
- Quanto storage storico consumano blob, receipt, log e checkpoint?
- Qual è il costo di isolamento dei worker sul PC locale e sui VPS?

**Decisione:** realizzare l'MVP su SQLite WAL + file immutabili, con Worktree di Git come vista temporanea ove utile; introdurre un message bus esterno solo quando le misure lo giustifichino. Nessuna dipendenza da GitHub Actions.