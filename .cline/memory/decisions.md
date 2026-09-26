# Decisions

| Data | Decisione | Motivazione | Impatto | Fonte |
|---|---|---|---|---|
| 2026-09-26 | Servizio di controllo unico `ryzhuk_os/compute/control.py` per sorveglianza lease, kill switch, autorizzazione azioni e recovery | `Watchdog`, `ResidueScanner`, `action_executor` e `compute/recovery` erano raggiungibili solo dai test: il requisito "una disconnessione non lascia risorse senza watchdog" e il kill switch non erano dimostrati | Nuovo punto di integrazione; nessun secondo motore di policy/approvazione/audit/segreto (riusa `gate`, `ledger`, `human_arbiter`, `desktop`) | Ledger Task 17b; `tests/compute/test_control_service.py` |
| 2026-09-26 | Kill switch a due passi con `confirm: true`, motivazione obbligatoria, audit su `ledger.py` e riabilitazione esplicita | Un arresto d'emergenza non deve poter partire da una richiesta accidentale, e deve restare reversibile solo dal proprietario | Route `/api/compute/kill-switch` e `/release`; audit `comando/kill-switch` | `tests/api/test_compute_desktop_api.py` |
| 2026-09-26 | Persistenza delle lease in **due tabelle**, `compute_leases` e `compute_control`, create con `CREATE TABLE IF NOT EXISTS` in `store.py` (Task 17c); lo stato di azioni/sessioni desktop resta in memoria di dominio, l'audit su `ledger.py` | La decisione iniziale «nessuna tabella nuova» è stata superata dal Task 17c per rendere lease, kill switch e costo persistenti al riavvio | Persistenza opzionale e iniettata: senza store i moduli restano in memoria | `ryzhuk_os/store.py`; `docs/implementation/compute-desktop-integration-map.md` §5 |

Registrare decisioni durature. Non copiare conversazioni intere né ragionamenti interni.
