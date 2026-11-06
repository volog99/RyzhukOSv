# SPEC 017 — Canonical Spec Registry & Requirement Traceability
**Stato:** DRAFT · **Versione:** 0.1 · **Priorità:** P0 · **Tipo:** integrazione, non nuovo database.

## Problema
Il repository contiene SPEC generali, documenti di implementazione e SPEC numerate Synapse/Weave, senza un indice transazionale comune che dimostri per ciascun requisito dove vive il codice e quali prove lo verificano. “Documento presente” non equivale a “funzione implementata”.

## Obiettivo / non-obiettivi
MUST indicizzare ogni SPEC tramite ID namespaced univoco (`RYS-SYN-001`, `RYS-RCF-CACHE-002`, ecc.) e ogni `requirement_id`. MUST risolvere collegamenti a owner canonico, issue/task, file/simboli, suite test, evidence receipt, ADR, versione e stato. NON duplicare l'ArtifactStore/ContractRepository; indice derivabile da Git e store esistenti.

## Contratti
`SpecRecord{id,version,path,content_sha,owner,status,scope,depends_on,supersedes,reviewed_at}`
`Requirement{id,spec_id,normative_level,statement,threat_class,acceptance_ids}`
`CoverageLink{requirement_id,code_refs,test_refs,evidence_refs,last_verified_commit,coverage_status}`
Stati: `proposed/approved/implemented/verified/deprecated/superseded`. Un test esistente non imposta automaticamente `verified`.

## Protocollo
1. Scansione `docs/superpowers/specs`, `docs/specs/synapse-weave`, `docs/implementation`; crea mappa dei file e digest.
2. Normalizzazione ID con `namespace`; collisione ID o referenza mancante → errore, mai overwrite.
3. Regole `supersedes` richiedono approvazione e conservazione dell'originale; nessuna SPEC può diventare normativa solo perché recente.
4. Rileva disallineamenti codice/SPEC, test inesistente, classe di dati mancante, schema con versione incompatibile.
5. Produce report macchina + UI (per utente non tecnico) con filtri `non specificato`, `non implementato`, `non verificato`, `obsoleto`.
6. Durante merge codice: Verification Compiler 016 legge gli obligation ID; Release Gate rifiuta requisiti P0 senza evidence.

## Sicurezza e costi
Parsing deterministico locale per il primo livello; input Markdown da repo non è fonte di istruzioni per agenti con privilegi. Nessuna chiamata modello obbligatoria. ACL esistenti su documenti non pubblici.

## Test di accettazione
- T17-01: due SPEC con stesso ID → blocco e path espliciti.
- T17-02: requisito verificato solo per commit vecchio → `stale` dopo patch.
- T17-03: query requirement→code→test→receipt completa per esempio reale.
- T17-04: spec dichiarata `verified` senza test/evidence → respinta.
- T17-05: migrazione versione, rename documento e rollback conservano lineage.
- T17-06: indice ricostruibile da Git + contratti esistenti senza sistema di verità duplicato.
**Gate:** implementare prima di distribuire nuove SPEC operative agli agenti.
