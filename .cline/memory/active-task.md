# Active Task

- Obiettivo: Task 1 (P0, avviabilita') e Task 2 (completamento rinomina ADR-059).
- Stato: **Task 1 e Task 2 completate e verificate** (2026-10-07).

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

## Debito noto (task successivi)

- 6 tipi contratto nuovi (`ryzhuk.peer.identity|capability|card|envelope|pairing`,
  `ryzhuk.development.*`) non hanno riga nel registro contratti: il formato del
  registro impone `rz.data.*`/`rz.event.*` (`scripts/verify_contract_registry.py:114`).
- `LeadAgent.attach_work_order_engine` manca; 3 test chiamano
  `ContractRepository()` senza `db`/`lock`; 17 rotte senza riga nel registro;
  nessuna superficie UI per `/api/operating/*`; `development_workflow.py` non e'
  collegato a nessuna rotta/UI.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi
residui; poi azzerare i campi temporanei prima del task successivo.
