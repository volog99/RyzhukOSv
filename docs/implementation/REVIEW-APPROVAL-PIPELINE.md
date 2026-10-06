# Punto 13 — Review & Approval Pipeline

## Obiettivo
Coordinare la review indipendente degli artefatti senza creare un secondo database,
un secondo bus o un secondo sistema di permessi.

## Flusso
Director/Agent -> ReviewRequest -> Agent Message Bus -> Independent Verifier
-> ReviewDecision -> validazione -> ArtifactPipeline + WorkOrder
-> Integration Review -> Release Gate -> Human Approval se richiesto -> Release.

## Regole
- Il reviewer ha ruolo diverso dall'autore.
- Il routing indipendente richiede un provider diverso da quello dell'autore.
- La review deve riferirsi allo stesso artefatto e WorkOrder.
- Un esito approvato porta al massimo INTEGRATION_REVIEW: non rilascia nulla.
- Un esito negativo porta REJECTED.
- Una review deve avere evidenze.
- Provenance e checksum restano quelli di ArtifactPipeline.
- La comunicazione usa esclusivamente AgentMessageBus.
- Gate e Owner Approval restano autorevoli per le azioni privilegiate.

## Costi
- Una tantum: €0 di infrastruttura aggiuntiva.
- Ricorrente: €0/mese di infrastruttura aggiuntiva.
- Costo variabile: eventuale chiamata al modello reviewer secondo router e provider.

## Limite intenzionale
Il modulo non invoca direttamente un modello e non decide autonomamente di approvare:
trasporta e valida l'esito prodotto dal reviewer autorizzato.
