# Documentazione di Ryzhuk OS

Per riprendere il lavoro apri lo [stato dello sviluppo](STATO-SVILUPPO.md). Per avviare il programma apri i [primi passi](ONBOARDING.md). Il [manuale](MANUALE.md) spiega come usare la plancia.

## Come leggere l’archivio

| Se cerchi | Dove guardare | Come interpretarlo |
|---|---|---|
| Prova che una funzione esiste | [Stato](STATO-SVILUPPO.md) e [rapporto dell’ultima integrazione](implementation/BACKUP-BRANCH-INTEGRATION-2026-12-07.md) | Controlla cosa è stato eseguito e in quale ambiente. |
| Come è costruito un componente | [Architettura](architecture/), [note di sviluppo](implementation/), [formati di scambio](contracts/) | Qui convivono codice realizzato e progetti futuri. Le note hanno la data del lavoro originario. |
| Come operare sul PC | [Procedure](runbooks/) | Verifica i requisiti del dispositivo e del servizio richiesto. |
| Idee per il futuro | [Synapse e Weave](specs/synapse-weave/), [progetti della piattaforma](superpowers/specs/) | Una specifica descrive il risultato desiderato. Gli esempi di dati verificano i formati. |
| Sequenza degli incarichi precedenti | [Piani di settembre](superpowers/plans/), [istruzioni di campagna](cline/), [piano commerciale](ROADMAP-PREZZO.md) | Conservano le decisioni dell’epoca. Alcuni percorsi usano il vecchio nome `agenthub`; il programma attuale è in `ryzhuk_os`. |
| Provenienza, materiali e confronti | [Studi sull’editor](reverse_engineering/), [materiali grafici](../brand/), [licenze di terzi](../THIRD_PARTY_NOTICES.md) | Le fonti di studio documentano l’origine di un’idea. |

## Catalogo per argomento

Ogni gruppo si apre separatamente. I rapporti con data conservano le prove originali. Nel catalogo compaiono anche le istruzioni di lavoro e i riferimenti tecnici fuori dalla cartella dei documenti.

<details>
<summary>Guide e aree funzionali (22)</summary>

- [Agent Operating System — orchestration strategy](AGENT_OPERATING_SYSTEM.md)
- [Agent Skill Catalog and Dynamic Skill Loading](AGENT_SKILL_CATALOG.md)
- [Agent / World Simulation Layer](AGENT_WORLD_SIMULATION.md)
- [Ciclo di sviluppo autonomo](AUTONOMOUS_DEVELOPMENT_CYCLE.md)
- [Autonomous Execution Cycle](AUTONOMOUS_EXECUTION_CYCLE.md)
- [Autonomous Work Cycle](AUTONOMOUS_WORK_CYCLE.md)
- [Graph Engineering and Dynamic Workflow](GRAPH_ENGINEERING_DYNAMIC_WORKFLOW.md)
- [Local Agent/World Simulation](LOCAL_AGENT_WORLD_SIMULATION.md)
- [Local Simulation Runtime](LOCAL_SIMULATION_RUNTIME.md)
- [Long-running agent execution](LONG_RUNNING_AGENTS.md)
- [Manuale delle funzioni di Ryzhuk OS](MANUALE.md)
- [MiroFish Dynamic Workflow](MIROFISH_DYNAMIC_WORKFLOW.md)
- [MiroFish Tool](MIROFISH_TOOL.md)
- [Primi passi con Ryzhuk OS](ONBOARDING.md)
- [Real Agent Runtime](REAL_AGENT_RUNTIME.md)
- [RyzhukOS — tabella di marcia per alzare il prezzo](ROADMAP-PREZZO.md)
- [Ryzhuk-native AI Knowledge Extractor](RYZHUK_AI_KNOWLEDGE_EXTRACTOR.md)
- [Ryzhuk Knowledge Engine](RYZHUK_KNOWLEDGE_ENGINE.md)
- [Ryzhuk-native MiroFish architecture](RYZHUK_NATIVE_MIROFISH.md)
- [Scheduler and Execution Engine](SCHEDULER_EXECUTION_ENGINE.md)
- [Scelta delle capacità, degli strumenti e dei modelli](SKILL_RUNTIME.md)
- [Ryzhuk OS · Stato dello sviluppo al 7 dicembre 2026](STATO-SVILUPPO.md)

</details>

<details>
<summary>Documenti principali (4)</summary>

- [Ryzhuk OS — registro delle modifiche](../CHANGELOG.md)
- [Contribuire a RyzhukOS](../CONTRIBUTING.md)
- [Ryzhuk OS](../README.md)
- [Componenti di terzi / Third-party components](../THIRD_PARTY_NOTICES.md)

</details>

<details>
<summary>Procedure operative (2)</summary>

- [Runbook — Assistente vocale Ryzhuk OS](runbooks/assistant_operations.md)
- [Compute & Desktop — Recovery & Operations runbook](runbooks/compute-desktop-recovery.md)

</details>

<details>
<summary>Architettura e responsabilità (4)</summary>

- [Capability e Secret Broker](architecture/CAPABILITY_AND_SECRET_BOUNDARY.md)
- [Control-plane boundaries](architecture/CONTROL_PLANE_BOUNDARIES.md)
- [RyzhukOS — Multi-Mode Runtime Architecture](architecture/MULTI-MODE-RUNTIME.md)
- [Secret Broker](architecture/SECRET_BROKER.md)

</details>

<details>
<summary>Rapporti di sviluppo, disegni e collaudi (52)</summary>

- [Agent Communication Layer e Workspace Control Panel](implementation/AGENT-COMMUNICATION-WORKSPACE-CONTROL.md)
- [Agent Control Plane](implementation/AGENT-CONTROL-PLANE.md)
- [Agent Inbox](implementation/AGENT-INBOX.md)
- [Punto 14 — Agent Lifecycle & Heartbeat](implementation/AGENT-LIFECYCLE-HEARTBEAT.md)
- [Agent Message Bus](implementation/AGENT-MESSAGE-BUS.md)
- [Agent Observability](implementation/AGENT-OBSERVABILITY.md)
- [Agent Recovery](implementation/AGENT-RECOVERY.md)
- [Punto 7 - Agent Workspace](implementation/AGENT-WORKSPACE.md)
- [Integrazione dei rami del backup — 7 dicembre 2026](implementation/BACKUP-BRANCH-INTEGRATION-2026-12-07.md)
- [Incremento 3 — Company Blueprint](implementation/COMPANY-BLUEPRINT.md)
- [Connector Governance](implementation/CONNECTOR-GOVERNANCE.md)
- [Context Broker](implementation/CONTEXT-BROKER.md)
- [Punto 6 — Cost / Model Router](implementation/COST-MODEL-ROUTER.md)
- [Director / Orchestrator](implementation/DIRECTOR-ORCHESTRATOR.md)
- [Division Auto-Configurator](implementation/DIVISION-AUTO-CONFIGURATOR.md)
- [Durable Workflow — verifica Incremento 2](implementation/DURABLE-WORKFLOW-VERIFICATION.md)
- [End-to-End Integration Spine](implementation/END-TO-END-INTEGRATION-SPINE.md)
- [Punto 12 - Evaluation & Score Pipeline](implementation/EVALUATION-SCORE.md)
- [Governed Model Pipeline](implementation/GOVERNED-MODEL-PIPELINE.md)
- [Nuova grafica di Ryzhuk OS e del pannello Ryzhuk Assistant — blocco G](implementation/GRAFICA-G.md)
- [Incremento 6 — Control Center](implementation/INCREMENT-6-CONTROL-CENTER-VERIFICATION.md)
- [Incremento 7 — RyzhukOS Governor](implementation/INCREMENT-7-GOVERNOR-VERIFICATION.md)
- [Incremento 8 — Dogfooding RyzhukAI.net](implementation/INCREMENT-8-DOGFOODING-STATUS.md)
- [Incremento 9 — Cloud Bridge](implementation/INCREMENT-9-CLOUD-BRIDGE-STATUS.md)
- [Ryzhuk OS — acceptance gate for Lead Agent dispatch](implementation/LEAD-DISPATCH-ACCEPTANCE-2026-11-06.md)
- [Ryzhuk Local Forge con Gitea e Workspace AI](implementation/LOCAL-FORGE-GITEA-WORKSPACES.md)
- [Marketplace persistence](implementation/MARKETPLACE-PERSISTENCE.md)
- [Punto 11 - Memory Index](implementation/MEMORY-INDEX.md)
- [Incremento 4 — Model Gateway](implementation/MODEL-GATEWAY-INCREMENT-4.md)
- [RyzhukOS — completamento dei blocchi operativi](implementation/OPERATING-BLOCKS-COMPLETION-2026-10-06.md)
- [Ryzhuk OS — Catalogo preliminare di riuso OSS (2026-11-06)](implementation/OSS-REUSE-CATALOG-2026-11-06.md)
- [Punto 10 - Patch Engine](implementation/PATCH-ENGINE.md)
- [Real Training -> Candidate -> Evaluation -> Release](implementation/REAL-TRAINING-GOVERNANCE.md)
- [Real Weight Lab](implementation/REAL-WEIGHT-LAB.md)
- [Release Gate](implementation/RELEASE-GATE.md)
- [Remote Compute Adapters](implementation/REMOTE-COMPUTE-ADAPTERS.md)
- [Remote Training Governance](implementation/REMOTE-TRAINING-GOVERNANCE.md)
- [Punto 8 - Repository Index](implementation/REPO-INDEX.md)
- [Punto 13 — Review & Approval Pipeline](implementation/REVIEW-APPROVAL-PIPELINE.md)
- [Router Studio, Model Intelligence e Fast Decision Router](implementation/ROUTER-STUDIO-MODEL-INTELLIGENCE.md)
- [SecretBroker → percorsi di esecuzione: stato, prove e decisioni richieste](implementation/SECRET-BROKER-INTEGRATION-REPORT.md)
- [Incremento 5 — Secure Tool Runtime](implementation/SECURE-TOOL-RUNTIME-INCREMENT-5.md)
- [Skill & Plugin Marketplace Manager](implementation/SKILL-PLUGIN-MARKETPLACE.md)
- [Task / Work Order Engine](implementation/TASK-WORK-ORDER-ENGINE.md)
- [Base unificata per 5 motori OSS (fase 1)](implementation/UNIFIED-OSS-ENGINE-BASE.md)
- [Ryzhuk OS — GitHub component reuse audit (2026-11-06)](implementation/UPSTREAM-COMPONENT-REUSE-AUDIT-2026-11-06.md)
- [Punto 9 - Workspace Index](implementation/WORKSPACE-INDEX.md)
- [Compute & Desktop Agency — Integration Map](implementation/compute-desktop-integration-map.md)
- [Lead Agent Orchestration](implementation/lead-agent-orchestration.md)
- [AI Model Engineering Laboratory — mappa di integrazione](implementation/model-lab-integration-map.md)
- [Project Intelligence Fabric — mappa di integrazione](implementation/project-intelligence-integration-map.md)
- [Remote, Browser & Vault — mappa di integrazione](implementation/remote-browser-vault-integration-map.md)

</details>

<details>
<summary>Formati di scambio (2)</summary>

- [Contratti dell'assistente vocale](contracts/assistant_contracts.md)
- [README](../schemas/contracts/README.md)

</details>

<details>
<summary>Progetti della piattaforma (6)</summary>

- [RyzhukOS Premium Agent Platform — Specifica architetturale](superpowers/specs/2026-09-22-ryzhukos-premium-agent-platform-design.md)
- [Ryzhuk Evolutionary Intelligence — Specifica di progettazione](superpowers/specs/2026-09-23-ryzhuk-evolutionary-intelligence-design.md)
- [RyzhukOS Office Lab — specifica di progettazione](superpowers/specs/2026-09-23-ryzhukos-office-lab-design.md)
- [Ryzhuk OS PC–Mobile Bootstrap Design](superpowers/specs/2026-09-24-pc-mobile-bootstrap-design.md)
- [Screenpipe Integration Design](superpowers/specs/2026-09-24-screenpipe-integration-design.md)
- [SPEC RCF-CACHE-002 — Cache dei risultati condivisa direttamente tra modelli AI](superpowers/specs/2026-11-06-rcf-direct-shared-result-cache-v1.md)

</details>

<details>
<summary>Synapse e Weave · ricerca, esempi e prove (9)</summary>

- [Audit architetturale Ryzhuk OS — SPEC e lacune](specs/synapse-weave/AUDIT_EXISTING_SPECS_2026-11-06.md)
- [Synapse + Weave — Specifiche di ricerca per Ryzhuk OS](specs/synapse-weave/README.md)
- [Roadmap Ryzhuk OS Synapse + Weave — v0.3](specs/synapse-weave/ROADMAP_V0.3.md)
- [Ryzhuk Weave — prova locale e percorso al test con due provider reali](specs/synapse-weave/TEST_EXECUTION_2026-11-06.md)
- [Contratti di interscambio v0.3](specs/synapse-weave/contracts/README.md)
- [Scenario integrato — una nuova funzionalità EasyBook sviluppata da agenti Ryzhuk OS](specs/synapse-weave/examples/SCENARIO_EASYBOOK.md)
- [Ricerca di anteriorità e combinazioni proposte — 2026-11-06](specs/synapse-weave/research/ANTERIORITA_E_NOVITA_2026_11_06.md)
- [Ricerca comparativa — Synapse + Weave / 6 novembre 2026](specs/synapse-weave/research/RICERCA_COMPARATIVA_v0.2_2026_11_06.md)
- [Ryzhuk OS — Roadmap di realizzazione e decisioni architetturali (v0.2)](specs/synapse-weave/research/ROADMAP_E_ADR_v0.2.md)

</details>

<details>
<summary>Synapse e Weave · lavori aperti 017–021 (5)</summary>

- [SPEC 017 — Canonical Spec Registry & Requirement Traceability](specs/synapse-weave/gaps/SPEC_017_CANONICAL_SPEC_REGISTRY.md)
- [SPEC 018 — Real Multi-Agent File Conformance Profile](specs/synapse-weave/gaps/SPEC_018_REAL_AGENT_FILE_CONFORMANCE.md)
- [SPEC 019 — Cross-Plane Transactions & Causal Recovery](specs/synapse-weave/gaps/SPEC_019_TRANSACTION_COHERENCE_RECOVERY.md)
- [SPEC 020 — Cross-Model Data Egress, Revocation & Taint Policy](specs/synapse-weave/gaps/SPEC_020_CROSS_MODEL_DATA_POLICY.md)
- [SPEC 021 — End-to-End Evidence Lab & Performance Baselines](specs/synapse-weave/gaps/SPEC_021_VERIFICATION_EVIDENCE_LAB.md)

</details>

<details>
<summary>Synapse e Weave · specifiche 001–016 (16)</summary>

- [SPEC 004 — Ryzhuk Agent Director: scelta, assegnazione e continuità dei lavori](specs/synapse-weave/specs/RYZHUK_DIRECTOR_SPEC_004_AGENT_CONTROL.md)
- [RYZHUK SYNAPSE — Specifica di progettazione](specs/synapse-weave/specs/RYZHUK_SYNAPSE_SPEC_001.md)
- [SPEC 007 — Synapse x Weave: memoria causale, aggiornamenti live e cache riutilizzabile](specs/synapse-weave/specs/RYZHUK_SYNAPSE_SPEC_007_CAUSAL_MEMORY.md)
- [SPEC 006 — Ryzhuk TrustGate: autorizzazioni, prove e spese](specs/synapse-weave/specs/RYZHUK_TRUST_SPEC_006_VERIFICATION_POLICY.md)
- [RYZHUK WEAVE — Specifica tecnica per lo sviluppo collaborativo multi-agente](specs/synapse-weave/specs/RYZHUK_WEAVE_SPEC_002.md)
- [SPEC 003 — Ryzhuk Weave Live Workspace Protocol (LWSP)](specs/synapse-weave/specs/RYZHUK_WEAVE_SPEC_003_LIVE_WORKSPACE.md)
- [SPEC 005 — Ryzhuk Semantic Fusion e motore di risoluzione dei conflitti](specs/synapse-weave/specs/RYZHUK_WEAVE_SPEC_005_SEMANTIC_FUSION.md)
- [SPEC 008 — ThoughtBridge — Linguaggio cognitivo intermedio](specs/synapse-weave/specs/SPEC_008_THOUGHTBRIDGE_CIR.md)
- [SPEC 009 — FutureFork — Laboratorio controfattuale multi-agente](specs/synapse-weave/specs/SPEC_009_FUTUREFORK.md)
- [SPEC 010 — SpecDNA — Specifiche viventi e prove bidirezionali](specs/synapse-weave/specs/SPEC_010_SPECDNA.md)
- [SPEC 011 — SkillFoundry — Fonderia di capacità native](specs/synapse-weave/specs/SPEC_011_SKILLFOUNDRY.md)
- [SPEC 012 — FailureVaccine — Immunità trasferibile fra progetti](specs/synapse-weave/specs/SPEC_012_FAILUREVACCINE.md)
- [SPEC 013 — TrialMarket — Economia degli esperimenti AI](specs/synapse-weave/specs/SPEC_013_TRIALMARKET.md)
- [SPEC 014 — DisputeLab — Tribunale delle ipotesi falsificabili](specs/synapse-weave/specs/SPEC_014_DISPUTELAB.md)
- [SPEC 015 — CleanRoom Studio — Ricostruzione autonoma di comportamenti](specs/synapse-weave/specs/SPEC_015_CLEANROOMSTUDIO.md)
- [SPEC 016 — Verification Compiler — Prove generate dagli obblighi](specs/synapse-weave/specs/SPEC_016_VERIFICATIONCOMPILER.md)

</details>

<details>
<summary>Piani di lavoro di settembre (21)</summary>

- [RyzhukOS Office Lab and Workbench — Execution Index](superpowers/plans/2026-09-23-00-cline-deepseek-execution-index.md)
- [Foundation Integrity and Delivery Contract Plan](superpowers/plans/2026-09-23-00a-foundation-integrity.md)
- [Foundation and Persistence Implementation Plan](superpowers/plans/2026-09-23-01-foundation-persistence.md)
- [Workbench, Workspace and Terminal Implementation Plan](superpowers/plans/2026-09-23-02-workbench-workspace-terminal.md)
- [Office Studio and Model Discovery Implementation Plan](superpowers/plans/2026-09-23-03-offices-model-discovery.md)
- [AI Office Architect and Office Completeness Plan](superpowers/plans/2026-09-23-03a-ai-office-architect.md)
- [Forms, Front Desk and Quote Simulation Implementation Plan](superpowers/plans/2026-09-23-04-forms-frontdesk-quote.md)
- [GitHub Workspace and Plugin Center Implementation Plan](superpowers/plans/2026-09-23-05-github-plugins.md)
- [Workbench Studios Implementation Plan](superpowers/plans/2026-09-23-06-workbench-studios.md)
- [Execution Lab, Test Center and Observability Implementation Plan](superpowers/plans/2026-09-23-07-execution-test-observability.md)
- [Prompt Engineering Studio Implementation Plan](superpowers/plans/2026-09-23-08-prompt-engineering-studio.md)
- [Capability Hub and Skill Studio Implementation Plan](superpowers/plans/2026-09-23-09-capability-skill-hub.md)
- [AI Architecture Studio Implementation Plan](superpowers/plans/2026-09-23-10-ai-architecture-studio.md)
- [Creative Style Studio Implementation Plan](superpowers/plans/2026-09-23-11-creative-style-studio.md)
- [Control Plane Completion Plan](superpowers/plans/2026-09-23-11a-control-plane-completion.md)
- [Final UI Control and Acceptance Certification Plan](superpowers/plans/2026-09-23-12-ui-control-acceptance.md)
- [Ryzhuk Evolutionary Intelligence — Execution Index](superpowers/plans/2026-09-23-13-00-evolutionary-intelligence-index.md)
- [Evolution Domain and Persistence Implementation Plan](superpowers/plans/2026-09-23-13-01-evolution-domain-persistence.md)
- [Population and Experiment Engine Implementation Plan](superpowers/plans/2026-09-23-13-02-population-experiment-engine.md)
- [Evaluation, Promotion and Learning Implementation Plan](superpowers/plans/2026-09-23-13-03-evaluation-promotion-learning.md)
- [Evolution UI, Integration and Acceptance Implementation Plan](superpowers/plans/2026-09-23-13-04-ui-integration-acceptance.md)

</details>

<details>
<summary>Studi sui componenti (1)</summary>

- [F0 → F1 — Native transactional editor for Ryzhuk OS](reverse_engineering/F1-NATIVE-EDIT.md)

</details>

<details>
<summary>Grafica e marchio (2)</summary>

- [RyzhukOS — marchio](../brand/ryzhukos/README.md)
- [Sorgenti del marchio](../brand/ryzhukos/sorgenti/LEGGIMI.md)

</details>

<details>
<summary>Istruzioni e registri di sviluppo (24)</summary>

- [Active Task](../.cline/memory/active-task.md)
- [Architecture Map](../.cline/memory/architecture-map.md)
- [Registro contratti — Ryzhuk OS](../.cline/memory/contract-registry.md)
- [Decisions](../.cline/memory/decisions.md)
- [Project State](../.cline/memory/project-state.md)
- [Verified Commands](../.cline/memory/verified-commands.md)
- [Contratto operativo fondamentale](../.clinerules/00-core-contract.md)
- [RyzhukOS execution contract](../.clinerules/00-ryzhukos-core.md)
- [Efficienza token senza perdita di qualità](../.clinerules/00-token-efficenza.md)
- [Contesto e token](../.clinerules/01-context-token-efficiency.md)
- [Esecuzione completa](../.clinerules/02-complete-execution.md)
- [Verifica obbligatoria](../.clinerules/03-verification-and-testing.md)
- [Comunicazione breve e completa](../.clinerules/04-communication-style.md)
- [Indipendenza dal modello](../.clinerules/05-model-portability.md)
- [Sicurezza, filesystem e Git](../.clinerules/06-safety-and-git.md)
- [Avanzamento e ripresa](../.clinerules/07-progress-and-resume.md)
- [Qualità massima del risultato](../.clinerules/08-quality-maximization.md)
- [09 — Metodo RYZHUK e documenti canonici](../.clinerules/09-ryzhuk-method.md)
- [Python backend rules](../.clinerules/10-python-backend.md)
- [Frontend parity rules](../.clinerules/20-frontend-parity.md)
- [Test and evidence rules](../.clinerules/30-tests-and-evidence.md)
- [Istruzione operativa sostituita](../.clinerules/mod.md)
- [pull_request_template](../.github/pull_request_template.md)
- [Cline/Clean + DeepSeek V4 Pro — Start Here](cline/START-HERE.md)

</details>
