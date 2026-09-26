# Compute & Desktop — Recovery & Operations runbook

> Prodotti da Task 16. Ogni scenario elenca risposta, evidenza attesa e risorsa
> da verificare. Le procedure non contengono credenziali: i segreti restano nel
> Secrets Broker (`ryzhuk_os/vault.py` + `store.seal`).

## 1. Principi

- Il watchdog remoto è **indipendente dal client**: una disconnessione locale
  non lascia una risorsa cloud senza controllo (vedi `compute/watchdog.py`).
- `stop`, `suspend`, `terminate` e `billing finalized` sono stati distinti.
- Ogni operazione distruttiva è preceduta da snapshot/checkpoint e seguita da
  verifica delle risorse residue presso il provider.
- I manifest esportati non contengono segreti (`compute/recovery.py`,
  `ManifestExporter.export`).

## 2. Scenari di recovery

| Scenario | Risposta automatica | Evidenza |
|---|---|---|
| Crash durante un'azione | ritentativo idempotente su `idempotency_key` | `DesktopAction.idempotency_key` riapplicato senza duplicazione |
| Disconnessione locale | il watchdog remoto termina per budget/scadenza | lease in `TerminationUnconfirmed`/`Terminated` senza client |
| Perdita del daemon | rebootstrap con credenziali temporanee + verifica versione | `AgentDaemon.handshake` negozia `version` |
| Provisioning parziale | rollback / distruzione residui | `ResidueScanner` non rileva leak |
| Rollback fallito | ripristino da snapshot + `TerminationUnconfirmed` | `ProfileTransaction` rollback; allarme persistente |
| Terminazione incerta | allarme `termination_unconfirmed` + verifica residui provider | `ResidueScanner.scan` |

## 3. Export / import

- `ManifestExporter.export` produce `{manifest: {digest}, state}` senza chiavi.
- `ManifestExporter.restore` + `restore_idempotent` riapplicano lo stesso export
  senza duplicare né corrompere la proiezione.

## 4. Comandi di verifica

```text
python -m unittest tests.compute.test_recovery tests.compute.test_watchdog
python -m unittest tests.compute.test_broker tests.compute.test_isolation
```
