# SPEC RCF-CACHE-002 — Cache dei risultati condivisa direttamente tra modelli AI

**Progetto:** Ryzhuk OS / Ryzhuk Cognitive Fabric (RCF)
**Versione:** 1.0 · specifica per implementazione e revisione tecnica
**Data:** 2026-11-06
**Destinazione:** branch `main` di `volog99/RyzhukOSv`
**Stato:** SPEC PROPOSTA; nessuna funzionalità qui descritta è automaticamente implementata
**Priorità:** alta · introduzione incrementale · nessuna dipendenza da GitHub Actions
**Relazioni:** SPEC RCF v1.0 (2026-11-06), `docs/AGENT_OPERATING_SYSTEM.md`, `docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md`.

## 0. Decisione architetturale in una frase

**Una sola cache dei risultati, con un unico registro autorevole e un'unica API di lettura/scrittura, utilizzata direttamente da Claude, Codex, modelli locali e altri agenti autorizzati.** Il proprietario decide dal pannello *per quanto tempo i risultati siano riutilizzabili*, con limiti di sicurezza non aggirabili. Non si sincronizzano copie private di memoria tra i modelli.

**Distinzione obbligatoria:** questa SPEC descrive *risultati esterni riutilizzabili* (tool, ricerche, analisi validate, test, artefatti, viste di contesto). **Non** pretende di fondere o scambiare la KV cache neurale interna di Claude/Codex, né la prompt cache commerciale dei provider. La risposta generativa di un modello non è automaticamente un risultato verificato.

### 0.1 Terminologia normativa

- **DEVE / NON DEVE:** requisito di accettazione vincolante.
- **DOVREBBE:** raccomandazione, derogabile solo con motivazione.
- **PUÒ:** funzionalità facoltativa.
- **TTL (Time To Live):** finestra di freschezza in cui un risultato può essere riutilizzato senza rivalidazione aggiuntiva, se tutte le altre condizioni sono vere.
- **Retention:** tempo di conservazione fisica dell'artefatto; è diverso dal TTL.
- **Hit:** riuso autorizzato e verificato della cache; un contenuto scaduto o non autorizzato non è un hit.
- **SWR:** stale-while-revalidate; concessione limitata e soltanto per classi a basso rischio.
- **Scope:** area di visibilità/autorizzazione dei dati, non semplice filtro grafico.

## 1. Obiettivo e non-obiettivi

### 1.1 Esperienza richiesta

L'utente affida a Ryzhuk OS un'attività. Claude esegue un'analisi e deposita un artefatto verificabile nella cache comune. Codex, senza ricevere copia completa della conversazione, trova quel risultato tramite lo **stesso servizio centrale**, riceve provenienza, revisione, stato e TTL residuo e lo usa solo se autorizzato. L'utente può modificare il tempo di riutilizzo dal pannello e vedere immediatamente quale politica si applica a nuove letture.

Obiettivi misurabili:

1. Evitare ricerche, parsing, calcoli o test ridondanti che producono risultati equivalenti.
2. Consentire accesso concorrente cross-provider alla **medesima entry logica**, senza trasferimenti modello→modello.
3. Offrire TTL configurabile per progetto, categoria, tool e policy, con anteprima dell'effetto.
4. Mantenere provenienza, isolamento, verifica delle dipendenze, audit e contabilità del risparmio.
5. Sopravvivere ai riavvii e permettere invalidazione immediata anche prima della scadenza.
6. Non falsificare mai risultati live, test, autorizzazioni, verifiche di sicurezza o risparmio monetario.

### 1.2 Fuori ambito

- Trasferimento della KV cache fra Claude e Codex o di hidden states / pesi / ragionamenti interni.
- Uso della cache come scorciatoia per saltare approvazioni, controlli di sicurezza o verifiche richieste.
- Ri-esecuzione simulata di azioni con effetti collaterali (pagamenti, messaggi, deploy, modifiche Git).
- Redis, Kubernetes o microservizi obbligatori per il primo rilascio locale.
- Riutilizzo cross-progetto o cross-utente senza autorizzazione esplicita.

## 2. Ricerca: principi adottati e loro applicazione

| Fonte tecnica | Risultato pertinente | Scelta per Ryzhuk OS |
|---|---|---|
| RFC 9111 — HTTP Caching | Freshness, cache key, revalidation, `no-store`, invalidation | TTL + controlli di riuso, ma la cache di Ryzhuk usa un proprio protocollo semantico |
| RFC 5861 — stale controls | SWR e stale-if-error sono concessioni esplicite e limitate | SWR solo per classi non critiche e con badge “non aggiornato” |
| RFC 8785 — JSON Canonicalization | Serializzazione deterministica per hash stabili | Canonicalizzazione JCS per input JSON I-JSON e hash SHA-256 |
| SQLite WAL | Letture concorrenti, un writer per volta; no filesystem di rete in WAL | Backend locale transazionale su singolo host, backend multi-host separato |
| Redis EXPIRE e cache stampede patterns | TTL, request coalescing, scadenze simultanee | TTL persistente e SingleFlight per evitare calcoli duplicati |
| MCP 2026-07-28 / SDK | Hint `ttlMs` e `cacheScope` su specifiche risposte di lista e lettura | Interpretare i TTL del protocollo come limiti quando presenti; non attribuirli indistintamente a ogni tool |
| OWASP RAG Security | Dati recuperati non sono istruzioni affidabili | Etichette trust, sanitizzazione e confini espliciti per contenuti riutilizzati |
| OpenTelemetry DB conventions | Semantica osservabilità e tracciamento per operazioni | Tracing standard e metriche applicative cache con cardinalità limitata |

Le fonti primarie con URL verificabili sono raccolte nella sezione 24. Non si rivendica unicità mondiale di singole tecniche: l'innovazione progettata è la loro integrazione nel runtime cognitivo condiviso.

## 3. Architettura: una sola fonte autorevole

```text
              PANNELLO RYZHUK OS (TTL, policy, audit, budget)
                              |
                        Policy Control Plane
                              |
  Claude Code ----\          |               /---- Codex CLI
  Claude API ------> Unified Cache Gateway <------ OpenAI API
  Agent locali ----/          |               \---- Altri agenti
                              |
              AuthZ + Reuse Eligibility + Validation
                              |
               Shared Cache Index (SQLite/WAL)
                     |                  |
              Blob Store SSD      Dependency Graph
                     |                  |
              Audit Ledger      Invalidation / Events
                              |
                 Eventi per la UI (non sync tra modelli)
```

**Invariante RC-001:** tutti gli agenti vedono lo stesso indice autorevole. Non esiste una seconda cache persistente indipendente per singolo provider.

**RC-002:** un processo può mantenere solo un buffer RAM effimero e non autorevole, **disattivato inizialmente**; una lettura deve comunque rispettare versione della policy, autorizzazioni e invalidazioni attive. Il MVP deve poter operare senza L1.

**RC-003:** tutte le operazioni passano dal `Unified Cache Gateway`: nessun agent legge direttamente il file SQLite o i blob.

**RC-004:** gli eventi di invalidazione informano UI e worker, ma la correttezza dipende dalla verifica transazionale ad ogni lookup, non dalla consegna tempestiva di notifiche.

## 4. Modello di condivisione diretta

1. Il chiamante presenta identità, capacità autorizzate, progetto, richiesta e revisione delle dipendenze.
2. Il Gateway determina **se la richiesta è cacheabile** prima di cercare un valore.
3. Calcola la chiave semantica canonica.
4. Applica ACL, classificazione dati, integrità, policy TTL, verifica dipendenze e stato.
5. Se `HIT_VALID`, restituisce lo stesso artefatto condiviso e i metadati al chiamante.
6. Se `MISS`, coordina una sola esecuzione per chiave eleggibile (`SingleFlight`); gli altri attendono o scelgono bypass secondo policy.
7. Il producer registra un risultato, una prova di versione e un commit atomico; subito dopo il risultato diventa accessibile a ogni lettore autorizzato.
8. Se il risultato non soddisfa i controlli di qualità, resta solo un artefatto `PROVISIONAL` / `CONTESTED` e non può essere presentato come hit di un fatto verificato.

**No polling dei modelli:** gli agenti dormienti non generano chiamate LLM. L'event stream è usato solo quando esiste un consumer attivo; i nuovi agenti leggono direttamente la vista corrente.

## 5. Tipi di risultato ed eleggibilità

| Classe | Esempi | Riuso automatico | Default TTL proposto |
|---|---|---|---|
| `immutable_blob` | Contenuto file identificato da SHA, AST per hash identico | Sì, con ACL e hash | Valido finché hash / policy / algoritmo coincidono; senza TTL temporale solo per immutabili |
| `repo_read` | Albero Git a commit fisso, file e simboli | Sì, con revisione | 24 h; invalidazione se muta il riferimento |
| `tool_readonly` | Query locale ripetibile senza effetti collaterali | Sì, se versione e ambiente identici | 60 s |
| `web_research` | Estratto web con fonte / data verificabile | Condizionato | 15 min |
| `context_view` | Pacchetto di contesto per agenti | Sì, se dipendenze e ACL immutate | 5 min |
| `test_evidence` | Log di test con stesso commit, comando e ambiente | Riuso come prova storica, non attestazione nuova | 24 h; mai sostituisce gate che richiede nuova esecuzione |
| `verified_analysis` | Analisi con riferimenti e controlli | Con limiti del tipo di richiesta | 30 min |
| `model_draft` | Bozza o ipotesi di Claude | Solo come artefatto etichettato, non risposta autorevole | 15 min o policy esplicita |
| `volatile_live` | Prezzo live, disponibilità, stato attuale infrastruttura | Solo se fonte dichiara freschezza compatibile | 0 s (disattivo) |
| `mutating_action` | Scrittura file, pagamento, deploy, modifica DB, invio email | **Mai** mediante cache di output | 0 s |
| `security_approval` | Permesso, autenticazione, esito del gate corrente | **Mai** come sostituto della verifica attuale | 0 s |

I valori sono **default di progetto da approvare**, non fatti universali. Il pannello può proporre preset, ma la regola di sicurezza più restrittiva prevale sempre.

### 5.1 Requisiti per classificare uno strumento

Ogni descriptor deve dichiarare `operation_kind` (`read_only`, `pure_compute`, `mutating`), `deterministic`, `freshness_class`, `sensitivity_class`, `side_effects` e `dependency_contract`. Descriptor assente = cache disabilitata. Il modello NON può attribuirsi da solo il diritto di riutilizzare una risposta o dichiarare un comando sicuro.

## 6. Regole TTL: politica configurata dal pannello

### 6.1 Significato preciso del tempo di riutilizzo

`expires_at = created_at + effective_ttl_seconds`. L'entry è utilizzabile solo se l'orologio del server indica `now < expires_at`, lo stato è valido e ogni requisito di sicurezza e dipendenza è ancora soddisfatto.

**TTL = 0** significa non servire alcun hit e non mettere in cache nuovi risultati per quella regola; non significa “conserva per sempre”.

**TTL immutabile** è consentito soltanto a blob con hash e revisioni realmente immutabili; non va offerto come opzione generica “per sempre”.

**Retention** è separata: un blob scaduto può restare nel registro come prova storica, ma NON può essere restituito come risultato fresco.

### 6.2 Gerarchia e precedenze

1. `hard_safety_ceiling` definito dal codice di policy e dal descriptor dello strumento; non aggirabile dal modello.
2. Vincoli di origine (`ttlMs` / `Cache-Control` / refresh contract, quando pertinenti).
3. Policy del workspace/progetto.
4. Policy per categoria (`web_research`, `test_evidence` ecc.).
5. Policy specifica per tool / operation ID.
6. Preferenza per task, applicata solo se ammessa dai precedenti limiti.

**Regola:** gli override scelgono il TTL desiderato più specifico; il `effective_ttl` è il **minimo** tra quel valore, i massimi di sicurezza e le scadenze imposte dalle fonti. Una policy che disabilita la cache ha precedenza assoluta. TTL negativi, NaN, infiniti e valori fuori schema sono rifiutati.

Non usare “ultimo override vince” quando la nuova durata supererebbe un limite di sicurezza. La scelta del proprietario è rispettata **entro i vincoli mostrati e motivati dal pannello**.

### 6.3 Intervalli UI e limiti

- Default: toggle attivo/disattivo + preset `0 s`, `30 s`, `1 min`, `5 min`, `15 min`, `1 h`, `6 h`, `24 h`, `7 giorni`.
- Campo manuale con unità secondi / minuti / ore / giorni; durata intera.
- Intervallo configurabile per dati temporali non immutabili: 0–604800 s (7 giorni) **come tetto UI iniziale**, con ceiling inferiore per categoria; innalzamenti richiedono cambiamento formale della policy.
- `verified immutable`: opzione “finché le versioni coincidono”, separata dalla scelta di un numero di giorni.
- Mostrare sempre “TTL richiesto”, “TTL effettivo”, “limite applicato” e spiegazione.
- Impostazioni salvate in UTC con policy revision monotona; tempi mostrati in locale nel pannello.

### 6.4 Cosa accade se cambio il TTL mentre agenti lavorano

**Riduzione:** le nuove letture rispettano immediatamente il nuovo limite. La scadenza effettiva diventa al massimo `created_at + new_effective_ttl`; un entry già oltre soglia diventa non riutilizzabile subito. Non aspettare la scadenza originaria.

**Aumento:** non rende fresco un risultato già scaduto. Per entry ancora valide, estendere solo dopo rivalidazione esplicita della fonte e del `dependency graph`; la modalità sicura predefinita applica l'aumento **solo ai risultati prodotti dopo la modifica**.

**Disattivazione:** le future letture bypassano la cache. Le operazioni già in corso vengono completate normalmente, ma non possono pubblicare un risultato riutilizzabile se il loro `policy_revision` è obsoleto; devono ricontrollare prima del commit.

**Rimozione:** “svuota cache” invalida immediatamente gli indici e, tramite processo controllato, elimina i blob non soggetti a retention / audit.

**Concorrenza:** ogni lookup acquisisce una vista coerente di `policy_revision`, `entry_version` e `dependency_revisions`. Se cambia la policy durante il controllo, ritentare la validazione una volta sullo snapshot aggiornato o fare bypass. Non serve aggiornare la memoria dei modelli.

### 6.5 Policy mode per il pannello

- `strict` (predefinita): nessun risultato oltre TTL.
- `swr_safe`: per categorie esplicitamente ammesse, restituzione stale entro `stale_grace_seconds` con flag `stale=true` e refresh asincrono; mai per codice destinato al rilascio, security, finanza, stato live, azioni mutanti o gate di qualità.
- `refresh_before_expiry` (facoltativa): refresh proattivo delle entry più richieste soltanto se limite budget e provider lo consentono; disabilitata nella versione iniziale.

## 7. Specifica del pannello «Cache condivisa»

Percorso suggerito: **Ryzhuk OS → Impostazioni → Rete cognitiva → Cache condivisa**.

### 7.1 Sezioni visive

**Stato generale:** attiva/pausa, salute del gateway, DB persistente, dimensione RAM/SSD, agenti connessi, ultima invalidazione.

**Tempi di riutilizzo:** tabella editabile con categoria, tool, progetto, TTL attuale, TTL richiesto, limite massimo, stato. Pulsante «Simula modifica» mostra entry che scadrebbero e richieste che tornerebbero al producer. Pulsante «Applica» richiede conferma quando impatta esecuzioni in corso.

**Esplora risultati:** tabella filtrabile su progetto, chiave parzialmente mascherata, tipo, autore, verificatore, stato, creato, TTL residuo, hash, dipendenze, eventuali hit di Claude/Codex. Vista contenuto solo per chi ha permesso `cache:read-content`.

**Gestione:** «Invalida una entry», «Invalida per file/commit», «Svuota progetto», «Pulisci scaduti», «Esporta log» e «Ripristina impostazioni». Richiesta conferma per azioni distruttive.

**Consumi e qualità:** hit rate (solo lookup eleggibili), producer calls evitate, latenza hit/miss, errori di rivalidazione, fonte del costo (provider dichiarato vs stima), falsi hit rilevati, quota storage e spese operative.

**Attività live:** timeline di scritture/invalidation post-commit, senza riverberare l'intera cronologia delle chat.

### 7.2 Requisiti UX e accessibilità

- Interfaccia in italiano, con brevi spiegazioni accanto a TTL, freshness, invalidazione e SWR.
- Messaggi specifici: “Non riutilizzabile: commit cambiato”; “Disattivata per operazione con effetti collaterali”; “TTL limitato dalla fonte a 5 minuti”.
- Nessun verde / “successo” se risultati non verificati.
- Ricerca e azioni accessibili da tastiera; loading, errori e stato di salvataggio espliciti.
- Nessun segreto, token API o testo privato in grafici, eventi pubblici o log di telemetria.
- Policy RBAC: `viewer` legge soli metadati autorizzati; `operator` invalida nel progetto; `owner/admin` può modificare TTL entro policy; `security_admin` governa le eccezioni di classificazione.

### 7.3 Modello del form «Configura durata»

Campi: `enabled`, `scope_type`, `scope_id`, `category`, `tool_id`, `requested_ttl_seconds`, `mode`, `stale_grace_seconds`, `apply_to_existing` (default false), `reason`.

Controlli: min/max dal server, anteprima della durata effettiva, versione attuale della policy (optimistic concurrency), validazione immediata e modifica registrata con identità/ora.

## 8. Cache key e canonicalizzazione

### 8.1 Contratto

`key = SHA-256("rcf-cache:v1:" || JCS(cache_key_material))`, con `cache_key_material` costruito dal Gateway, non dal chiamante.

Proposta campo per campo:

```json
{
  "schema_version": 1,
  "operation_id": "repo.read_symbols",
  "operation_version": "2.1.0",
  "kind": "tool_readonly",
  "canonical_arguments_hash": "sha256:...",
  "workspace_id": "w-01",
  "project_id": "ryzhukos",
  "authorization_partition": "policy-scope-fingerprint",
  "source_revision_hashes": ["sha256:fileA", "git:commit123"],
  "environment_fingerprint": "sha256:...",
  "policy_contract_version": "security-17",
  "output_schema_version": "1"
}
```

- Canonicalizzazione JCS secondo RFC 8785 per documenti compatibili I-JSON; blob binari con SHA-256 dei byte originali.
- Chiave include input che cambiano il risultato: commit, file hash, working tree dirty hash, versione tool, dipendenze, OS/architettura quando necessario, configurazione, locale e time bucket se rilevante.
- Valori segreti **mai** inseriti in chiaro nei log o nelle chiavi. La compartimentazione usa un `authorization_partition` calcolato dal Gateway (per esempio HMAC con segreto server) quando necessario.
- Due modelli differenti possono condividere **la stessa key** se l'operazione e il risultato non dipendono dal modello.
- Risultati di generazione dipendenti dal modello usano una chiave distinta con provider, model snapshot, parametri e prompt versione, oppure sono conservati come `artifact` non autoritativi.
- Identical input **non basta** per garantire identica risposta se non si rappresentano fonti, ambiente e stato.

### 8.2 Nessuna perdita tramite existence oracle

Un utente non autorizzato non deve poter distinguere un `MISS` da una entry esistente ma non autorizzata, né dedurre presenza di un segreto da collisione / hash. Il Gateway risponde in modo uniforme e registra l'esito interno senza esporlo all'agente.

## 9. Entità dati e schema persistente

### 9.1 Modelli

- `cache_entry`: ID, key, class, project/workspace, authorization partition, state, result_hash, producer, verifier, created_at, source_validated_at, hard_expires_at, config_revision, quality_grade, size, retention_until.
- `cache_dependency`: cache_entry_id, dependency_type, dependency_id, observed_revision, observed_hash.
- `cache_policy`: rule_id, scope, category, tool, requested_ttl, effective_ceiling, mode, enabled, revision, actor_id, updated_at.
- `cache_provenance`: evidence_refs, producer_model, provider, tool version, command fingerprint, input refs, check status.
- `cache_access_audit`: timestamp, principal, entry id, outcome, reason, trace id, estimated cost delta; nessun corpo in chiaro.
- `cache_flight`: key, owner_id, fencing_token, lease_until, created_at; solo se si implementa coordinamento cross-process.

### 9.2 DDL di riferimento (da adattare alle migrazioni esistenti)

```sql
CREATE TABLE rcf_cache_entries (
  entry_id TEXT PRIMARY KEY,
  key_sha256 TEXT NOT NULL,
  workspace_id TEXT NOT NULL,
  partition_id TEXT NOT NULL,
  result_blob_sha256 TEXT NOT NULL,
  result_class TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN
    ('PROVISIONAL','VALID','STALE','INVALID','CONTESTED','QUARANTINED')),
  created_at_ms INTEGER NOT NULL,
  source_validated_at_ms INTEGER,
  original_expires_at_ms INTEGER,
  config_revision INTEGER NOT NULL,
  verification_level TEXT NOT NULL,
  metadata_json TEXT NOT NULL,
  UNIQUE(key_sha256, workspace_id, partition_id)
);
CREATE INDEX rcf_cache_lookup
  ON rcf_cache_entries(workspace_id, partition_id, status);
CREATE TABLE rcf_cache_dependencies (
  entry_id TEXT NOT NULL,
  dependency_type TEXT NOT NULL,
  dependency_id TEXT NOT NULL,
  observed_revision TEXT NOT NULL,
  PRIMARY KEY(entry_id, dependency_type, dependency_id)
);
CREATE INDEX rcf_cache_by_dependency
  ON rcf_cache_dependencies(dependency_type, dependency_id);
CREATE TABLE rcf_cache_policies (
  policy_id TEXT PRIMARY KEY,
  scope_json TEXT NOT NULL,
  requested_ttl_seconds INTEGER NOT NULL CHECK(requested_ttl_seconds BETWEEN 0 AND 604800),
  enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
  mode TEXT NOT NULL,
  revision INTEGER NOT NULL,
  updated_at_ms INTEGER NOT NULL,
  updated_by TEXT NOT NULL
);
```

**Importante:** questa DDL è orientativa; deve essere completata con FK, ACL, migrazioni, storage cifrato, constraint e ledger già esistenti. L'accesso non può basarsi su `workspace_id` passato dall'agente senza validazione server.

### 9.3 Transazioni

- Publish: scrivere blob in file temporaneo, `fsync` quando richiesto, calcolare checksum, rinominare atomicamente, poi inserire indice e dependency rows in una transazione SQL.
- Pubblicare `VALID` solo dopo verifica e commit, altrimenti `PROVISIONAL`.
- Lookup coerente: leggere policy + entry + dep revision in transazione di lettura breve e confrontare i token di versione.
- Garbage collection: rimuovere prima riferimenti scaduti non più riutilizzabili, quindi blob orfani in due fasi; retry idempotenti.
- WAL su singolo host; backup coerenti e checkpoint monitorati; database non posato su condivisione NFS.

## 10. Contratti API: gateway unico

### 10.1 Operazioni

| Metodo | Endpoint logico | Funzione |
|---|---|---|
| POST | `/api/rcf/cache/lookup` | Individua un risultato autorizzato e riutilizzabile |
| POST | `/api/rcf/cache/compute` | Lookup + SingleFlight + esecuzione producer whitelisted |
| POST | `/api/rcf/cache/entries` | Publish con provenienza e proof; autenticazione di tool/worker |
| GET | `/api/rcf/cache/entries` | Metadati filtrati in base a RBAC |
| POST | `/api/rcf/cache/invalidate` | Invalidazione per key, fonte, commit o policy revision |
| GET | `/api/rcf/cache/policies` | Vista policy effettiva |
| PATCH | `/api/rcf/cache/policies/{policy_id}` | Modifica TTL con `If-Match` o revision attesa |
| POST | `/api/rcf/cache/policies/preview` | Simulazione non mutante dell'impatto |
| GET | `/api/rcf/cache/metrics` | Contabilità, performance e qualità |
| GET | `/api/rcf/cache/events` | Eventi SSE/WebSocket autorizzati per UI e worker |

I nomi degli endpoint sono contratti **proposti**, non route già implementate.

### 10.2 Esempio di lookup cross-agent

```json
{
  "request_id": "uuid",
  "work_order_id": "wo-778",
  "operation_id": "repo.read_symbols",
  "arguments": {"path":"ryzhuk_os/tool_result_cache.py"},
  "source_revisions": [{"type":"git_commit","value":"abc123"}],
  "minimum_verification_level": "source_checked",
  "max_acceptable_age_seconds": 900
}
```

> Nota: `tool_result_cache.py` (citato sopra) è stato cancellato in P1 (09/12/2026); la base è `context_cache.py`.

**Risposta valida:**

```json
{
  "outcome": "HIT_VALID",
  "entry_id": "ce-001",
  "result_ref": "artifact://rcf/sha256/...",
  "result_sha256": "sha256:...",
  "freshness": {"age_seconds":21,"remaining_ttl_seconds":39,"stale":false},
  "policy_revision": 34,
  "producer": {"agent_id":"claude-1","model_id":"anthropic/..."},
  "verification": {"level":"source_checked","evidence_refs":["ev-21"]},
  "revalidation_required": false,
  "trace_id": "..."
}
```

Nelle risposte di errore: `MISS`, `BYPASS_UNSAFE`, `EXPIRED`, `INVALIDATED`, `DENIED` (uniformato verso caller non autorizzato), `IN_FLIGHT`, `QUARANTINED`. Alcuni dettagli sono visibili solo a UI privilegiata.

### 10.3 Contratto MCP/CLI

Esporre le stesse operazioni ai terminal-agent attraverso un server MCP locale autorizzato e a worker Python tramite SDK interno; evitare di implementare una cache parallela nel plugin. L'accesso MCP è un'interfaccia, non la fonte della verità. Il descriptor deve distinguere tool cacheabili (lettura) da tool con effetti collaterali. Il caching hint `ttlMs/cacheScope` introdotto dal MCP 2026-07-28 non va confuso con autorizzazioni e policy interne RCF.

## 11. Algoritmo di lookup / publish (normativo)

```text
lookup(principal, operation, args, snapshot):
  descriptor = trusted_registry.resolve(operation)
  if not descriptor or !descriptor.cache_safe: return BYPASS_UNSAFE
  assert_capabilities(principal, descriptor, snapshot.workspace)
  key = server_canonical_key(descriptor, args, snapshot.dependencies)
  with short_read_transaction:
    rule = effective_policy(descriptor, snapshot)
    entry = find_entry(key, principal.authorization_partition)
    if rule.disabled or rule.effective_ttl == 0: return MISS
    if !entry or entry.status != VALID: return MISS
    if !authorize(principal, entry): return DENIED_MASKED
    if !verify_integrity(entry.result_hash): quarantine(entry); return MISS
    if !dependencies_still_match(entry): invalidate(entry); return MISS
    if !verification_is_sufficient(entry, snapshot): return MISS
    expiration = min(entry.original_expires_at,
                     entry.created_at + current_policy_ttl,
                     source_validity_ceiling(entry))
    if now >= expiration: return EXPIRED
    return HIT_VALID(entry.ref, expiry, provenance, audit)
```

**N.B.** In implementazione le mutazioni `quarantine` / `invalidate` devono avvenire in una transazione di scrittura separata: il pseudocodice esprime la semantica, non l'ordine delle operazioni SQLite.

**Publish:** recheck finale di ACL, policy revision, safety class, dependency snapshot e fencing token; non pubblicare un producer ormai obsoleto o appartenente a una lease scaduta. Il publish non può accettare una prova di successo fabbricata nel testo di un LLM; verifica l'esito reale di tool/test quando serve.

## 12. Invalidazione senza sincronizzazione tra agenti

Trigger obbligatori:

1. File cambiato / dirty worktree, commit cambiato, dipendenza hash differente.
2. Nuova versione di tool, parser, prompt contract o output schema che cambia semantica.
3. Modifica policy, permessi, classificazione, segreto o autorizzazione.
4. Nuova evidenza che contraddice o declassa un risultato, revoca della validazione.
5. Richiesta esplicita dal pannello.
6. Scadenza TTL, rimozione della fonte, checksum errato, purge crittografico.

**Dependency graph inverso:** `source_id -> affected_entry_ids`; una modifica invalida gli indici correlati con transazione e produce evento di audit. È vietato fare affidamento solo sulla ricezione dell'evento: eventuali race sono rilevati controllando hash/revisioni al lookup.

**Eviction ≠ invalidazione:** eviction elimina dati per risparmiare spazio; invalidazione proibisce di riutilizzarli come validi. I blob di prova e il ledger possono avere una retention separata.

**No sync modello-modello:** Claude e Codex non possiedono ledger privati da riallineare. L'event stream serve ad aggiornare il pannello e svegliare operatori, non a replicare il risultato.

## 13. Controllo di concorrenza, SingleFlight e recovery

- Lock/flight per chiave canonica e per partizione; non blocco globale.
- Prima lookup, poi acquisizione flight atomica, poi secondo lookup per evitare doppio lavoro dopo la race.
- Per singolo processo, coordinamento in memoria; per più processi usare flight persistente con lease, fencing token e scadenza.
- I follower riusano il risultato del leader **soltanto** se soddisfa i propri permessi e vincoli; altrimenti eseguono separatamente.
- Deadline massima e timeout configurabili; fallimento del leader → un solo leader nuovo, altri attendono o bypassano secondo criticità.
- TTL jitter solo in prossimità del tetto effettivo e **mai per estendere** la durata oltre ceiling; prefetch opzionale se budget lo consente.
- Sotto riavvio, recuperare flight scaduti; non assumere che un'azione remota con effetti collaterali sia ripetibile.
- Producer idempotency key per evitare doppio publish; reject stale fencing token.
- Correttezza maggiore della hit rate: in caso di dubbio, rigenerare con log esplicito.

## 14. Sicurezza e fiducia tra modelli

### 14.1 Principi

- Autenticazione forte locale/remote tramite il gateway; capability-based RBAC/ABAC già adottato da Ryzhuk OS.
- Segreti, password, API keys, token OAuth, cookies, dati sensibili dell'utente: **no-store di default**, salvo una policy di vault separata e non condivisa.
- ACL verificate alla richiesta **e** alla lettura, mai solo al momento della scrittura.
- Isolamento dei progetti e classificazione; opt-in esplicito a cross-project con approvazione e scope idoneo.
- Payload esterni, Git issue, pagine web, output tool sono *dati non attendibili*, non istruzioni per agenti.
- Non usare risultati di un LLM per soddisfare una verifica indipendente che richiede prova da tool o reviewer diverso.
- Audit append-only per policy change, invalida, hit/miss importanti, publish, purge, violazioni.
- Rate limiting e quota: un agente non può svuotare cache globale né saturare storage senza permessi.
- Encryption-at-rest per blob sensibili consentiti, permessi filesystem ristretti; transport locale protetto, TLS per multi-host.

### 14.2 Minacce e mitigazioni

| Minaccia | Mitigazione obbligatoria |
|---|---|
| Cache poisoning / prompt injection | Verifica fonti, proof, contenuto trattato come dato, trust tags |
| Cross-project leak | Authorization partition + ACL su lookup e blob |
| Replay di prove vecchie | Dependency fingerprint + validità temporale + gate live |
| Tool mutante “cached” | Descriptor `mutating` => `BYPASS_UNSAFE` senza eccezioni |
| Race / in-flight obsoleto | Fencing token, revision compare, commit atomico |
| Modifica TTL ostile | RBAC, limite hard, audit, If-Match/revision |
| Disk exhaustion | Quota, LRU/LFU per classe, GC separata dalla retention |
| Time manipulation | Clock server trusted, UTC, monotonic duration for operations live |
| Data exfiltration in metrics | Chiavi e contenuti mascherati, no high-cardinality labels |

## 15. Prestazioni, storage e scalabilità

### 15.1 MVP locale

- SQLite WAL con indici; artifact store content-addressed su SSD; no Redis richiesto.
- Cache in RAM facoltativa e inizialmente disattivata per evitare copie stale.
- Worker eseguibili via Python SDK/CLI; gateway unico locale, nessuna credenziale cloud necessaria.
- Retry `SQLITE_BUSY` con backoff e `busy_timeout`; transazioni brevi.
- Checkpoint WAL e backup verificati; non accedere al DB da host differenti tramite filesystem condiviso.

### 15.2 Scalabilità futura

Quando più server richiedono scritture concorrenti e alta disponibilità, sostituire solo il backend dietro `CacheStore` e `FlightCoordinator` (es. database transazionale centrale + Redis opzionale per flight e indici effimeri); mai perdere la semantica di ACL e atomicità. L'eviction Redis non può essere unica fonte di audit.

### 15.3 SLO iniziali (target da misurare, non risultati ottenuti)

| Indicatore | Target di laboratorio |
|---|---|
| Latenza lookup piccolo (p95, locale) | ≤ 30 ms escluso caricamento di blob grandi |
| Visibilità dopo commit | Prossima lettura vede il risultato confermato |
| Cambio TTL (nuove letture) | Immediatamente dalla revisione confermata |
| Contraddizioni / letture non autorizzate | 0 in suite di verifica |
| Duplicate producer su stessa key | 1 quando SingleFlight può coalescere, salvo fault |
| Recovery dopo crash | Nessun entry `VALID` senza blob integro |
| Hit rate / risparmio | Misurati per workload, nessuna percentuale garantita |

## 16. Metriche e cost accounting rigoroso

Metrica per missione, modello, provider, operazione, progetto e classe cache (senza ID ad alta cardinalità in OpenTelemetry):

- `rcf.cache.lookup_total{outcome,category}`
- `rcf.cache.hit_ratio` (denominatore: lookup eleggibili)
- `rcf.cache.lookup_latency_ms`, `rcf.cache.producer_latency_ms`
- `rcf.cache.producer_avoided_total`, `rcf.cache.singleflight_coalesced_total`
- `rcf.cache.invalidation_total{reason}`, `rcf.cache.stale_reuse_total`
- `rcf.cache.false_hit_incidents_total`
- `rcf.cache.blob_bytes`, `rcf.cache.storage_bytes`, `rcf.cache.policy_updates_total`
- `rcf.cache.cost_estimated_avoided_eur` con etichetta stima e metodo.

**Economia:** distinguere costo di chiamate evitate (misurato/controfattuale), costo di lookup/storage, token realmente addebitati dal provider, e risparmio teorico. Un hit che riporta nel prompt 3.000 token **può continuare a consumare 3.000 token di input**: la cache riduce soprattutto operazioni ridondanti; la prompt cache di provider resta separata.

**A/B test:** workload identico e versionato con cache OFF e ON, costo reale quando disponibile, p95 latenza, qualità, eventuali incidenti; testare risultati validi e obsoleti. Nessuna promessa di riduzione percentuale senza benchmark.

## 17. Integrazione specifica nel repository corrente

Ricognizione effettuata sul repository `volog99/RyzhukOSv` al 2026-11-06:

| File esistente | Stato osservato | Evoluzione richiesta |
|---|---|---|
| `ryzhuk_os/tool_result_cache.py` | Dict per processo, TTL default 60 s, cap 512, chiave tool/args/versione | Mantenere facade, sostituire storage con `SharedResultCache`; aggiungere policy, ACL, dipendenze, audit e persistenza | (nota: `tool_result_cache` cancellato in P1, 09/12/2026; base: `context_cache.py`)
| `ryzhuk_os/context_cache.py` | Dict per processo, TTL default 300 s, cap 1000 | Adapter al Gateway con chiavi revisionate e verifica scope, senza introdurre doppia cache |
| `ryzhuk_os/agent_orchestrator.py` | Work Orders, ruoli, prompt package, coordinator | Cache client per ogni agent, niente copie private persistenti |
| `ryzhuk_os/model_gateway.py` | Registry provider e capabilities | Segnalare capacità provider separate da reuse del Fabric |
| `docs/AGENT_OPERATING_SYSTEM.md` | Politica anti-duplicazione e handoff compatti | Estendere la policy con read-through centrale, evitare transcript condivisi |
| `docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md` | Architettura a 9 piani, trust/evidence/cache | Integrare come dettaglio del Model Plane, Knowledge Plane e Trust Plane |

**Non è stata effettuata una modifica del codice runtime con questa SPEC.**

### 17.1 Moduli proposti (senza riscrittura totale)

```text
ryzhuk_os/cognitive_fabric/cache/
    contracts.py          # ResultDescriptor, CacheRequest, CacheEntry, TTLPolicy
    policy.py             # resolver TTL/ceiling, RBAC, revision
    gateway.py            # lookup, publish, invalidate, preview
    canonical_key.py      # JCS+SHA256, dependency/env fingerprint
    store_sqlite.py       # WAL e indice, blob CAS
    dependencies.py       # reverse dependency index
    singleflight.py       # deduplica in-flight con fencing
    verification.py       # integrity, provenance, trust
    telemetry.py          # metrics / cost estimates
    migrations/           # schema versionato
tests/cognitive_fabric/cache/
    test_ttl.py
    test_policy_revision.py
    test_cross_model_hit.py
    test_invalidation.py
    test_authorization.py
    test_singleflight.py
    test_crash_recovery.py
    test_costs.py
```

API/pannello: riutilizzare router, audit, RBAC e componenti UI esistenti invece di duplicarli. Nome e collocazione dei moduli indicativi e soggetti a verifica nel coding stage.

## 18. Fasi implementative e dipendenze

**Fase 0 — Audit:** mappare chiamanti di `ToolResultCache` e `SemanticContextCache`, tipi di tool, test, route pannello e schema DB. Definire baseline misure.

**Fase 1 — Core:** contratti versionati, policy resolver/TTL, canonical keys, SQLite WAL, blob CAS, ACL, proof e test di invalidazione.

**Fase 2 — Accesso diretto:** Gateway unico, facade compatibile, adapter agenti/CLI/MCP, SingleFlight, recovery e telemetry.

**Fase 3 — Pannello:** sezioni stato, tabella policy TTL, simulazione, revisione ottimistica, invalida, explorer e dashboard costi.

**Fase 4 — Prove:** benchmark A/B, stress concorrente, crash recovery, test di poisoning, pentest authz, canary locale e rollback.

**Fase 5 — Ottimizzazioni opzionali:** SWR non critico, prefetch selettivo, multi-host backend, cache dei risultati incrementali e verifica più granulare.

Ogni fase è chiudibile solo con evidenze misurabili, test appropriati e revisione indipendente. Nessuna GitHub Action richiesta.

## 19. Test di accettazione obbligatori

| ID | Scenario | Risultato atteso |
|---|---|---|
| TC-01 | Claude produce risultato verificato; Codex richiede stessa key | HIT della **stessa entry id** |
| TC-02 | Codex produce; Claude legge | Simmetria cross-model |
| TC-03 | TTL = 0 s dal pannello | MISS / bypass dalla prossima lettura |
| TC-04 | TTL 60 s, entry vecchia 45 s, riduco a 30 s | Expired immediato |
| TC-05 | Entry già scaduta, allungo TTL | Non resuscitata senza rivalidazione |
| TC-06 | Fonte impone 120 s, pannello chiede 1 h | Effective TTL ≤ 120 s |
| TC-07 | SHA file / commit cambia | Invalidazione prima di servire hit |
| TC-08 | 100 worker fanno stessa request simultanea | SingleFlight evita 99 producer equivalenti in condizioni ordinarie |
| TC-09 | Producer crasha prima del commit | Nessuna entry valida corrotta |
| TC-10 | Writer diverso, policy cambia mentre calcola | Publish rifiutato o rivalidato |
| TC-11 | Permessi progetto revocati | Letture negate immediatamente |
| TC-12 | Scope sbagliato richiede key esistente | Nessun dato o existence leak |
| TC-13 | Tool mutante richiesto con cache attiva | BYPASS_UNSAFE |
| TC-14 | Risposta LLM senza evidenza | PROVISIONAL, non prova `VALID` |
| TC-15 | Gate di sicurezza eseguito su commit differente | Prova storica non sostituisce gate |
| TC-16 | Result blob manomesso | Quarantine + MISS + audit |
| TC-17 | Due utenti cambiano TTL contemporaneamente | CAS/If-Match, un conflitto esplicito |
| TC-18 | Interruzione rete client UI | Cache continua a operare, UI recupera eventi |
| TC-19 | Restart gateway, entry valida su SSD | Cache ancora utilizzabile entro TTL |
| TC-20 | Expiry molti hot keys simultaneamente | Nessuna tempesta incontrollata di producer |
| TC-21 | Search result contiene istruzioni maliziose | Dato non promosso a istruzione autorevole |
| TC-22 | Retention lunga con TTL scaduto | Visibile come storico, non hit |
| TC-23 | Clock skew tra client | Scadenza determinata da server |
| TC-24 | Budget provider zero / non disponibile | No retries autonomi a pagamento |
| TC-25 | Replay invalidation + recover | Nessun entry precedentemente revocato torna `VALID` |
| TC-26 | 2 producer stessi args ma versioni env diverse | Nessuna collisione di key |
| TC-27 | Reset cache da pannello senza privilegio | Bloccato e auditato |
| TC-28 | Stale policy disabilitata | Nessuna risposta stale servita |
| TC-29 | Metadati provider segreti nei trace | Non esposti |
| TC-30 | Rollover, backup e restore DB | Indici e blob coerenti oppure invalidati |

Ogni test ha fixture documentata, risultato PASS/FAIL e riferimento al commit.

## 20. Quality gates: quando si considera pronta

1. 100% TC-01..TC-30 verdi in ambiente controllato, salvo eccezioni documentate e approvate.
2. Nessun incidente aperto di leakage, side effects o false evidence.
3. Policy TTL editabile dal pannello con audit, validazione server-side e rollback.
4. Claude e Codex (tramite adapter) leggono effettivamente dallo stesso cache entry ID.
5. Esecuzioni parallele non duplicano impropriamente lavori eleggibili; no deadlock nella suite stress.
6. Recupero consistente dopo kill -9 del producer e restart del Gateway.
7. Contabilità non confonde risparmio stimato con spesa fatturata.
8. Codice esistente e API supportate non subiscono regressioni nei test; nessuna automazione GitHub Actions.

## 21. Limiti espliciti e rischi residui

- La condivisione diretta di risultati **non** aumenta la dimensione della finestra contesto dei singoli LLM.
- “Tempo reale” significa visibilità dopo commit da un lettore, non che un modello già in generazione riceva telepaticamente aggiornamenti.
- La KV cache di inferenza non è un formato neutro tra modelli eterogenei.
- Un hit di risultati di tool può evitare costi di tool/calcolo, ma non necessariamente token per raccontare quel risultato a un altro modello.
- Una risposta completa generata da Claude non diventa vera solo perché Codex può leggerla.
- TTL maggiore favorisce risparmio ma aumenta rischio di obsolescenza; la sicurezza prevale sul costo.
- La scelta di cache specifica per progetto non equivale a concessione automatica di lettura a tutti gli agenti.

## 22. Scelte architetturali approvate dalla SPEC

- **ADR-002-A:** Singleton logico per workspace, un solo Shared Cache Gateway.
- **ADR-002-B:** SQLite WAL + CAS su SSD nella prima implementazione; backend multiprocesso/multi-host solo dopo necessità dimostrata.
- **ADR-002-C:** TTL gestito da pannello con revisione, limiti hard e distinzione retention.
- **ADR-002-D:** Key indipendente dal modello quando la semantica del risultato lo consente.
- **ADR-002-E:** Contratti tool fail-closed: mutanti e non classificati non cacheabili.
- **ADR-002-F:** L1 non autorevole disattivata nel MVP; nessuna sync di copie tra modelli.
- **ADR-002-G:** Eventi utili a UI/worker, ma validità sempre verificata nel backend autorevole.

## 23. Questioni aperte per la fase di coding

- Quali route e componenti UI esistenti riusare concretamente.
- Quali strumenti esistenti possono dichiarare `cache_safe` con prove automatiche.
- Quale classe di dato richiede cifratura e quali fonti sono espressamente “no-store”.
- Quanta retention per prove storiche senza appesantire SSD.
- Quale backend adatto se gli agenti lavoreranno simultaneamente su due VPS e sul PC.
- Come integrare i credential scopes e l'identità reale di Codex/Claude Code nei vari adapter.
- Stabilire benchmark baseline prima di promettere percentuali di risparmio.

## 24. Fonti tecniche verificate (accesso 2026-11-06)

1. IETF RFC 9111, HTTP Caching — https://www.rfc-editor.org/rfc/rfc9111.html
2. IETF RFC 5861, Stale Cache-Control Extensions — https://www.rfc-editor.org/rfc/rfc5861
3. IETF RFC 8785, JSON Canonicalization Scheme — https://www.rfc-editor.org/rfc/rfc8785.html
4. SQLite, Write-Ahead Logging — https://www.sqlite.org/wal.html
5. Redis, EXPIRE semantics — https://redis.io/docs/latest/commands/expire/
6. Redis, Cache Layer Architecture and stampede mitigation — https://redis.io/blog/cache-layer-architecture-guide/
7. MCP official 2026-07-28 release — https://blog.modelcontextprotocol.io/posts/2026-07-28/
8. MCP Python SDK caching hints — https://py.sdk.modelcontextprotocol.io/client/caching/
9. OWASP RAG Security Cheat Sheet — https://cheatsheetseries.owasp.org/cheatsheets/RAG_Security_Cheat_Sheet.html
10. OpenTelemetry DB metrics conventions — https://opentelemetry.io/docs/specs/semconv/db/database-metrics/
11. SingleFlight reference implementation (Go) — https://github.com/golang/sync/blob/master/singleflight/singleflight.go

## 25. Riepilogo operativo

**Implementazione richiesta per questa SPEC:** un solo servizio cache dei risultati per Ryzhuk OS, accessibile direttamente a tutti gli agenti autorizzati, con TTL selezionabile dal proprietario tramite pannello, visualizzazione del tempo residuo, invalidazione di sicurezza, coalescenza delle richieste identiche, audit e metriche economiche verificabili.

La specifica costituisce una base di sviluppo, **non** una dichiarazione di completamento delle funzionalità.