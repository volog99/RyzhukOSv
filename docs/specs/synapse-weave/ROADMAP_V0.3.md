# Roadmap Ryzhuk OS Synapse + Weave — v0.3

**Sono SPEC e scelte progettuali**, non funzioni realizzate. Le SPEC 001–007 restano la base; le 008–016 sono estensioni e **nessuna è requisito bloccante per avviare l'MVP del Gateway**.

## Ordine di sviluppo proposto (dipendenze reali)

```text
SPEC 001–007 (base) → [Gateway Weave + Director + TrustGate]
                                |
                         SPEC 008 CIR
                                |
                +---------------+-----------------+
             010 SpecDNA       014 DisputeLab     013 TrialMarket
                |                |                 |
             016 Verifier ───────+─────────────────+
                |                |
                +-----------009 FutureFork
                |
             012 Vaccine
                |
             011 Foundry (solo dopo sandbox hardening)

015 CleanRoom Studio (indipendente, dipende da gate licenze e da 010 + 016)
```

## Phase gates
| Fase | Cosa consegna | Gate/criterio | Rischio |
|---|---|---|---|
| G0 | Audit read-only repo esistente e mappa test, permessi | Inventario provenienza, baseline e moduli esistenti | basso |
| G1 | Gateway + 2 veri adapter + receipt + CAS | prova su stessa feature, 0 lost updates e rollback | medio |
| G2 | CIR 008 + SpecDNA 010 | stesso artifact_id due modelli; drift critico bloccante | medio |
| G3 | DisputeLab 014 + Verification Compiler 016 | difetto rilevato da test discriminante e provenienza | medio |
| G4 | TrialMarket 013 + FutureFork 009 | riduzione costo totale *misurata* o fallimento esplicito; 0 side effects | medio-alto |
| G5 | FailureVaccine 012 | test trasferito correttamente a nuovo progetto + controllo falsi positivi | medio |
| G6 | SkillFoundry 011 | skill sandbox approvata e poi revocata correttamente | alto |
| G7 | CleanRoom Studio 015 | prova autorizzata, nuova implementazione verificata e licenze registrate | alto/legale |

## Architettura e ownership
- `core/cir` conserva schema/adapters di contesto; Synapse resta autorità unica su memoria.
- `core/specdna` e `core/verifier` non possono approvare autonomamente requisiti protetti.
- `core/disputes` usa TrustGate per prove, e riporta risultato alla Cognitive Cell.
- `core/trialmarket` consuma **solo** il ledger del Director, non un proprio conto parallelo.
- `core/futurefork` gestisce solo ambienti derivati non privilegiati e non firma commit.
- `core/skillfoundry` emette capsule disabilitate fino a provvedimento autorizzato.
- `core/vaccines` distribuisce pattern e fixture ripulite entro ACL; niente dati cross-tenant.
- `core/cleanroom` aggiunge legal/licensing gate prima di ogni ingestione o prova.
- `core/verification` produce piani, TrustGate esegue policy e promozione a Weave.

## Test interfunzionali di fine fase
`E2E-01` Owner sceglie agenti manualmente, task ripartita, entrambi propongono sullo stesso file, zero lost update, spec link presente.
`E2E-02` Cambio requisiti invalida il CIR della sessione vecchia senza esporre dati a provider non autorizzati.
`E2E-03` Due modelli discordano; DisputeLab genera prova, Verification Compiler la esegue, Weave rifiuta la modifica difettosa.
`E2E-04` Candidate fork prova a inviare una mail: sandbox nega e mantiene main invariata.
`E2E-05` SkillFoundry prova a importare segreto: è rifiutata; rollback di modulo approvato effettuato.
`E2E-06` Job interrotto per kill-process: journal riparte senza doppio side effect o doppio billing.
`E2E-07` Reverse engineering su componente non autorizzato: blocco prima del probe.

## Benchmark pre-registrato
- Set test congelato prima dello sviluppo della SPEC; affiancare casi *holdout* non visti dal modello autore.
- Baseline: un agente / stack minimo già disponibile; confronti a budget e revisione uguali.
- KPI qualità: difetti nel corpus, regressioni residue, overfitting, tempo fino a prova, false positive, interventi manuali.
- KPI operativi: wall time, cpu, memory, token input/output per provider, spesa fatturata, uso abbonamento unknown, costo di manutenzione.
- Rifiutare un modulo sperimentale se aumenta costo, latenza e rischio senza qualità misurabilmente migliore.

## Decisioni tecniche addizionali
- ADR-013: versionare *Cognitive IR* con schema; non dichiarare che JSON cattura processi interni dei modelli.
- ADR-014: SPEC approvata modificabile solo da autorità owner definita, mai dal comportamento osservato del codice.
- ADR-015: laboratori controfattuali sempre sandbox senza effetti reali; risultati `inconclusive` espliciti.
- ADR-016: codice di skill generato non può cambiare autorizzazioni o proprio codice in produzione senza owner gate.
- ADR-017: prove di test idempotenti, firmate o hashate, associate alla revisione e all'ambiente.
- ADR-018: la presenza di licenza open source non elimina automaticamente obblighi di conformità.
- ADR-019: nessuna pipeline dipendente da GitHub Actions; runner locale o VPS con log/prove conservati.

## Rischi attesi
**Alta priorità:** stato inconsistente fra agenti, prove stantie, overfitting dei gate, loop di spesa, prompt injection in log, fuga dati cloud, codice auto-generato eseguito con permessi eccessivi, falsa simulazione di effetti reali.
**Mitigazioni:** single-writer CAS, deny-by-default, attestazioni revision-bound, test indipendenti/holdout, rate/quota, sandbox, ACL pre-retrieval, owner override e kill switch.

## Cosa non è stato fatto
Questo documento non crea 2 veri agenti, non integra Claude/Codex, non legge né modifica i repository RyzhukAI, non attiva servizi né API a pagamento. I test allegati verificano **contratti documentali JSON**, non il comportamento dei sistemi futuri.