# Active Task

- Obiettivo: Pacchetto 6 (Task 0-17) - Compute & Desktop Agency Fabric.
- Criterio di completamento: `06_FINAL_ACCEPTANCE.md` + `07_REQUIREMENT_TRACEABILITY_MATRIX.md` con evidenze reali.
- Stato: **Task 0-17c completati**. I tre limiti residui del Task 17b (lease non persistenti, watchdog senza scheduler, executor non iniettato) sono stati **risolti**, non solo documentati.
- File modificati (Task 17c): `ryzhuk_os/store.py` (tabelle `compute_leases` e `compute_control` + accessor), `ryzhuk_os/compute/lease_manager.py` (persistenza opzionale iniettata), `ryzhuk_os/compute/broker.py` (`store`), `ryzhuk_os/compute/control.py` (`WatchdogScheduler`, `ensure_lease`, `threading.RLock`, persistenza di kill switch e costo), `ryzhuk_os/compute/api.py` (`broker()`, `desktop_executor()`), `ryzhuk_os/server.py` (route watchdog/lease, executor e store iniettati, scheduler avviato in `main`), `ryzhuk_os/web/index.html` (stato watchdog, registrazione lease), `tests/compute/test_lease_persistence.py` (nuovo), `tests/api/test_compute_desktop_api.py`, `tests/test_compute_control_center.py`, `scripts/verify_compute_control.py`.
- Test eseguiti: `unittest discover -s tests` con `-W error::ResourceWarning`; `tests.compute.test_lease_persistence` (31 OK), `tests.api.test_compute_desktop_api` (19 OK), `tests.test_compute_control_center` (22 OK), `tests.compute.test_control_service` (20 OK); `python -m scripts.verify_compute_control` (PASS 30 / FAIL 0).
- Blocchi: nessuno.
- Decisioni temporanee: package `ryzhuk_os` (rinominato da `agenthub` il 2026-09-26); riuso `gate`/`permissions`/`ledger`/`guardrails`/`terminal`/`desktop`; nessuna duplicazione di policy/audit/secrets. La persistenza e **opzionale e iniettata**: senza store i moduli restano in memoria, cosi i test di contratto non toccano il database. Il kill switch, una volta attivo, sopravvive al riavvio e solo l'operatore lo riabilita.
- Primo passo successivo: nessuno; il pacchetto e chiuso con evidenze reali.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi residui; poi azzerare i campi temporanei prima del task successivo.