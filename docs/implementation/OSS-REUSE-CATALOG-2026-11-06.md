# Ryzhuk OS — Catalogo preliminare di riuso OSS (2026-11-06)

## Scopo e limiti

Uso esclusivamente privato dichiarato dal proprietario; non assumere che questo annulli le licenze. Catalogo basato su verifica dell'esistenza dei repository e lettura dei README su GitHub, **non** su audit completo dei file sorgente, delle licenze di ogni dipendenza, né su prove eseguibili. Nessun componente esterno è stato ancora importato. Non aggiungere dipendenze senza test e controllo licenze.

Ryzhuk OS possiede già WorkOrderEngine, AgentMessageBus, LeadAgent, durable workflows, recovery, model/cost router, MCP client e Playwright opzionale. Obiettivo: evitare doppie code, router, bus e database.

## Candidati verificati e decisione preliminare

| Repository | Funzionalità da valutare | Decisione | Motivo / verifica necessaria |
|---|---|---|---|
| https://github.com/OpenHands/software-agent-sdk | Tools di editing, shell, workspace, agent execution | **POC P0** | Python/TypeScript/REST; verificare dipendenze, API minime, isolamento, licenza file |
| https://github.com/microsoft/project-telescope | Telemetria locale coding agents | **POC P1** | Release sperimentale, Windows supportato; verificare accesso a eventi e sorgenti, non assumere API stabili |
| https://github.com/langchain-ai/langgraph | Checkpoint, durable graph | **Reference P2** | Funzioni già coperte da Ryzhuk OS; evitare secondo orchestratore |
| https://github.com/open-telemetry/opentelemetry-python-contrib | Instrumentation Python | **POC P1** | Tracing con correlation ID e redazione dati; minimizzare SDK/exporter |
| https://github.com/microsoft/agent-lightning | Valutazione e ottimizzazione agenti | **Rimandare P2** | Training non necessario per primo ciclo di sviluppo autonomo |
| https://github.com/microsoft/playwright-mcp | Browser automation tramite accessibility tree | **POC P0** | Node.js 18+; confrontare con Playwright Python esistente e CLI più parsimoniosa in token |
| https://github.com/modelcontextprotocol/python-sdk | MCP client/server e transports | **POC P1** | README corrente richiede Python 3.11+; Ryzhuk OS dichiara Python >=3.10; verificare version pin/migrazione |
| https://github.com/BerriAI/litellm | Unified provider gateway, usage | **Reference P1** | LiteLLM è già optional in pyproject; confrontare con router esistente, non introdurre un proxy obbligatorio |
| https://github.com/langfuse/langfuse | Traces, prompt/evaluation dashboard | **Reference P2** | Valutare solo se tracing locale non basta; self-host richiede infrastruttura aggiuntiva |
| https://github.com/crewAIInc/crewAI | Team/roles agent orchestration | **Reference P2** | TeamBuilder e LeadAgent già esistenti; no secondo framework di orchestrazione |
| https://github.com/microsoft/autogen | Agent messaging/team patterns | **Non integrare** | README segnala progetto archived; usare solo come riferimento storico |
| https://github.com/PrefectHQ/prefect | Workflow scheduling/retries | **Reference P2** | Duplicazione del durable workflow interno |
| https://github.com/temporalio/sdk-python | Distributed durable execution | **Reference P2** | Richiede valutare server/infrastruttura e duplicazione del motore locale |
| https://github.com/Aider-AI/aider | Editing Git-aware e patch applicabili | **POC P1** | Valutare algoritmi di patch/repo-map senza importare tutta la CLI |

## Sequenza POC senza spese API

1. **P0 browser**: confronto riproducibile Playwright Python corrente vs Playwright MCP/CLI su tre task locali: navigazione, compilazione form, verifica DOM. Metriche: token input/output, durata, errori, dipendenze e capacità di recupero. Nessuna navigazione su account reali.
2. **P0 coding**: estrarre elenco dei tool OpenHands SDK (path e dipendenze esatti), fare wrapper minimo di shell/file in sandbox, verificare permission gate e stop globale. Non copiare il runtime completo.
3. **P1 tracing**: prova OpenTelemetry con mission_id/work_order_id/agent_id, senza segreti né testo integrale dei prompt, esportazione locale disattivabile.
4. **P1 coding diff**: confrontare Aider con l'editor/file watcher già presente, misurando conflitti, patch failure e rollback.
5. **P1 MCP**: prova compatibilità versione Python e API MCP già esistenti; decisione di upgrade Python solo dopo matrix test.
6. **P2**: training/observability dashboard distribuite soltanto dopo una missione completa e recovery dimostrati.

## Gate obbligatori prima di importare codice

- Confermare licenza del repository **e dei singoli file**, copyright/NOTICE e licenze delle dipendenze transitive; mantenere gli avvisi richiesti.
- Identificare commit/tag di origine, path originali, checksum, modifiche locali e motivazione del riuso.
- Nessuna esecuzione di install script di terzi o comandi remoti senza revisione.
- Nessuna esposizione di chiavi, prompt privati, repository privati o dati personali a servizi esterni.
- Test unitari, integration smoke test, quality gate, regressioni sicurezza e rollback.
- Preferire wrapper o piccole funzioni al fork di un'intera piattaforma; se il codice importato richiede troppe dipendenze, interrompere POC.

## Contratti di integrazione

- I tool esterni sono invocati **solo** dal runtime governato con WorkOrder ID, capability e budget autorizzati.
- Ogni evento pubblicato nel bus esistente; nessun secondo message bus.
- Ogni modifica file deve rispettare workspace scope, approval, audit e stop globale.
- Tutti i costi provider passano nel router contabile esistente; mai assumere che abbonamenti web/CLI autorizzino API a pagamento.
- Test con fake provider prima di Codex/Claude reali. L'abilitazione di Claude richiede autorizzazione esplicita del proprietario.

## Stato

**Ricerca preliminare completata su 14 README, integrazione NON iniziata.** Per l'estrazione puntuale dei file servono esame del source tree, scelta di versioni fissate e POC misurati. Non dichiarare componenti pronti o costi risparmiati senza benchmark.

## Source inspection increment — OpenHands vs Ryzhuk OS

Source files inspected (GitHub default branches; commit pin still pending):
- OpenHands `openhands-tools/openhands/tools/file_editor/definition.py`: `FileEditorAction` with `view`, `create`, `str_replace`, `insert`, `undo_edit`, schema validation and observation/diff support. Dependencies include `openhands.sdk.tool`, `pydantic`, `rich` and OpenHands diff helpers. **Decision:** do not copy this class alone; it is tightly coupled to SDK runtime. Extract behavior requirements into a governed adapter and compare with Ryzhuk OS file editor/watch.
- OpenHands `openhands-tools/openhands/tools/terminal/definition.py`: persistent shell tool, typed action, bounded output and malformed-command detection; coupled to SDK tool/LLM models and terminal helpers. **Decision:** review the bounded output and command validation as patterns; never bypass Ryzhuk OS terminal permission gates.
- Playwright MCP `README.md` and `tests/capabilities.spec.ts`: accessibility snapshots, browser actions and testable capability names; Node.js 18+ external service. **Decision:** compare MCP vs CLI vs current Playwright Python rather than importing a TypeScript runtime into the Python core.
- Ryzhuk OS `ryzhuk_os/skill_catalog.py`: already lists Playwright CLI skills and external skill provenance. **Avoid duplicate skill catalog.**
- Ryzhuk OS `THIRD_PARTY_NOTICES.md`: existing dependency/vendor attribution mechanism. Add new imports here only after pinning actual copied files and license review.

**Immediate implementation recommendation:** POC first as an adapter behind existing permission/WorkOrder contracts, not direct vendoring of SDK tools. The inspected OpenHands modules are not standalone files. No source code imported and no tests executed in this increment.
