# SPEC 018 — Real Multi-Agent File Conformance Profile
**Stato:** DRAFT · **Versione:** 0.1 · **Priorità:** P0 · **Tipo:** profilo di verifica di SPEC 002–005 e Director 004.

## Problema
Mock e test di patch verificano casi isolati, ma non provano che Claude/Codex/modelli locali possano lavorare contemporaneamente allo stesso file senza lost update, spese inattese o bypass del controllo proprietario.

## Autorità e confini
Riusare `AgentMessageBus`, `WorkOrderEngine`, `PatchEngine`, `worktree`, `ReviewPipeline`, `CostGovernor`, `TrustGate`. NON creare un altro orchestratore, repository di stato o driver Git. I provider restano sessioni isolate; l'unico writer finale è il gateway Weave.

## Protocollo di conformità
`AgentRun{id,task_id,provider,model,policy_scope,base_commit,context_receipt,started_at,heartbeat,status}`
`PatchProposal{id,agent_run,requirement_refs,base_commit,file_digest,unified_diff,changed_symbols,evidence_refs}`
`IntegrationReceipt{proposal_ids,decision,canonical_commit,gate_evidence,conflict_reason,charged_usage}`
1. Proprietario sceglie agenti oppure approva `auto`; si registra la scelta.
2. Modelli diversi ricevono viste autorizzate del medesimo stato, non una chat condivisa fittizia.
3. Gli agenti operano su snapshot isolati o transazioni; gli output sono proposte.
4. Weave controlla `base_commit` + hash file, conflict classification e policy; rigetta aggiornamenti stantii.
5. Fusione semantica proposta da LLM non è prova: AST compile/test/review sono obbligatori.
6. Una sola transazione avanza il commit canonico. Fallimento di un gate lascia branch ufficiale invariato.
7. Cost ledger registra consumo reale o `unknown`, senza convertire stime in costi effettivi.

## Test di accettazione
- T18-01: Claude + Codex (o due provider effettivamente distinti) modificano stesso file su due funzioni; integrazione conserva entrambe.
- T18-02: modifiche incompatibili sullo stesso simbolo → pausa e scelta motivata, nessuna scrittura.
- T18-03: crash agente durante patch e riavvio → proposta ripresa o rifiutata una sola volta.
- T18-04: modifiche parallele e commit concorrente → compare-and-swap blocca stale.
- T18-05: negata pubblicazione senza owner gate; log audit completo.
- T18-06: la stessa demo con provider mock, poi in ambiente controllato con provider reali; report distingue le due modalità.
- T18-07: token e costo misurati per task; confronto con workflow sequenziale.
**Gate:** benchmark reale riproducibile e zero lost update in almeno 100 interleaving riproducibili.
