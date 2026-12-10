# Riuso per il «Motore del progetto dalla A alla Z» (10/12/2026)

Base dello spec `docs/superpowers/specs/2026-12-10-motore-progetto-design.md`. Sintesi di quattro ricerche (online,
interna, collaudo e apprendimento, ambienti). Licenze lette dal file LICENSE o dal campo `license` di `gh api` il
10/12/2026. Modi: (a) programma esterno, (b) idea riscritta, (c) copia con licenza annotata. «Non verificato» =
non controllato in questa sessione. Nessuna voce qui aggiunge una dipendenza: quelle facoltative sono domande
per il capo (spec, sezione 8).

## 1. Già nel progetto (verificato con grep su `main` = `282aa98`)

| Pezzo | Dove | Uso nel motore |
|---|---|---|
| Stati del lavoro e transizioni | `ryzhuk_os/contracts/work_order.py:41`, `durable.py:92` (`TRANSITIONS`) | scheletro delle fasi: nessuno stato nuovo |
| Archivio durevole, coda, retry, compensazione | `durable.py:307` `WorkflowStore`, `durable_execution.py:30` | ripresa dopo il riavvio, rollback di tappa |
| Motore di incarichi, scheduler, esecuzione | `work_orders.py:145`, `scheduler.py:40`, `execution_engine.py:61` | una tappa = un incarico |
| Cassetta del capo e gate | `owner_inbox.py:39`, `gate.py:59` | domande al capo e approvazioni |
| Registro firmato | `ledger.py:76` | una riga per ogni passo |
| Governor e rilascio | `governor.py:133`, `release_gate.py:27`, `release_plane.py:53`, `quality_gate.py:31` | revisione indipendente, unione, rilascio |
| Catalogo errori | `failure_memory.py:231` | «errore, regola, controllo» |
| Strumenti, programmi esterni | `tool_catalog.py:246`, `bridge_process.py:163` | `git` e `gh` senza shell |
| Filtro d'uscita | `egress.py:558` `outbound` | ogni testo verso GitHub |
| Flag, memoria, skill | `feature_flags.py`, `hierarchical_memory.py:119`, `memory_curator.py:398`, `skills.py:24` | interruttori, preferenze, profili d'agente |
| Processo di oggi | `docs/ottimizzazione/processo-di-lavoro.md`, `regia.md`, `scripts/controlli_pr.py`, `unisci-tappa.sh`, `attendi-ci.sh`, `commit.sh`, `.claude/agents/`, `.claude/hooks/` | da portare dentro il prodotto |

## 2. Strumenti del capo fuori dal repo (copia permessa, provenienza annotata)

| File | Cosa dà | Letto |
|---|---|---|
| `~/.claude/skills/carlo/previsioni.py` | prevede la risposta del capo, registra l'esito; `can-decide`: decide da solo solo se p ≥ 0,8 e, su almeno 10 previsioni risolte, il limite basso di Wilson al 95 % è ≥ 0,7 | docstring e costanti (`HIGH`, `MIN_N`, `MIN_LOWER`) |
| `~/.claude/skills/carlo/soddisfazione.py`, `autocritica.py` | punteggio di soddisfazione e registro incidenti con rimedio «strutturale» | solo i nomi delle funzioni, corpo non letto: non verificato |
| `~/.claude/tools/sessions/limiti.py` | finestre d'uso e freni per sessioni (`decisione`, `check`, `alert`) | solo i nomi delle funzioni, corpo non letto: non verificato |
| `~/.claude/skills/carlo/agent_guard.py` | `MAX_GIRI = 3` (riga 43): tetto ai giri di critica | verificato la costante |

## 3. Online (da `riuso-motore-online`, `riuso-motore-collaudo-apprendimento`, `riuso-ambienti`)

| Progetto | Licenza | Cosa prendere | Modo |
|---|---|---|---|
| github/spec-kit | MIT | catena spec, piano, task; «constitution»; fase clarify con marcatori `[NEEDS CLARIFICATION]` | (b), template copiabili annotati; non installare la CLI |
| BMAD-METHOD | MIT | piano leggero o pesante secondo la complessità | (b) |
| claude-task-master | MIT + Commons Clause | solo modello dati del task | (b); NON copiare codice |
| qodo-ai/pr-agent | MIT | prompt e formato d'esito della revisione | (b) o (c) sui prompt |
| pluggy | MIT | contratto piccolo per fasi estendibili (idea) | (b); la libreria standard basta |
| LangGraph, Prefect | MIT, Apache-2.0 | pausa, domanda al capo, ripresa con la risposta | (b) solo idea |
| DBOS, Temporal, Hatchet, Inngest | MIT, MIT, MIT, Apache-2.0 | esecuzione durevole | scartati: `durable.py` basta per uso personale |
| OpenHands, SWE-agent, MetaGPT, ChatDev | MIT, MIT, MIT, Apache-2.0 | motore esterno / idee di interfaccia | (a) o (b); già in `external_engines.py` |
| AutoCodeRover | Source-Available non permissiva | nulla | non copiare |
| Playwright Python | Apache-2.0 | tracce, video, schermate, `expect` | già in `THIRD_PARTY_NOTICES.md:53` e `pyproject.toml:28` (extra `browser`) |
| Playwright test agents (planner, generator, healer) | Apache-2.0 | prompt dei tre agenti | (b) o (c) con avviso |
| Playwright MCP | Apache-2.0 | snapshot di accessibilità a pochi token | (a) solo in collaudo; versione 0.x |
| Stagehand | MIT | idea: la prima volta l'AI scrive lo script, poi gira senza modello | (b) |
| Skyvern | AGPL-3.0 | nulla | scartato |
| mem0, Graphiti | Apache-2.0 | profilo preferenze a fatti datati con `valido_da` e `valido_fino` | (b) |
| Reflexion, Voyager | MIT | fallimento, riflessione, regola; libreria di ricette provate | (b) |
| MADR | NOASSERTION (da leggere nel file) | modello di file decisione (ADR) | (b), riscritto |
| Unleash (client) | MIT | idea di strategie per i flag | (b) |
| Alembic | MIT | schema `upgrade/downgrade` | (b) con un runner piccolo; la libreria richiede SQLAlchemy: domanda al capo |
| DSPy | MIT | ottimizzare prompt su una metrica | (b) per ora; domanda al capo |
| Dev Containers, Worktrunk, Vibe Kanban, Superset | MIT, Apache-2.0, Apache-2.0, MIT | ambienti e sessioni | sono dello spec Ambienti-sessioni |

Prodotti chiusi (Devin, Kiro, Copilot agent, Jules, Codex cloud, Factory, CodeRabbit): non verificati, solo
ispirazione generica. Idee migliori in ordine: (1) triage a tre vie e profilo preferenze, che nessuno offre;
(2) fasi come plugin con `Protocol` e registro; (3) pausa «in attesa del capo» persistita; (4) collaudo con Playwright
a script salvati; (5) retrospettiva che diventa regola con controllo.
