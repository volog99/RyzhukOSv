# Audit architetturale Ryzhuk OS — SPEC e lacune
**Data:** 2026-11-06 · **Perimetro:** main · **Stato:** audit statico e progettuale, non certificazione di esecuzione.

## 1. Inventario verificato
- Branch `main`: include 16 SPEC Synapse/Weave importate nel percorso `docs/specs/synapse-weave/specs`, esempi e ricerche; i 9 JSON Schema sono stati importati **dopo** il primo audit in `docs/specs/synapse-weave/contracts/`, con esempi e validatore.
- SPEC preesistenti in `docs/superpowers/specs/`: **6**, inclusa `2026-11-06-rcf-direct-shared-result-cache-v1.md` (cache risultato, TTL configurabile).
- Restano diversi documenti tecnici in `docs/implementation/`, architetture e piani esecutivi che sono anch'essi fonti di requisiti: **non** vanno ignorati soltanto perché non si chiamano SPEC.
- Snapshot: 842 file nel repository, 275 file Python nella directory `tests/`. Conteggi di presenza, non esito test.
- `master` è ancora branch predefinito; `main` è avanzato e contiene le nuove SPEC. Una lettura del default non mostra necessariamente gli ultimi documenti.
- Esistono feature branch successivi alla vecchia base: la loro integrazione non è stata svolta in questo audit.

## 2. Valutazione delle SPEC già esistenti
| Documento | Giudizio statico | Punti forti | Miglioramento necessario |
|---|---|---|---|
| `docs/superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md` | Buona architettura madre | nove piani, contratti, governance, rischi, roadmap, acceptance | versione canonica dei contratti, link puntuale a moduli/test, refresh dati provider |
| `2026-09-23-ryzhuk-evolutionary-intelligence-design.md` | Buona | varianti, eval, promotion, sandbox, owner control | mappare FutureFork/TrialMarket/SkillFoundry a componenti esistenti; guardrail esperimenti ripetibili |
| `2026-09-23-ryzhukos-office-lab-design.md` | Completa ma troppo ampia | workflow, UI, editor, agenti e acceptance | spezzare in contratti verticali versionati; evitare roadmap monolitica e requisiti non tracciabili |
| `2026-09-24-pc-mobile-bootstrap-design.md` | Buona | pairing, trust peer, contratti A2A/MCP, recovery, sicurezza | matrice di compatibilità PC/mobile e prove reali con rotazione/revoca chiavi |
| `2026-09-24-screenpipe-integration-design.md` | Buona | privacy, retention, esclusioni, provenance, error modes | prova di cancellazione propagata a cache, indici e memoria |
| `2026-11-06-rcf-direct-shared-result-cache-v1.md` | Particolarmente dettagliata | unico registro, TTL da pannello, key, CAS/SingleFlight, ACL, invalidazione, SLO, test | raccordo formale con Synapse 001/007 e `context_cache.py`/`tool_result_cache.py`; evidence E2E reale |

## 3. Sovrapposizioni concrete da risolvere PRIMA di creare codice nuovo
1. **Workspace e patch:** `docs/implementation/AGENT-COMMUNICATION-WORKSPACE-CONTROL.md`, `ryzhuk_os/patch_engine.py`, `ryzhuk_os/worktree.py` già coprono parte delle SPEC 002/003/005. Weave deve diventare *protocollo/controller* sopra gli engine esistenti, mai un secondo Patch Engine indipendente.
2. **Orchestrazione:** Director 004 deve utilizzare `WorkOrderEngine`, `ContractRepository`, `AgentMessageBus`, `AgentLifecycle`, `AgentRecovery` e il router esistenti. Nessun secondo state store.
3. **Cache:** RCF è fonte normativa per cache dei risultati e TTL. Synapse 001/007 governa relazioni cognitive/invalidazione. `context_cache.py` e `tool_result_cache.py` devono essere riconciliati o adattati, non affiancati con una verità concorrente.
4. **Valutazione ed evoluzione:** SPEC 009/011/013/014/016 intersecano `Evolutionary Intelligence`, `Model Lab`, `Evaluation Score`, `Review Pipeline`; usare stesso registry, gate e ledger.
5. **Contratti:** `ryzhuk_os/contracts/` contiene contratti Python autorevoli in diversi domini; i nuovi JSON Schema non possono diventare un'autorità parallela o divergere silenziosamente.

## 4. Lacune prioritarie (mancano SPEC integrate o prove decisive, non necessariamente codice)
| Priorità | Lacuna | Evidenza e rimedio |
|---|---|---|
| P0 | **Registry canonico SPEC → contratti → codice → test** | Documenti estesi e sovrapposti, nessun catalogo unico verificato; SPEC 017 |
| P0 | **Conformance reale multi-provider sullo stesso file** | `tests/test_patch_engine.py` verifica dry-run/apply e path scope; `tests/test_collaboration.py` copre handoff; non è prova sufficiente di due provider reali concorrenti; SPEC 018 |
| P0 | **Consistenza crash/commit tra codice, memoria, cache, task e costo** | `durable.py` e relativi test coprono già replay/idempotenza del workflow, ma la proprietà end-to-end fra più moduli va verificata; SPEC 019 |
| P0 | **Confini dati in condivisione agenti/provider** | Sono presenti vault, lease, sandbox e ACL, ma serve un contratto unico per egress, revoca e cache cross-agent; SPEC 020 |
| P1 | **Evidence bundle e benchmark end-to-end** | Sono presenti `tests/performance/`, `model_lab/eval_golden.py`, `tests/test_model_gateway.py`; manca dimostrazione riproducibile della prestazione complessiva Synapse+Weave; SPEC 021 |
| P1 | **Contratti JSON importati, compatibilità runtime da verificare** | 9 schema + 9 esempi + validatore ora nel repository. Il gate locale dei fixture passa; resta da testare con i dataclass/autorizzazioni del runtime reale. |
| P1 | **Migrazioni del modello dati e rollback senza doppie fonti** | Test migrazioni offline e upgrade/downgrade, retrocompatibilità eventi, checkpoint versione; da collegare a SPEC 017/019 |
| P1 | **Default branch divergente** | default `master`, nuove spec su `main`: rendere esplicita la branch canonica nei tool/agenti, senza cambiare automaticamente default |
| P2 | **Ciclo manutenzione delle SPEC** | owner, data review, superseded-by, ADR e stato implementazione per requisito; SPEC 017 |

## 5. Aspetti ben coperti (evitare falso positivo)
- Idempotenza, replay e ripresa workflow sono già documentati in `docs/implementation/DURABLE-WORKFLOW-VERIFICATION.md` e testati a livello unit/integration in `tests/test_durable.py`.
- Isolamento tool, capability lease e quarantena sono già descritti in `SECURE-TOOL-RUNTIME-INCREMENT-5.md` e `SKILL-PLUGIN-MARKETPLACE.md`.
- Privacy e retention del flusso Screenpipe hanno già una specifica autonoma.
- Budget, model routing, provider registry e fallback hanno un'architettura estesa in `ROUTER-STUDIO-MODEL-INTELLIGENCE.md`.
- Il test `tests/test_files_sha_conflict.py` copre conflitti SHA a livello di salvataggio file; non implica fusione semantica corretta.
- La nuova SPEC RCF copre TTL da pannello e separa esplicitamente cache risultato da KV/prompt cache del provider: non duplicarne la logica.

## 6. Definition of Done obbligatoria per ogni SPEC
ID stabile; versione, owner, stato (draft/approved/implemented/verified/deprecated); requisiti MUST/SHOULD; autorità canoniche e non-obiettivi; oggetti, API e compatibilità; modello minacce/ACL/egress; interleaving di concorrenza e fallimenti; limitazioni provider; budget/metriche; migrazioni/rollback; esempi positivi e negativi; test automatizzati con prove collegate; criteri minimi di accettazione misurabili; dipendenze e strategia di aggiornamento; niente auto-approvazione per azioni privilegiate.

## 7. Ordine di intervento
1. SPEC 017 e verifica di compatibilità Python↔JSON dei contratti importati; mapping 16 nuove SPEC alle architetture esistenti.
2. SPEC 018: demo con 2 veri provider e file condiviso, zero lost updates, owner review.
3. SPEC 019 + 020: fault injection, privacy, revoca e cache invalidation.
4. SPEC 021: benchmark contro baseline del sistema prima dell'aggiunta di Synapse/Weave.
5. Solo dopo i gate, Candidate Promotion di nuove capacità e sperimentazione KV cache locale.

## 8. Limiti e prossima verifica
Questo documento deriva dall'inventario GitHub `main`, lettura delle **6 SPEC principali**, documenti implementativi selezionati e campioni di test/source. Non è una lettura semantica esaustiva di tutti gli 842 file, né un'esecuzione di `pytest`, né una prova con agenti reali. Nessuna funzionalità nuova è dichiarata implementata. I gate devono essere eseguiti localmente o sui server autorizzati; **non usare GitHub Actions**.


## 9. Valutazione qualitativa delle 16 SPEC importate
| Gruppo | Stato della documentazione | Criticità prima di implementare |
|---|---|---|
| SPEC 001–002 (Synapse, Weave) | Documenti architetturali ampi con componenti, roadmap e criteri di verifica | allineare autorità e terminologia con RCF, Patch Engine e store esistenti |
| SPEC 003–007 (Workspace, Director, Fusion, Trust, Causal Memory) | Specifiche operative di profondità intermedia | completare esempi di interleaving concorrenti, contratti cross-plane e receipt reali |
| SPEC 008–016 (CIR, Fork, DNA, Foundry, Vaccine, Market, Dispute, CleanRoom, Verifier) | **Proposte di ricerca sintetiche**, in gran parte di 50–62 righe, con gate e JSON Schema nell'archivio originale | non considerarle SPEC di implementazione complete: aggiungere state machine, API dettagliate, migrazioni, threat model e fixture eseguibili per ciascuna |

I test documentali del pacchetto v0.3 validavano schemi ed esempi **fuori dal repository**. L'import su GitHub delle 16 SPEC non implica che tali contratti siano installati, che gli adapter esistano o che i gate di runtime passino. La conformità va dimostrata con SPEC 017–021 e prove indipendenti.
