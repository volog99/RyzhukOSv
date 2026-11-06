# SPEC 005 — Ryzhuk Semantic Fusion e motore di risoluzione dei conflitti

**Data:** 2026-11-06 · **Stato:** proposta + piano di prove, non validata in produzione · **Versione:** 0.2

## 0. Problema

Git capisce sovrapposizioni di righe, un CRDT converge sulle operazioni testuali, ma nessuno dei due dimostra che un codice composto rispetti simultaneamente la SPEC, i test e i vincoli di sicurezza. **Semantic Fusion** opera a livello di intenzioni e dipendenze verificabili, mantenendo un approccio conservativo.

## 1. Cinque livelli di fusione

1. **Testo/linee**: patch con base hash nota; usato solo se il file è semplice e l'unione è non ambigua.
2. **Struttura**: AST/CST, simboli e blocchi identificati da parser, dove supportato; il supporto reale dipende dal linguaggio.
3. **Dipendenze**: import, call graph approssimato, interfacce pubbliche, schema DB e file di configurazione.
4. **Intenti/contratti**: requisiti SPEC ID, invarianti, effetti richiesti e proibiti. Due modifiche apparentemente compatibili a livello sintattico possono contraddirsi qui.
5. **Evidenze**: test deterministici, static checks, scansioni e revisione indipendente; prova conservata per candidate hash.

Un modello generativo può **proporre** una riconciliazione, ma non sostituire i gate deterministici né approvare un proprio intervento security-critical.

## 2. Classificazione dei conflitti

| Classe | Esempio | Esito di default |
|---|---|---|
| `NO_OVERLAP` | modifica docstring vs helper indipendente | auto-candidate |
| `TEXT_OVERLAP` | stesse linee | esame struttura |
| `SYMBOL_OVERLAP` | stessa funzione | composizione mediata facoltativa |
| `INTERFACE_DRIFT` | parametro cambiato, caller non aggiornato | rigenerazione e test chiamanti |
| `INVARIANT_CONFLICT` | disabilita vs obbliga controllo | blocco, decisione umana |
| `SCHEMA_CONFLICT` | migrations con ordine diverso | serializzazione e migrazione testata |
| `POLICY_CONFLICT` | cambia controllo permessi | approvazione proprietario obbligatoria |
| `BINARY_UNMERGEABLE` | immagini, asset non testuali | file-level lock / scelta di versione |
| `UNKNOWN_PARSER` | linguaggio senza parser affidabile | diff conservativo o seriale |
| `STALE_PROOF` | test su hash precedente | riverifica dopo rebase |

## 3. Pipeline Semantic Fusion

```text
proposal A / B
  ↓ verify base + SPEC + scopes
normalize & extract changed symbols
  ↓ changed read/write/dependency sets
classify overlaps and contradictions
  ├─ disjoint + stable deps → compose deterministic candidate
  ├─ same symbol plausible → mediator in sandbox → candidate
  ├─ incompatible / sensitive / opaque → HOLD + resolution ticket
  ↓
static parse & typecheck & contract checks
  ↓
unit + integration + regression + security suite
  ↓
independent reviewer (risk-based)
  ↓
receipt bound to candidate hash
  ↓
CAS promotion (SPEC 003)
```

## 4. Intent-bound changes

Ogni operation della IBCT porta:
- target path e simbolo con qualificazione (`module.Class.method`) oppure file scope;
- fingerprint di simbolo prima del cambiamento, hash dello snapshot di base;
- origine requisito SPEC e risk tag;
- operazione `add_symbol|replace_symbol|delete_symbol|edit_config|rewrite_document|replace_binary`;
- hash blob payload; `reads` e `writes` attesi;
- comportamento da preservare (`invariants`), documentato con test specifici quando possibile.

Le dichiarazioni dell'agente sono indicazioni **non fidate**: il gateway ricalcola l'effettivo diff e i simboli alterati. Se la proposta dichiara `create_booking` ma tocca anche `.github/...`, rifiutare.

## 5. Esempio completo sullo stesso file

Snapshot 41: in `src/booking.py` esiste `create_booking(name)`.
- Claude A: requisito `BOOK-R10`, valida il nome e rifiuta stringhe vuote.
- GPT B: requisito `BOOK-R11`, aggiunge un audit event alla stessa funzione.
- Se A e B presentano la **stessa funzione riscritta**, non basta scegliere «l'ultimo».
- Fusion apre un ticket composizione, crea un candidato C che incorpora entrambi i requisiti e conserva il comportamento precedente.
- Si verificano `test_empty_name`, `test_audit`, `test_valid_booking`, `test_no_side_effect_on_error`; si confrontano imports, firma e versione SPEC.
- Se il reviewer rileva che la funzione registra in audit anche le richieste rifiutate e la SPEC non specifica il comportamento, la scelta rimane `HOLD` finché un criterio è chiarito.
- Solo il candidato C verificato diventa nuovo snapshot; A e B restano nello storico e non vengono cancellati.

Questo è un modello di progettazione, **non** una capacità generale già dimostrata.

## 6. Strategie di composizione

**Automatico e deterministico:** patch che modificano simboli distinti con hash precisi e dipendenze intatte; ordinamento deterministico delle operazioni; nessuna modifica a lockfile o migrazioni senza regole dedicate.

**Mediato:** agente riconciliatore produce un terzo diff **da zero sui due intenti e sulla base aggiornata**, non un concatenamento cieco; deve allegare matrice `requirement -> test/evidence`. Intervento distinto da chi ha prodotto A e B quando sensibile.

**Sequenziale:** quando è più sicuro, applica prima A, aggiorna base di B, riprepara B con test su nuovo head. L'esito è riproducibile.

**Decisione del proprietario:** se A e B cambiano requisiti o permessi in modo incompatibile, non risolvere con punteggi generativi o voti tra modelli.

## 7. Test e gate specifici di fusione

Classi di test:
- **Parse / format / static typing**: fallimento blocca promozione.
- **Behaviour**: per ogni requisito nuovo e requisito precedente interessato, eseguire test pertinenti; attenzione alla coverage apparente.
- **Regression**: suite esistente sul candidate hash.
- **Integration**: API pubbliche, DB e dipendenze a monte e a valle.
- **Security**: segreti, injection, dipendenze, permessi, file manifest.
- **Property/metamorphic**: input generati e invarianti in task a maggior rischio.
- **Differential**: confronto A, B, candidato C e baseline quando esiste un oracle affidabile.

Una receipt contiene `candidate_revision`, `tool_digest`, `test_suite_digest`, `exit_status`, `observed_outputs_hash`, `runner_identity`, `started_at`, `finished_at`, `sandbox_profile`, `logs_ref`. Un test «passato» senza questi dati è informativo, non autorizzativo.

## 8. Dipendenze: invalidazioni differenziate

- `symbols_changed` e `public_api_changed` derivano da diff e parser.
- Un cambiamento alla firma pubblica invalida risultati di integrazione sui caller; un cambiamento solo alla logica interna può richiedere regression mirata ma non rigenerare tutte le SPEC.
- Per DB migrations, lockfile e config build, la invalidazione è conservativa e può coinvolgere tutto il progetto.
- Se cambia `SPEC_hash`, la catena `task -> proposal -> receipt` viene rimessa in verifica e decisione, anche se il file non cambia.
- Non cancellare prove precedenti: indicarle `valid_for_revision=X` e `invalid_for_head=Y`.

## 9. Evitare illusioni di correttezza

Il giudizio di un LLM è una **ipotesi di revisione**. Una prova verificabile deve usare, quando possibile, strumenti deterministici. Anche una suite verde non dimostra assenza di bug non coperti; l'interfaccia deve distinguere `VERIFIED_BY_GATES` da `PROVEN_CORRECT` (quest'ultimo generalmente non dichiarabile).

## 10. Priorità linguaggi

**MVP**: Python + TypeScript/JavaScript, usando parser disponibili e patch standard, con fallback prudente.  
**Seconda fase**: Kotlin, Go, Rust.  
**Terza fase**: frontend AST transforms cross-file, migrations e documentazione con editor CRDT.  
**Sempre**: `unsupported` porta a comportamento seriale, mai «fusione garantita».

## 11. Criteri di accettazione

`FUS-01` Nessun dato perso silenziosamente tra A e B.  
`FUS-02` Due simboli distinti modificati da base identica possono essere uniti dopo nuovi gate.  
`FUS-03` Stesso simbolo con invarianti diversi genera ticket e candidate C separato.  
`FUS-04` Contraddizione tra requisiti blocca merge anche se il codice compila.  
`FUS-05` Parser mancante forza fallback seriale.  
`FUS-06` Patch inattesa fuori dai path dichiarati rifiutata.  
`FUS-07` Test falliti impediscono promozione anche se il reconciler propone `APPROVE`.  
`FUS-08` Cambio HEAD durante il test invalida receipt prima di commit.  
`FUS-09` Cambio SPEC rende obsoleta decisione del mediatore.  
`FUS-10` Reviewer indipendente richiesto per auth/pagamenti/segreti/permessi.  
`FUS-11` Schema migration simultanea non si unisce automaticamente.  
`FUS-12` Simulazione avversaria con patch malevola resta confinata alla sandbox.

## 12. Componenti da studiare/riusare, senza fare dipendere Weave da essi

- Tree-sitter: parsing incrementale e simbologia (https://github.com/tree-sitter/tree-sitter).
- ast-grep: ricerca e riscrittura strutturale (https://github.com/ast-grep/ast-grep).
- Git worktree/diff/merge: base versionata e isolamento (https://git-scm.com/docs/git-worktree).
- Automerge: testo collaborativo di specifiche, **non** merge eseguibile garantito (https://automerge.org/docs/reference/documents/conflicts/).

Analizzare licenze e versioni esatte prima di vendorizzare o copiare codice. Una reimplementazione da comportamenti osservabili e documentazione pubblica richiede ugualmente rispetto di copyright, licenze e termini; non aggirare protezioni o segreti.