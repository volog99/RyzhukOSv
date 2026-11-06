# SPEC 019 — Cross-Plane Transactions & Causal Recovery
**Stato:** DRAFT · **Versione:** 0.1 · **Priorità:** P0 · **Tipo:** contratto di integrazione del Durable Workflow esistente.

## Problema
Un commit codice, un aggiornamento memoria, una invalidazione RCF, un task concluso e un costo registrato possono riuscire o fallire in momenti diversi. Le garanzie già presenti in `durable.py` non dimostrano da sole coerenza tra tutti i piani.

## Fonti autorevoli
- Git/worktree: codice canonico; EventEnvelope/ContractRepository: eventi operativi.
- RCF: cache risultato + policy TTL; Synapse: dipendenze cognitive.
- Ledger esistente: costi; Owner Gate: autorizzazioni.
- Riuso delle idempotency key, checkpoint, recovery già esistenti.

## Contratto
`ChangeIntent{change_id,work_order_id,base_revision,expected_file_digests,requirement_refs,policy_receipt}`
`PromotionEvent{change_id,commit_sha,event_seq,result_digests,causal_links}`
`ReconcileState{change_id,phase,attempt,fencing_token,last_committed_seq,compensations}`.
Le fasi `PREPARED → VERIFIED → COMMITTED → PROJECTED` sono monotone. Non usare un'unica transazione distribuita tra servizi eterogenei; applicare transazione del ledger + outbox durabile e proiezioni idempotenti.

## Invarianti
- Un solo `COMMITTED` per `change_id`.
- Nessun risultato stale condiviso dopo che l'evento di invalidazione è stato osservato; durante il gap `COMMITTED/PROJECTED` usare epoch/version fencing o bloccare lookup a rischio.
- Un budget charged non può essere conteggiato due volte per lo stesso provider receipt.
- Revoca permessi precede ripresa del lavoro; riavvio senza lease rifiuta tool.
- Una proiezione fallita non annulla un commit già visibile: marca `reconcile_pending` e blocca promozioni dipendenti.
- Niente rollback invisibile di side effect esterni; compensazione esplicita con audit.

## Recovery
Heartbeat stale -> worker perde lease -> fencing_token nuovo -> replay outbox -> ricostruzione proiezioni -> verifica dipendenze -> release del blocco. Errori permanenti in DLQ con Owner Inbox.

## Test
T19-01 kill in ognuna delle quattro fasi, restart e convergenza; T19-02 duplicate event e retry due volte: nessun doppio commit/costo; T19-03 invalidazione RCF prima/dopo commit; T19-04 lease vecchio respinto; T19-05 outbox recovery con store riaperto; T19-06 audit ricostruibile e rollback trasparente.
**Gate:** nessuna perdita update, nessun doppio costo, nessuna lettura stale privilegiata nei casi di fault injection normati.
