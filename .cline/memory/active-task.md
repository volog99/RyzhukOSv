# Active Task

- Obiettivo: Task 1 (P0) — l'app deve partire e il contratto `work-order` canonico
  deve restare leggibile.
- Stato: **codice pronto e verificato, in attesa di conferma su un nome** (2026-10-07).
- Difetto originale (P0, presente anche su `origin/master` = `6cfb597`):
  `ryzhuk_os/work_orders.py:13` importava `from .codec import register_contract`,
  ma `ryzhuk_os/codec.py` **non e' mai esistito** in 648 commit
  (`git log --all -- ryzhuk_os/codec.py` vuoto). Conseguenza: `ryzhuk_os.server`
  non era importabile e l'applicazione non si avviava da un clone pulito.
- Difetti scoperti nello stesso modulo mentre lo si rendeva importabile
  (era codice morto, mai eseguito in nessun ambiente):
  1. registrava un secondo contratto `work-order@1.0` sovrascrivendo quello
     canonico di `ryzhuk_os/contracts/work_order.py` (il registro contratti
     T-004 assegna `rz.data.work_order | work-order` a quel file):
     `decode_contract` restituiva la classe sbagliata e 7 test di
     `tests/contracts/*` fallivano;
  2. `WorkOrder` non aveva `to_dict`/`from_dict`, quindi non poteva essere
     persistito da `ContractRepository` (3 test di `tests/test_work_orders.py`);
  3. `WorkOrderEngine.start()` accettava solo lo stato `assigned`, mentre i test
     del motore avviano un ordine `ready`.
- Prodotto:
  - `ryzhuk_os/work_orders.py`: import corretto (`from .contracts.codec`),
    `CONTRACT_TYPE = "execution-work-order"`, `to_dict`/`from_dict` in stile
    camelCase come `contracts/work_order.py`, `start()` accetta
    `{"ready", "assigned"}`.
  - `tests/contracts/test_work_order.py`: `TestWorkOrderContractIsReachable`,
    regressione che importa `ryzhuk_os.server` e pretende che il contratto
    canonico resti decodificabile nella sua classe.
- Prove (Linux, Python 3.14.8 in `/tmp/v314`, non l'ambiente del proprietario):
  - prima: 2375 test, 6 falliti, 128 errori, 147 skip;
  - dopo: 2747 test, 5 falliti, 10 errori, 147 skip;
  - gli unici rossi rimasti sono preesistenti su `master` (riferimenti
    `agenthub.contracts.*` in 5 file di test, `ContractRepository()` senza
    argomenti in `test_cost_model_router`, `LeadAgent.attach_work_order_engine`
    mancante, e i 5 fallimenti gia' presenti prima della modifica);
  - mirati: `pytest tests/test_work_orders.py` 3/3,
    `unittest tests.contracts.test_work_order tests.test_work_order_execution_bridge`
    5/5, `ruff check` verde, `mypy` senza errori su `work_orders.py`.
- Decisione richiesta al proprietario: confermare il nome del tipo contratto
  `execution-work-order` (il modulo non e' mai stato eseguibile, quindi non
  esistono righe persistite con il vecchio tipo).
- Debito noto e non risolto (task successivi): 5 file di test importano ancora
  `agenthub.contracts.*`; `LeadAgent.attach_work_order_engine` manca; 3 test
  chiamano `ContractRepository()` senza `db`/`lock`; 17 rotte senza riga nel
  registro contratti; nessuna superficie UI per `/api/operating/*`.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi
residui; poi azzerare i campi temporanei prima del task successivo.
