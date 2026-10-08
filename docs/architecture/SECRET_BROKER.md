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