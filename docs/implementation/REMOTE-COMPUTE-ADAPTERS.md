# Remote Compute Adapters

La parte software degli adapter SSH e RunPod è ora presente sul branch main.

- SSH usa Paramiko solo come dipendenza opzionale.
- L'host key verification è obbligatoria tramite known_hosts.
- RunPod usa un endpoint GraphQL e un token fornito esclusivamente dall'ambiente.
- Entrambi richiedono una RemoteComputeLease valida e l'operazione run.
- Nessuna credenziale viene salvata nel repository.
- Se configurazione o dipendenza mancano, l'adapter si ferma in modo fail-closed.

Restano esclusivamente attività di ambiente: creare il worker/endpoint reale,
registrare le chiavi nel secret manager e verificare rete, quote e budget.
