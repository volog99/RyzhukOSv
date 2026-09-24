# Ryzhuk OS — Assistente personale vocale multi-provider

## Obiettivo

Realizzare un assistente personale che si avvia con Ryzhuk AI, saluta l'utente, conversa vocalmente in modo continuo, usa DeepSeek, OpenRouter e altri provider intercambiabili, conserva la memoria localmente e controlla Ryzhuk OS attraverso permessi, audit, test e rollback.

## Principi vincolanti

- La memoria, la personalità, i permessi e gli strumenti non dipendono dal modello AI.
- DeepSeek non è obbligatorio: il provider e il modello sono selezionabili automaticamente o manualmente.
- L'assistente può proporre, pianificare e lavorare autonomamente, ma le azioni passano sempre dal Capability Broker.
- Modalità predefinita: Autonomo sorvegliato; Missione autonoma solo con ambito, limiti e durata definiti.
- Ogni funzione importante deve essere utilizzabile dal frontend, dalla voce o da entrambi; il terminale non è l'unico accesso.
- Nessuna modifica globale o irreversibile senza conferma esplicita del proprietario.

## Architettura

`Voice Runtime → Assistant Core → Model Gateway → Provider Adapter`

`Assistant Core → Local Memory, Governor, Capability Broker, Audit, UI`

### Componenti

1. Voice Runtime: VAD, endpointing, trascrizione, interruzioni e sintesi vocale.
2. Assistant Core: identità, dialogo, contesto, iniziativa e gestione delle conferme.
3. Model Gateway: catalogo provider/modelli, routing, fallback e confronto.
4. Provider Adapter: DeepSeek diretto, OpenRouter, futuri provider e modelli locali.
5. Local Memory: memoria gerarchica SQLite/FTS5, ACL, versioni e ricerca ibrida.
6. Capability Broker: strumenti tipizzati, policy, sandbox e limiti.
7. Governor: missioni, uffici, agenti, dipendenze e verificatori.
8. Audit/Rollback: eventi, checkpoint, diff, test e ripristino.
9. Frontend Control Plane: dashboard, voce, uffici, modelli, memoria, missioni e audit.

## Provider e modelli

Il registro deve sincronizzare metadati, capacità, contesto, latenza, costi, disponibilità e risultati dei benchmark. Sono previste selezione automatica, manuale, profili qualità/velocità/costo/privacy e confronto multi-modello. OpenRouter deve supportare allow-list, esclusioni, fallback e routing automatico; le richieste con strumenti devono usare schemi strutturati verificabili.

## Memoria

Livelli: sistema, personale, progetto, ufficio, agente, missione e temporanea. Tipi: fatti, preferenze, decisioni, obiettivi, attività, procedure, errori, risultati, configurazioni e fonti. Ogni voce ha origine, affidabilità, ambito, ACL, timestamp e versione. L'audio grezzo non viene conservato per default. Il cambio modello non modifica la memoria.

## Voce

All'avvio: health check, caricamento memoria, saluto e ascolto. Il dialogo deve supportare barge-in, stop, annulla, ripeti, pausa, resume, silenzioso e risposte progressive. Trascrizione e TTS devono essere sostituibili e preferibilmente locali quando disponibili.

## Autonomia e strumenti

Gli strumenti includono file, editor, terminale persistente, GitHub, ricerca, modelli, uffici, agenti, workflow, sandbox, test e documentazione. Ogni azione passa da un piano, controllo permessi, esecuzione, verifica, audit e memoria. Azioni irreversibili, segreti, push/merge, spese, pubblicazione e ampliamento permessi richiedono conferma.

## Governor e uffici

Governor scompone gli obiettivi, assegna uffici e agenti, controlla dipendenze, richiede verifiche e produce il risultato. Ogni ufficio ha obiettivo, agenti, modelli, strumenti, memoria, prompt, workflow e criteri di completamento. Staff e clienti vedono solo dati autorizzati; il proprietario mantiene il controllo globale.

## Qualità e resilienza

Ogni attività importante richiede test unitari, integrazione, strumenti, regressione, sicurezza e rollback. L'automiglioramento segue osservazione → sandbox → proposta → promozione controllata. In caso di provider indisponibile si usa il fallback, si mantiene il contesto locale e si sospendono le azioni rischiose.

## Frontend minimo obbligatorio

Dashboard, pannello vocale persistente, registro provider/modelli, Model Evaluation Center, editor uffici, Governor, memoria, missioni, strumenti, audit, rollback, health monitoring e impostazioni privacy. Ogni operazione deve mostrare stato, progresso, errori e possibilità di annullamento quando applicabile.

## Criteri di accettazione

- Avvio con saluto e modalità ascolto funzionante.
- Cambio provider/modello senza perdita di memoria o configurazione.
- Selezione automatica e manuale con fallback verificato.
- Tool calling con schema validato e broker autorizzativo.
- Memoria gerarchica con ACL e cancellazione controllabile.
- Missione Governor riprendibile dopo interruzione.
- Test, audit, checkpoint e rollback verificabili.
- Tutte le funzioni principali disponibili dal frontend.
