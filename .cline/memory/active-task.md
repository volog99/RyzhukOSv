# Active Task

Il prossimo incarico consigliato per questo repository è riprodurre e correggere la ripresa di una missione interrotta. [Stato, prove e priorità](../../docs/STATO-SVILUPPO.md)

## Incarico storico di ottobre

- Obiettivo: Task 1 (P0, avviabilita') e Task 2 (completamento rinomina ADR-059).
- Stato: **Task 1-4 completate** (2026-10-07): la suite `unittest` e' verde
  (`OK (skipped=147)`, 2768 test). Resta rosso il controllo `pytest` del gate
  (Task 5).

## Task 1 - P0: l'app deve partire

- Difetto: `ryzhuk_os/work_orders.py:13` importava `from .codec import register_contract`,
  ma `ryzhuk_os/codec.py` non e' mai esistito in 648 commit
  (`git log --all -- ryzhuk_os/codec.py` vuoto): `ryzhuk_os.server` non era
  importabile e l'app non si avviava da un clone pulito. Presente anche su
  `origin/master` (`6cfb597`).
- Altri tre difetti dello stesso modulo, codice morto mai eseguito:
  registrava un secondo `work-order@1.0` al posto del contratto canonico di
  `ryzhuk_os/contracts/work_order.py` (registro T-004); `WorkOrder` senza
  `to_dict`/`from_dict`; `start()` accettava solo `assigned`.
- Prodotto: import corretto, `CONTRACT_TYPE = "execution-work-order"`,
  `to_dict`/`from_dict`, `start()` accetta `{"ready", "assigned"}`,
  regressione `TestWorkOrderContractIsReachable` in
  `tests/contracts/test_work_order.py`.

## Task 2 - Completamento della rinomina (scelta A del proprietario)

- Difetto: la rinomina ADR-059 aveva lasciato in `agenthub/` 6 file tracciati
  (`contracts/{__init__,development,peer,transport,work_order}.py`,
  `development_workflow.py`). Il loro `__init__.py` importava ~20 moduli assenti
  li', quindi il package non era importabile: 5 moduli di test rossi
  (`Ran 5 tests, FAILED (errors=5)`), fra cui la conformita' delle fixture
  `tests/fixtures/peer_contracts/*.json`.
- Prodotto:
  - `git mv` di `contracts/{development,peer,transport}.py` in
    `ryzhuk_os/contracts/` e di `development_workflow.py` in `ryzhuk_os/`;
  - `agenthub/contracts/__init__.py` e `agenthub/contracts/work_order.py`
    rimossi (la seconda era una copia obsoleta del contratto canonico);
  - `ryzhuk_os/contracts/__init__.py` esporta i 7 nuovi nomi;
  - `WorkOrderStatus` acquisisce `VERIFYING`/`AWAITING_APPROVAL` **in coda**
    all'enum, con commento: `durable.NORMATIVE_ORDER` prende i primi 16 valori
    per posizione, quindi metterli al posto logico avrebbe cambiato il percorso
    normativo gia' persistito;
  - i 5 moduli di test importano da `ryzhuk_os.*`.
- Prove (Linux, Python 3.14.8 in `/tmp/v314`, non l'ambiente del proprietario):
  - i 5 moduli: prima 5 errori, dopo 23/23 OK;
  - `unittest tests.test_durable` + i 5 moduli + `contracts.test_work_order`:
    53/53 OK;
  - suite: 2747 test / 5F / 10E prima, 2765 test / 5F / 5E dopo (i 5 errori
    `agenthub` sono spariti);
  - `ruff check ryzhuk_os tests`: da 60 a 55 errori preesistenti, 0 nei file
    toccati; `mypy` sui 5 file nuovi: nessun problema.
- Flakiness osservata, non causata da questa modifica:
  `test_ryzhuk_os.TestDesktop.test_the_protocol_appears_only_when_a_power_is_on`
  fallisce a volte solo sotto il carico della suite intera (3/3 verde da solo).

## Task 3 - Contratti Work Order: cablaggio mancante

- `LeadAgent.attach_work_order_engine` e `LeadAgent.dispatch` non esistevano,
  mentre il test del livello di orchestrazione li usa e i documenti li
  descrivono: implementati sopra `WorkOrderEngine.create` (stessa persistenza,
  stesse revisioni, stesso Message Bus). `dispatch` fallisce con `ValueError`
  esplicito se manca il motore, se la missione e' ignota o se l'agente non e'
  stato attivato (`OrchestrationState.ACTIVE`), quindi e' fail-closed.
- `tests/test_cost_model_router.py` costruiva `ContractRepository()` senza
  `db`/`lock` (firma attuale): ora usa un SQLite in memoria con `RLock`, come
  gli altri test.
- Lo stesso file dipendeva dai prezzi scaricati sulla macchina: i modelli del
  catalogo OpenAI non sono in `pricing.TABLE`, quindi il Cost Governor li
  considerava gratuiti e `zero_budget` non rifiutava nulla. Il test ora scrive
  un listino proprio in una cartella temporanea (`pricing.CALENDAR_PATH`),
  ripristinato con `addCleanup`.
- `tests/test_model_pipeline_bridge.py` creava un `ModelArtifact` con
  `hash="abc"`: dopo l'attestazione SHA-256 (2026-10-06) il candidato viene
  rifiutato. Il test ora usa un digest valido e una provenienza.
- Aggiunti 3 test per i percorsi di errore di `dispatch`.

## Task 4 - Triage dei 5 fallimenti residui

- `test_role_eval_code_set`: 5 righe del set `code` erano disallineate dal
  sorgente. Causa: il commit "style: autofix Ruff baseline" ha riformattato
  `ryzhuk_os/role_eval.py` e `ryzhuk_os/local_team.py` (fra l'altro unendo le
  f-string multi-riga PEP 701, lasciando `{ x}` con lo spazio). Frammenti e
  domande sono stati riscritti dal sorgente attuale; per code-14 la mutazione e'
  ora sulla riga `return ... - float(` (il `+`), per code-21 il completamento
  usa la forma avvolta della stessa espressione.
- `test_agent_message_bus`: il test non passava `project_id`, quindi il terzo
  messaggio (stesso destinatario e stesso task, altro progetto) risultava
  pendente. Ora il filtro e' esplicito, come dice il nome del test.
- `test_real_weight_lab`: `registry.slot()` restituisce un `ModelSlot` (il
  prodotto usa `.artifact_id` in `model_management.py` e
  `model_pipeline_bridge.py`); il test confrontava con una stringa.
- `test_quality_gate`: il nipote ucciso dal timeout resta **zombie** (`stato: Z`
  verificato in `/proc`), e `os.kill(pid, 0)` non solleva per uno zombie: il test
  lo dichiarava vivo. Ora legge lo stato reale da `/proc/<pid>/stat`.
- `test_compute_router.test_training_route`: la stima reale per 500M parametri e'
  3.7 GB su 8 GB, quindi "local" e' coerente; il test usava un numero che non
  corrispondeva alla formula. Ora verifica la regola con due soglie esplicite
  (100M -> local, 20B -> remote).
- `tests/test_ryzhuk_os.py` (`TestMemoryInWork`): race reale, aspettava i due
  messaggi e poi pretendeva l'appunto gia' salvato. Ora aspetta la condizione
  vera (l'appunto in memoria).

## Debito noto (task successivi)

- **Controllo `pytest` del gate rosso (nuova evidenza)**: 23 falliti + 1 errore,
  otto cause distinte, tutte preesistenti (questi test a livello di modulo non
  li esegue `unittest discover`): 10 `TypeError: tuple indices ...` per
  `row_factory` non impostato nei test che creano il `ContractRepository`,
  4 `KeyError: unknown skill`, 2 `SimpleNamespace` senza `status`, 2 dipendenze
  di work order non completate, e 5 casi singoli (punteggio di valutazione,
  `'dict' object has no attribute 'valid'`, costo "secret", loop terminale
  autorizzato, workspace index vuoto).
- 6 tipi contratto nuovi (`ryzhuk.peer.*`, `ryzhuk.development.*`) senza riga nel
  registro (il formato impone `rz.data.*`/`rz.event.*`); 17 rotte senza riga;
  nessuna superficie UI per `/api/operating/*`; `development_workflow.py` non
  collegato a rotta/UI.
- `ruff format` repo-wide (config 100 colonne, codice a 88) e 23 errori `mypy`
  preesistenti in 14 file.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi
residui; poi azzerare i campi temporanei prima del task successivo.
