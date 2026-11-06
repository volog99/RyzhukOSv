# Ryzhuk OS — Roadmap di realizzazione e decisioni architetturali (v0.2)

**Data:** 2026-11-06 · **Tipo:** piano implementativo, non report di implementazione

## 1. Decisioni architetturali (ADR)

| ID | Decisione | Alternativa scartata ora | Motivo |
|---|---|---|---|
| ADR-001 | Single-writer manifest canonico | più agenti scrivono direttamente su `main` | impedire overwrite e consentire rollback |
| ADR-002 | Worktree/sandbox temporanee per agenti | home repo condiviso RW | isolamento e tracciabilità |
| ADR-003 | IBCT con hash, SPEC, invarianti, gate | diff testuale nudo | collegare modifiche a scopo e verifiche |
| ADR-004 | SQLite WAL su host singolo per MVP | Kafka/NATS/Temporal obbligatori | ridurre operatività e consumo hardware |
| ADR-005 | Fencing + CAS + journal/outbox | heartbeat come unica protezione | prevenire doppio commit e split-brain logico |
| ADR-006 | Semantic Fusion con fallback conservativo | merge generativo automatico universale | evitare perdita di requisiti |
| ADR-007 | Runner distinto da agenti proponenti | «test ok» riferito dal modello | prove verificabili |
| ADR-008 | API / CLI gateway proprietarie + MCP opzionale | core dipendente dal provider | runtime intercambiabili |
| ADR-009 | Policy deterministica per permessi/spesa | LLM arbitro dei permessi | controllo proprietario |
| ADR-010 | Eventi replayable e Synapse causal graph | copia intera cronologia tra modelli | un solo stato a lungo termine |
| ADR-011 | No GitHub Actions | pipeline dipendente da Actions | richiesta progettuale: test locali/VPS |
| ADR-012 | Nessuna cache KV remota cross-provider | condivisione neural cache proprietaria | non supportata dalla normale interfaccia API |

## 2. Roadmap con risultati verificabili

| Fase | Deliverable | Gate di uscita | Rischio |
|---|---|---|---|
| **P0 / Contratti** | versioned JSON schemas, ledger, stubs API, threat model | esempi validati, errori uniformi, policy deny by default | basso |
| **P1 / Gateway** | blob-store, manifest, proposal inbox, CAS, journal/outbox | WS-01,02,03,04,05,09,10 | medio |
| **P2 / Director** | task DAG, manual/auto/hybrid, lease/fencing, budget | DIR-01,04,05,06,07,11 | medio |
| **P3 / Real Adapters** | almeno 2 provider/runtime, osservabilità e invio IBCT | una feature reale eseguita da agenti diversi, costi e log osservabili | medio-alto |
| **P4 / Fusion strutturale** | Python+TS parser, collisioni, gate | FUS-01..12 su corpus controllato | alto |
| **P5 / Synapse link** | causal graph, invalidazione e Attention Lease | SYN-01..10, benchmark A/B | alto |
| **P6 / Hardening** | sandbox isolate, backup, audit, test avversari | TRU-01..12 e recovery crash multipli | alto |
| **P7 / R&D facoltativa** | co-edit reale same-symbol, CRDT SPEC, cache locale avanzata | benchmark riproducibile migliora baseline senza perdere qualità | sperimentale |

Le fasi possono sovrapporsi in sviluppo, ma **il gate sicurezza di P6 va completato prima dell'uso su codice/ambienti sensibili**, anche se i prototipi precedenti hanno eseguito test in locale controllato. Non stimare tempi o costi numerici senza repository, ambiente e disponibilità delle API.

## 3. Primo benchmark consigliato

**Caso:** una feature piccola ma reale, ad esempio `create_booking()` con validazione + audit + test.

- Baseline A: un agente solo, stesso modello, stesso compito, stesso repository/snapshot.
- Variante B: due agenti su simboli distinti dello stesso file, gateway e test.
- Variante C: due agenti sullo **stesso simbolo**, mediati.
- Ripetizioni minime per confidenza iniziale: 10 trial per variante con seed/task versionati, costo misurato quando disponibile.
- Metriche: test passati, regressioni, difetti scovati da reviewer, patch perse, interventi manuali, secondi wall-clock, token per modello, euro realmente fatturati, RAM/CPU, numero ripianificazioni, numero conflitti.
- **Criterio di successo MVP**: zero perdita silenziosa nei test di concorrenza; ciascun commit con prove associate; zero escalation permessi senza autorizzazione; funzionalità valida dopo recupero crash.
- **Non basta** avere merge riusciti: se qualità/tempi/costi peggiorano rispetto alla baseline, il Director deve preferire un solo agente per quella classe di task.

## 4. Cosa NON è stato fatto con questo pacchetto

Non sono stati modificati repository GitHub dell'utente, installati tool, avviati agenti reali, eseguite API a pagamento, né costruito il gateway. Gli schemi JSON sono verifiche di contratti e la demo Python precedente usa agenti simulati.

## 5. Dati che l'implementazione dovrà conoscere dal repository

- Linguaggi e framework effettivi di Ryzhuk OS.
- Layout del codice, setup test, dipendenze e versioni bloccate.
- Flusso corrente SPEC/ADR/CI, gate realmente disponibili e diritti dei worker.
- Interfacce esistenti dei moduli memory, orchestrator, audit, gateway e security.
- Sistemi operativi e modalità di accesso ai runtime CLI/API realmente installati.

Il primo compito del team esecutivo deve essere **un audit read-only** del repository scelto, seguito da una mappa delle modifiche proposte; niente riscritture cieche di moduli esistenti.