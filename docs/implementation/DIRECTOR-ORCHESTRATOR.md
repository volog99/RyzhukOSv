# Director / Orchestrator

## Stato
Punto 4 completato: orchestratore deterministico MVP.

## Responsabilità
Il Director:
1. riceve un obiettivo e un insieme esplicito di proposte;
2. valida chiavi e dipendenze;
3. rifiuta cicli;
4. crea tutti i Work Order prima di assegnarne uno;
5. assegna gli ordini tramite WorkOrderEngine;
6. usa Context Broker quando un agente necessita contesto.

Non esegue direttamente codice, tool o azioni del progetto.

## Principio fondamentale

Un modello AI può proporre un piano, ma il Director non deve inventare
silenziosamente attività. Le proposte devono essere esplicite e verificabili.

## Flusso

Utente -> Director -> proposta approvata -> Work Orders -> Message Bus -> Agent
                                               \-> Context Broker -> Agent

## Perché risolve la chat comune

La chat resta un'interfaccia di discussione. L'esecuzione è invece rappresentata
da un grafo di Work Order, con assegnazioni e dipendenze verificabili.

## Costi

- infrastruttura una tantum: EUR 0;
- infrastruttura ricorrente: EUR 0;
- costo AI aggiuntivo nel MVP: EUR 0, perché il Director non chiama modelli.
