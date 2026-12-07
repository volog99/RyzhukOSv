# Secret Broker

Il Vault esistente resta l'archivio delle credenziali. Il Secret Broker aggiunge
il confine per gli agenti autonomi: un agente riceve un handle temporaneo, non
la password o il token nel prompt.

Ogni handle è legato ad agente, task, progetto e scadenza. È monouso e revocabile.
La richiesta passa dal Gate e dal sistema permissions esistente.

Il valore del segreto viene restituito solo al componente di esecuzione fidato.
Non deve entrare in prompt, eventi, checkpoint, ledger o log.

Prossimo passo: sostituire progressivamente i punti che leggono direttamente
credential_secret() con il Broker, rendendo il confine obbligatorio.

## Nomi dopo l’integrazione del 7 dicembre 2026

Il percorso Store/Gate descritto qui è `StoreSecretBroker` in `ryzhuk_os/store_secret_broker.py`: `redeem` è riservato ai componenti di esecuzione fidati e restituisce il valore solo dentro il processo.

`SecretBroker` in `ryzhuk_os/secret_broker.py` serve invece il `LocalAccessVault` tramite `CapabilityManager`: il consumatore fidato riceve il valore mediante callback. Gli handle sono controllati nel registro, monouso e revocabili. Nessuno dei due broker è stato reso automaticamente obbligatorio per tutti i connettori: la migrazione completa resta da eseguire.
