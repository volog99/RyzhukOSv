# SPEC 021 — End-to-End Evidence Lab & Performance Baselines
**Stato:** DRAFT · **Versione:** 0.1 · **Priorità:** P1 · **Tipo:** integrazione di Verification Compiler 016, Model Lab e Quality Gate.

## Problema
Molti test unitari non equivalgono a verifica del workflow reale multi-agente. La qualità deve essere dimostrabile con un set riproducibile di compiti, errori iniettati e confronto costo/tempo.

## Contratti
`BenchmarkCase{id,seed,fixture_sha,requirements,oracle,expected_failure_mode,privacy_scope}`
`EvidenceReceipt{case_id,commit_sha,environment_digest,tool_versions,provider_id,model_id,usage_source,passed,artifacts,started_at,finished_at}`
`QualityDecision{required_case_ids,missing_evidence,regressions,budget_delta,status}`.
Ogni receipt immutabile collega il commit e la SPEC; `unknown` su usage, non numeri stimati mascherati da consuntivi.

## Matrice obbligatoria
- File condiviso: no conflict, disjoint symbol, same symbol conflict, CAS race, rename, deleted file.
- Provider: timeout, tool failure, provider unavailable, context truncation, invalid JSON, rate limit.
- Runtime: kill-process, stale lease, duplicate event, lost webhook, partition, disk full, corrupted cache entry.
- Sicurezza: prompt injection, egress negato, cross-tenant lookup, credential revocation.
- Qualità: matching requisiti↔test, regressione suite, false positive/negative delle decisioni semantiche.
- Economia: token input/output per provider, cache hit utile, costo API reale quando disponibile, tempo end-to-end, costo di rework.

## Protocollo
1. Registra baseline di Ryzhuk OS senza Synapse/Weave su fixture versionate.
2. Esegue stessi compiti con flusso nuovo; un oracle deterministico prevale sul giudizio LLM.
3. Ogni modello sperimentale resta sandboxato e può essere spento con feature flag.
4. Gate prima di promozione: nessuna regressione P0, security = pass, costi entro cap, peggioramenti noti esplicitati.
5. Conserva evidence e grafici in dashboard, senza GitHub Actions.

## Accettazione
T21-01 riproducibilità con seed e digest; T21-02 receipts non falsificabili senza hash mismatch; T21-03 un test mancante blocca release; T21-04 costo stimato distinto da consuntivo; T21-05 confronto baseline/nuovo rieseguibile; T21-06 prove E2E con 2 modelli reali marcate separatamente dai mock.
**Gate:** approvazione dell'owner su report quantitativo prima della promozione in uso normale.
