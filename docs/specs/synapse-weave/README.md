# Synapse + Weave — Specifiche di ricerca per Ryzhuk OS

**Data:** 2026-11-06. **Stato:** DRAFT, progettazione non implementata.

Questa directory contiene le SPEC 001–016 sviluppate per Synapse, Weave, Director, TrustGate e i moduli sperimentali. Le specifiche non sostituiscono quelle preesistenti in `docs/superpowers/specs/` né i moduli documentati in `docs/implementation/`; prima dell'implementazione devono essere armonizzate con i contratti canonici.

## Contenuto presente su GitHub
- `specs/`: 16 specifiche integrali (001–016).
- `ROADMAP_V0.3.md`: sequenza di implementazione.
- `research/`: studio delle anteriorità, ricerca v0.2 e precedenti decisioni.
- `examples/`: scenario EasyBook e dimostrazione Python con **agenti simulati**.

## Stato dei contratti
Il pacchetto locale v0.3 della conversazione contiene 9 JSON Schema, 9 esempi e un validatore; **tali file non fanno parte di questa prima importazione sul repository**. Il loro trasferimento resta una voce aperta. Non considerare quindi concluso il gate dei contratti finché non saranno importati e rieseguiti nel repository.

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
