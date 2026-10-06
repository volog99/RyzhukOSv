# Context Broker

## Stato
MVP implementato nel Punto 3 della roadmap multi-agente.

## Obiettivo
Il Context Broker impedisce che ogni agente debba rileggere la chat comune,
file o stato intero. Riceve una richiesta mirata e restituisce una piccola
risposta con riferimenti alle fonti.

## Implementazione
- ContextRequest, ContextItem, ContextAnswer.
- Source locale work_orders.
- Budget massimo in token.
- Ranking semplice per rilevanza.
- Riferimenti work-order://...
- Risposta emessa sul Agent Message Bus.
- Nuove source registrabili con register_source().

## Flusso
Agent -> context request -> Context Broker -> local sources -> small context slice
-> context answer -> Agent

## Regole economiche
1. Ogni richiesta ha un max_answer_tokens.
2. Il broker non invia automaticamente file completi o cronologia completa.
3. Le source vengono interrogate solo se consentite.
4. Le risposte sono deduplicate per riferimento.
5. Repo Index, Workspace Index e Memory potranno essere aggiunti come source.

## Costi
- infrastruttura una tantum: EUR 0;
- infrastruttura ricorrente: EUR 0;
- costo AI aggiuntivo: EUR 0 nel MVP, perché il broker non chiama un modello.
