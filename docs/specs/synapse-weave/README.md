# Synapse + Weave — Specifiche di ricerca per Ryzhuk OS

> Per distinguere le parti già provate dal progetto completo consulta lo [stato dello sviluppo](../../STATO-SVILUPPO.md).

**Data:** 2026-11-06. **Stato:** SPEC DRAFT; prototipo Weave e test locali presenti, sistema completo non implementato.

Questa directory contiene le SPEC 001–016 sviluppate per Synapse, Weave, Director, TrustGate e i moduli sperimentali. Le specifiche non sostituiscono quelle preesistenti in `docs/superpowers/specs/` né i moduli documentati in `docs/implementation/`; prima dell'implementazione devono essere armonizzate con i contratti canonici.

## Contenuto presente su GitHub
- `specs/`: 16 specifiche integrali (001–016).
- `ROADMAP_V0.3.md`: sequenza di implementazione.
- `research/`: studio delle anteriorità, ricerca v0.2 e precedenti decisioni.
- `examples/`: scenario EasyBook e dimostrazione Python con **agenti simulati**.

## Stato dei contratti e delle prove
- `contracts/`: **9 JSON Schema, 9 esempi**, validatore Python e istruzioni. Validazione eseguita in ambiente locale isolato: 9 casi positivi e 15 negativi; non dimostra compatibilità runtime completa con `ryzhuk_os/contracts/`.
- `ryzhuk_os/weave_gateway.py`: adapter sperimentale one-file; fusione conservativa tra modifiche disgiunte; non collegato al runtime di produzione.
- `tests/test_weave_gateway.py`: 10 test eseguiti con file temporanei reali, due processi distinti e 100 interleaving concorrenti, proposte di agenti **deterministici**.
- `scripts/weave_real_provider_smoke.py`: runner opt-in per due provider AI reali, **non eseguito online** per assenza di chiavi API nell'ambiente di test.
- [Rapporto di test e limiti](TEST_EXECUTION_2026-11-06.md) e [ricevuta macchina](evidence/EVIDENCE_LOCAL_2026-11-06.json).

## Regole
- Gli interventi sul codice passano dai gate e dalle approvazioni già definiti nel repository.
- Mai scrivere nei file canonici senza controllo di versione e verifica del comportamento.
- Le nuove componenti non devono creare registri paralleli per memoria, costi, approvazioni, task o patch.
- Niente GitHub Actions: i test/gate sono previsti nel runtime locale o negli ambienti scelti dal proprietario.
- L'originalità delle combinazioni è una proposta da verificare, non una prova di unicità mondiale.

## Audit
Si veda `AUDIT_EXISTING_SPECS_2026-11-06.md` per compatibilità, lacune e decisioni necessarie.


## SPEC di integrazione generate dall'audit (017–021)
Queste specifiche sono **DRAFT**, non moduli eseguiti:
- [017 — Canonical Spec Registry](gaps/SPEC_017_CANONICAL_SPEC_REGISTRY.md): traccia SPEC → requisito → codice → prova.
- [018 — Real Agent File Conformance](gaps/SPEC_018_REAL_AGENT_FILE_CONFORMANCE.md): prova con provider reali, stessi file e zero lost update.
- [019 — Cross-Plane Transactions & Recovery](gaps/SPEC_019_TRANSACTION_COHERENCE_RECOVERY.md): crash/replay/invalidation senza doppie modifiche.
- [020 — Cross-Model Data Policy](gaps/SPEC_020_CROSS_MODEL_DATA_POLICY.md): confini dati, revoca, egress e cache.
- [021 — End-to-End Evidence Lab](gaps/SPEC_021_VERIFICATION_EVIDENCE_LAB.md): prove riproducibili, benchmark e costi.

**Da non confondere:** `docs/superpowers/specs/2026-11-06-rcf-direct-shared-result-cache-v1.md` rimane la SPEC autorevole della cache risultato con TTL da pannello; nessuna nuova SPEC deve duplicarla.
