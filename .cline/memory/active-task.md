# Active Task

- Obiettivo: **TASK BLOCK — Integrare `SecretBroker` nei percorsi reali di esecuzione**
  (Agent -> Capability/Permission -> Gate -> `issue()` -> `SecretLease` -> `redeem()` -> `SecretHandle` -> provider/tool).
- Stato: **blocked** (2026-10-08). Nessun codice di integrazione scritto; solo documentazione e Memory Bank.
- Ramo: `cline/bgf17qm6` (base `d7456e2`).
- Prova principale: `grep -rIl "SecretBroker|SecretLease|SecretHandle" --exclude-dir=.git --exclude-dir=.cline-home .`
  -> **0 file**. Il componente assunto dal task non esiste in questo repository; le uniche occorrenze del nome
  sono nell'eco del prompt dentro `.cline-home/data/`.
- Prodotto: `docs/implementation/SECRET-BROKER-INTEGRATION-REPORT.md` — inventario dei 18 siti di accesso diretto ai
  segreti (`Store.credential_secret()` e canale d'ambiente), confronto contratto richiesto vs realta, punti di
  integrazione proposti, 12 blocker (B1–B12) con opzioni/raccomandazione/rischio, stato dei test T1–T17, limiti
  d'ambiente.
- Blocker di merito (dettaglio nel report): B1 componente assente; B2 `task_id`/`project_id` assenti nei percorsi
  provider; B3 destinatario del `SecretHandle` e confine runtime non definiti; B4 materializzazione della stringa
  non approvata; B5 scope/grant per credenziale inesistenti; B6 policy TTL/monouso/revoca/cache non definite;
  B7 consumo atomico persistente non scelto; B8 schema audit e 15 codici `reason` non definiti (attenzione:
  aggiungere campi a `ledger.CAMPI` invalida la catena storica); B9 sanificazione ricorsiva non approvata;
  B10 elenco percorsi da integrare non approvato; B11 canale d'ambiente; B12 ambiente di verifica.
- Verifiche eseguite: `python -m unittest tests.test_vault_persistence tests.test_security_controls` -> 16 test OK
  (CPython 3.12.15 in venv temporaneo). Suite completa: 2376 test, 6 falliti, 131 errori, 147 skipped -> **rossa
  preesistente** (`ryzhuk_os/work_orders.py:13` importa `.codec` inesistente; 119 errori). `quality_gate` non
  eseguibile in questa sandbox.
- Prossimo passo: attendere le decisioni B1–B12 dal Task Manager; poi implementare nell'ordine indicato nel
  report (paragrafo 9).
