# Piano unico — «Plancia della squadra» (Ryzhuk OS)

> Spec di riferimento: `docs/superpowers/specs/2026-12-08-plancia-squadra-design.md`.

- **Obiettivo:** portare `main` allo spec approvato `docs/superpowers/specs/2026-12-08-plancia-squadra-design.md`
  (quaderno `:37`).
- **Base:** `main` @ d597458. Il codice è uguale a cb71afd; cambiano solo i documenti. Tutti i file:riga del piano
  sono stati riverificati su d597458.
- **Dove sta il piano:** prima di S01 si copia in `docs/superpowers/plans/2026-12-08-plancia-squadra.md`, insieme al
  registro (sez. 9), con una PR di soli documenti (`AGENTS.md:34`). Da lì in poi la copia del repo è quella che vale.
- **Come si esegue:** ogni tappa ha un subagent nuovo, un worktree e una PR. La regia assegna le tappe, il critico
  rivede, il fixer corregge. Dopo gli 8 controlli `quality` verdi, `scripts/unisci-tappa.sh <n>` unisce la PR.
- **Approvazione:** il capo ha approvato il piano e le decisioni della sez. 0 l'08/12/2026 (quaderno `:23-24`: la
  domanda 2, chi approva i piani in generale, resta aperta).
- **Numerazione:** tappe da S01 a S25, con S10, S14, S15 e S16 divise in parti (30 tappe in tutto). La numerazione
  `T0…T22` di `tmp/piano/piano.md` non vale più.
- **Lavori vecchi:** la vecchia T0 (PR #5) è già in `main`. La vecchia T0b (`data/` nei test) è coperta per il
  server da #6 (bb15bb5). Resta `TOKEN_FILE` (`server.py:139`), che è fisso su `ROOT/data` ed entra in S16a.

## 0. Decisioni del capo (08/12/2026)
Già approvati prima, con licenza e provenienza da annotare:
- le dipendenze dello spec (quaderno `:38-39`): Weave v0.7.1, ccusage, le CLI Codex/Gemini/Copilot,
  `@codemirror/merge`, SortableJS e uPlot;
- il codice GPL, AGPL o senza licenza (quaderno `:43-45`), compreso SearchJob (`C:/Users/volob/Desktop/SearchJob`,
  AGPL-3.0, di cui il capo è titolare).

Risposte del capo alla sera dell'08/12/2026 (AskUserQuestion sul piano):
- il piano unico «Plancia della squadra» è approvato;
- Tree-sitter (dipendenza nuova, SPEC 005 §10) e un bundler esbuild o rollup, solo come strumento di build e mai nel
  runtime (più i pacchetti `@codemirror/*` allineati a `@codemirror/merge` 6.13.0), sono approvati, con licenza e
  provenienza annotate. Servono a S09 (poi S10a) e a S15a (poi S15b);
- l'elenco Uffici della sez. 3 è approvato (il prompt dei bundle è deciso da Carlo: il prompt WEB passa in
  `division_bundle` e i bundle esportati non cambiano). Serve a S23 e S24;
- la riscrittura di `.clinerules/20-frontend-parity.md:19` è approvata: `web_quality.py` e `tests/test_web_quality.py`
  si cancellano in S24;
- **(09/12/2026) Area «Progetti»:** il capo ha approvato lo spec
  `docs/superpowers/specs/2026-12-09-progetti-design.md` con le risposte consigliate. Dipendenze approvate, con licenza
  e provenienza da annotare: il programma `gh` (GitHub CLI, MIT; versione provata 2.98.0, URL e SHA256 si annotano in
  «Programmi esterni» di `THIRD_PARTY_NOTICES.md` da PG10) e `tree-sitter-language-pack` (MIT, `>=1.9,<2`, seconda
  dipendenza Python accanto a Tree-sitter; se S09 la adotta prima, vale quella).
- «Mission Control» è `builderz-labs/mission-control` (MIT, TypeScript,
  https://github.com/builderz-labs/mission-control). S11 lo legge insieme a SearchJob (criterio 20).

## Vincoli per ogni tappa
- **Partenza:** da `main` aggiornato. Si leggono la sezione dello spec indicata, la riga del piano e
  `docs/ottimizzazione/errori.md`. Prima il test, poi il codice (TDD).
- **Moduli autorevoli**, da estendere e mai aggirare: `permissions.py`, `gate.py`, `ledger.py`,
  `vault.py`/`store.py`, `Store`, `WorkflowStore`, `ToolCatalog`, `Governor`, `cost_governor.py`.
- **Niente rete né token nei test:** provider, CLI, Weave, ccusage e cloud sono programmi finti in `tests/fakes/`
  (cartella nuova, la crea S05).
- **Contratti nuovi:**
  - la dataclass va in `ryzhuk_os/contracts/<nome>.py`, lo schema in
    `schemas/contracts/<nome-col-trattino>.schema.json`, i test in `tests/contracts/`;
  - non si aggiungono a `ryzhuk_os/contracts/__init__.py` (137 righe, esporta `Office` a `:51`): si importano dal
    modulo, così quel file non diventa conteso;
  - ogni contratto registrato e ogni rotta `/api/` aggiunta o tolta tocca `.cline/memory/contract-registry.md` e,
    per i contratti, `CONTRACT_MODULES` in `scripts/verify_contract_registry.py:20-46`. Lo controlla il quality
    gate (`quality_gate.py:130-131`).
- **Test di architettura nuovi** in file propri, non in `tests/test_architecture.py`, così i file restano disgiunti:
  `test_architecture_costs.py`, `_offices.py`, `_context.py` e `_data.py`.
- **Riuso:**
  - **C** (copia): `# Adattato da <progetto>/<percorso>` in cima al file e una riga in `THIRD_PARTY_NOTICES.md`
    (licenza, commit).
  - **R** (riscrive l'idea): solo un commento `# Idea da <progetto>/<percorso>`; non tocca `THIRD_PARTY_NOTICES.md`.
  - **V** (vendor): sta in `ryzhuk_os/web/vendor/<nome>/` con `LICENSE` e `PROVENANCE.txt`, più una riga in
    `THIRD_PARTY_NOTICES.md` (spec §10.1, righe 456-457).
  - **P** (ponte) usa `contracts/bridge.py` (S05); **E** è un programma esterno. Entrambi hanno una riga nella
    sezione «Programmi esterni» di `THIRD_PARTY_NOTICES.md`, con versione, URL e SHA256.
- **Dipendenze:** quelle dello spec sono già approvate (sez. 0). Ogni altra dipendenza va nella sez. 0 prima della
  tappa che la usa.
- **File caldi** (li tocca una sola tappa per turno):
  - `ryzhuk_os/server.py`, `ryzhuk_os/web/index.html`, `ryzhuk_os/hub.py`, `ryzhuk_os/providers.py`;
  - `THIRD_PARTY_NOTICES.md`, `scripts/tests_baseline.txt`;
  - `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`;
  - `tests/test_architecture_costs.py`.
- **Parallelo:** al massimo 2 tappe (`max_task: 2`). La RAM libera misurata è tra 0,6 e 1,1 GB.
- **Test:** in locale solo il file che si scrive. La suite completa gira in CI (Ubuntu, Python 3.10–3.13,
  `.github/workflows/tests.yml:11-16`). I rossi che compaiono solo su Windows si provano a mano sul PC del capo
  (criterio 12).

## 1. Ordine e grafo delle dipendenze
Decisione del capo: prima il nucleo e Weave, poi il resto.
- **Il nucleo** viene prima di tutto (costi, Uffici→Squadre, editor su Windows): ogni tappa dopo passa dalla porta
  dei costi o usa i contratti nuovi.
- **Corsia 1 (Weave):** ha la precedenza.
- **Corsia 2 (resto):** usa il secondo posto, solo su file disgiunti.

```
NUCLEO     S01 costi ──► S02 buchi del tetto ────────────────────────────────┐
           S03 Uffici→Squadre                                                │
           S04 native_edit Windows ··► S05 (solo ordine: tests_baseline.txt) │
CORSIA 1   S05 ponte Weave ► S06 ► S07 ► S08 ► S09 ► S10a ► S10b ► S10c (UI) │
CORSIA 2   S11 lettura MC/SearchJob (S12 non la aspetta)                     │
           S03 ► S12 canali+privacy ► S13 eventi ► S14a capo-squadra ► S14b UI+pausa
           S04 ► S15a bundle ► S15b osservatore/proposte (◄ S13)             │
           S02 ► S16a contratto+recinto ► S16b driver+approve ► S17 ccusage+CLI (◄ S05)
           S16b ► S20 ripresa (anche --resume di Claude)                     │
           S16b+S15b ► S21 cloud finto                                       │
           S14b ► S18 modelli ► S19 progetto (◄ S01) ► S22 cruscotto costi ◄─┘
           S23 via UI Uffici ► S24 via backend Uffici
           tutte ► S25 chiusura (prova reale su Windows)
```

- **S04 → S05:** non è una dipendenza di contenuto. Le due tappe toccano entrambe `scripts/tests_baseline.txt`
  (S04 righe 20-29, S05 righe 9-15), quindi vanno in turni diversi. S03 → S04 non c'è più.
- **S11 → S12:** S12 parte anche se il criterio 20 è aperto. Se S11 trova un pezzo utile per i canali, lo
  usa una tappa successiva.

### Turni (2 posti)
| Turno | Posto A | Posto B | Perché sono disgiunte (file caldi in grassetto) |
|---|---|---|---|
| T1 | S01 | S04 | S01: `contracts/costs.py`, `cost_governor.py`, `ledger.py`, `store.py`, **`hub.py`**, `durable_execution.py`, `durable.py`, **registro contratti**. S04: `native_edit.py`, `selfedit.py`, `tests/test_ryzhuk_os.py`, **`tests_baseline.txt`**, **`THIRD_PARTY_NOTICES.md`** |
| T2 | S02 | S03 | S02: **`server.py`**, **`hub.py`**, `mission.py`, `completion.py`, `embeddings.py`, `external_engines.py`, `provider_executor.py`, **`test_architecture_costs.py`**. S03: `contracts/work_order.py`, `contracts/handoff.py`, `collaboration.py`, `governor.py`, `assistant_adapter.py`, `tests/test_collaboration.py`, **registro contratti** |
| T3 | S05 | S11 | S05: **`tests_baseline.txt`**, **`THIRD_PARTY_NOTICES.md`**, **registro contratti**, `store.py` (vicino a `:670`). S11: solo `docs/riuso/` |
| T4 | S06 | S12 | S06: `weave_ibct.py`, `weave_claims.py`. S12: `contracts/channel.py`, `context_builder.py`, `organization.py` (`:157`), **registro contratti** |
| T5 | S07 | S13 | S07: `weave_feed.py`, `weave_assign.py`, `weave_ibct.py`. S13: **`server.py`**, `event_buffer.py`, **registro contratti** |
| T6 | S08 | S14a | S08: `weave_live.py`. S14a: **`server.py`**, `organization.py`, `lead_agent.py`, `agent_orchestrator.py`, `execution_engine.py`, `agent_inbox.py`, `collaboration.py` |
| T7 | S09 | S14b | S09: `weave_fusion.py`. S14b: **`server.py`**, **`index.html`**, **registro contratti** |
| T8 | S10a | S15a | S10a: `weave_fusion.py`, `weave_fusion_intent.py`. S15a: `web/vendor/codemirror/`, **`THIRD_PARTY_NOTICES.md`** |
| T9 | S10b | S16a | S10b: `weave_gateway.py`, `weave_api.py`, `scripts/banco_weave.py`, `docs/benchmark/weave.md` (niente `server.py`). S16a: **`providers.py`**, **`server.py`**, `external_engines.py`, `worktree.py`, `agent_workspace.py`, **`test_architecture_costs.py`**, **registro contratti** |
| T10 | S16b | S15b | S16b: **`providers.py`**, `external_agent_driver.py`, `mcp_server.py`, `gate.py`, `ledger.py`, **`THIRD_PARTY_NOTICES.md`**. S15b: `native_edit.py`, `worktree_observer.py`, **`server.py`**, **`index.html`**, **registro contratti** |
| T11 | S10c | S21 | S10c: **`server.py`**, **`index.html`**, **registro contratti**. S21: `cloud_executor.py`, `cloud_bridge.py`, **`test_architecture_costs.py`** |
| T12 | S17 | S20 | S17: `ccusage_bridge.py`, `external_agent_driver.py`, `store.py` (vicino a `:670`), **`THIRD_PARTY_NOTICES.md`**, **`test_architecture_costs.py`**. S20: `long_running_runtime.py`, `recovery_controller.py`, `durable_execution.py`, `governed_runtime.py`, `no_progress_guard.py`, `transition_awareness.py`, **`tests_baseline.txt`** |
| T13 | S18 | — | **`server.py`**, **`providers.py`**, **`index.html`**, **`THIRD_PARTY_NOTICES.md`**, **registro contratti** |
| T14 | S19 | — | **`server.py`**, **`index.html`**, **`THIRD_PARTY_NOTICES.md`**, **registro contratti** |
| T15 | S22 | — | **`index.html`**, **`THIRD_PARTY_NOTICES.md`** |
| T16 | S23 | — | **`index.html`**, `tests/test_guscio_browser.py` |
| T17 | S24 | — | **`server.py`**, `dashboard.py`, `offices.py`, **registro contratti**, file cancellati |
| T18 | S25 | — | documenti e prova reale |

- «Registro contratti» vuol dire sia `.cline/memory/contract-registry.md` sia `scripts/verify_contract_registry.py`.
- I turni da T13 a T18 vanno in serie perché ogni tappa tocca `index.html` o `server.py`.
- S08 e S09 potrebbero stare nello stesso turno: `weave_live.py` e `weave_fusion.py` sono file separati e il
  cablaggio è in S10b. Questo si fa solo se la corsia 2 è ferma.

## 2. Tabella delle tappe
- **Riuso:** modo (C, R, P, V, E), progetto@commit, percorso, licenza. «(noto)» = licenza non riletta oggi (sez. 7).
- **Prova:** il comando che la tappa aggiunge e che deve uscire verde.

### Nucleo
| Id | Obiettivo | File toccati | Riuso | Criteri §13 e prova | Modello | Rischio |
|---|---|---|---|---|---|---|
| S01 | Porta unica dei costi: `Reservation`/`Settlement`, `cost_governor.guard`/`settle`, tetto mensile `governor.monthly_cap_eur`=10 e cambio `governor.usd_per_eur` (avviso se più vecchio di 30 giorni), voce costo in `ledger.py`, spesa del mese letta dal ledger. `guard` è chiamata **dentro** `hub._governor_check` (`hub.py:533`); i chiamanti `:618` e `:1493` restano intatti. `acknowledge_unconfirmed` (`durable_execution.py:212`, `durable.py:502`) scrive nel ledger. Privacy, riga 1: `guard` e `settle` non registrano mai la chiave | `contracts/costs.py` (estende `CostLedgerEntry` `:72`), `cost_governor.py` (`estimate` `:19,63`), `ledger.py`, `store.py:1047-1059`, `hub.py:522-565`, `durable_execution.py`, `durable.py` (solo `:502`), `schemas/contracts/cost-reservation.schema.json` (nuovo), `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py` (`CONTRACT_MODULES`), `tests/contracts/test_costs.py`, `tests/test_cost_governor.py`, `tests/test_privacy_sentinel.py` (nuovo) | R litellm@670d582 `model_max_budget_limiter.py` (NOASSERTION); R pydantic-ai@3fe2194 `usage.py` (MIT, evita il bug `:194-198`) | 1 (costi), 4, 4b (override), 2 (riga 1, log e ledger): `python -m pytest tests/contracts/test_costs.py tests/test_cost_governor.py tests/test_privacy_sentinel.py -q`. Casi: riserva oltre il tetto negata **prima** della chiamata; `settle` senza riserva rifiutato; override `ask` resta `ask`; chiave sentinella assente da log e ledger | Opus | Alto: porta dei costi e `hub.py` |
| S02 | Chiude i buchi del tetto. I 5 di `critica.md`: `server.py:4402` playground, `server.py:6280` (`/api/offices/generate`), `mission.py:688` (`_summarize_log`), `completion.py:104` (FIM), `embeddings.py:119`. Poi: ritentativi (`hub.py:955-958`); riserva (`hub.py:1049`: Ollama con riserva a pagamento → `ask`); budget dopo l'esecuzione (`external_engines.py:107-108` → riserva prima). **Aperti da S01 (3):** (1) `settle` chiamata dall'hub, e `add_message` smette di scrivere un secondo costo per la stessa risposta; (2) costo parziale dei job falliti (`_fail` fa `release` e la spesa già pagata sparisce); (3) limite dichiarato: un proxy locale `custom` verso un servizio a pagamento conta zero. `provider_executor.py` (`urlopen` `:176`, Anthropic `:225`) **resta** perché ha importatori (`scripts/weave_real_provider_smoke.py`, `tests/test_provider_executor.py`, `tests/test_anthropic_provider_auth.py`) e passa da `guard`. La riga `tests_baseline.txt:18` non si tocca | i file elencati, `tests/test_architecture_costs.py` (nuovo), test dei singoli moduli | nessuno | 3, 4b: `python -m pytest tests/test_architecture_costs.py tests/test_cost_governor.py -q`. AST: `providers.run`, `httpx.post`, `httpx.Client` (`providers.py:302`, `assistant_proxy.py:337`, `safe_http.py:75,91`) e `urlopen` verso provider a pagamento solo in moduli che chiamano `guard` (elenco chiuso nel test). `hub.py:1049` → `ask`. Playground, `_summarize_log` e FIM sommati nella spesa del mese | Opus | Medio: `/api/offices/generate` si governa qui e si cancella solo in S24 |
| S03 | Uffici→Squadre nei contratti, in modo compatibile. L'enum `Office` tiene tutti i valori e `WorkOrder` li accetta ancora (nessuna migrazione dati). Molti test costruiscono ordini con `Office.WEB`: `tests/contracts/test_contract_store.py:23`, `tests/contracts/test_work_order.py:21`, `tests/test_collaboration.py:94,113`, `tests/test_control_center.py:24`, `tests/test_development_workflow.py:22`, `tests/test_durable.py:161`, `tests/test_governor.py:113`. Solo i percorsi che creano ordini nuovi scrivono `DIRECTION`. `profile_for` (`offices.py:420`) **non cambia** in S03: la mappatura su DIRECTION va in S24, insieme alla cancellazione dei profili (sez. 3). La regola Handoff «cambia ruolo o agente» sostituisce `handoff.py:53-54`, e lo stesso vale per `collaboration.py:113-114`. `governor.py:199` passa al default `Office.DIRECTION`. `create_task` (`assistant_adapter.py:527`) e `schemas/action_plan.schema.json:11-12` leggono i vecchi valori e scrivono `direction`. Nuovo contratto `Squad`/`SquadMember` (id = stanza, `organization.py:8`) | `contracts/work_order.py:12-17`, `contracts/handoff.py`, `collaboration.py`, `governor.py`, `assistant_adapter.py`, `schemas/action_plan.schema.json`, `tests/test_collaboration.py`, `schemas/contracts/handoff.schema.json` (**nuovo**: oggi `schemas/contracts/` ha 7 schemi), `contracts/squad.py` (nuovo), `schemas/contracts/squad.schema.json` (nuovo), `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`, `tests/contracts/test_squad.py`, `tests/contracts/test_handoff.py`, `tests/test_architecture_offices.py` | P/C PR #1 chiusa, branch `origin/integrazione-ricerca-fase-1`: rotte `/api/operating/handoffs*`, `_accept_chat_submission` in `server.py`, pannello consegne in `index.html` (da adattare alla plancia nuova) | 1 (squad, handoff), 10: `python -m pytest tests/contracts/test_squad.py tests/contracts/test_handoff.py tests/test_architecture_offices.py -q`. Casi: squadra senza capo rifiutata; riga vecchia `web→design` leggibile; nessun `Office` nuovo fuori da `DIRECTION` | Opus | Medio: la regola Handoff nuova cambia i test che si aspettano il rifiuto di due uffici uguali (`tests/contracts/test_handoff.py:16-17,41`, `tests/test_collaboration.py`); si aggiornano, non si cancellano. I test con `Office.WEB` restano verdi perché l'enum e `profile_for` non cambiano |
| S04 | `native_edit` e `selfedit` verdi su Windows. Prima la causa dell'errore «il file è cambiato» (debug sistematico), poi la correzione con gli editblock di Aider. Si tolgono le 10 righe `windows` di `scripts/tests_baseline.txt:20-29`: TestSelfEdit `:20-23`, collisioni `:24-28`, rotte `:29` | `native_edit.py` (`_lock` `:184`), `selfedit.py`, `tests/test_ryzhuk_os.py` (classe `TestSelfEdit`), `tests/test_native_edit.py`, `tests/test_native_edit_routes.py`, `tests/test_selfedit_native_collision.py`, `scripts/tests_baseline.txt`, `THIRD_PARTY_NOTICES.md` | C aider@5dc9490 `aider/coders/editblock_coder.py` (Apache-2.0; bug evitati `:134,190,243,602`) | 12 (prerequisito): sul PC del capo `python -m pytest "tests/test_ryzhuk_os.py::TestSelfEdit" tests/test_selfedit_native_collision.py tests/test_native_edit_routes.py tests/test_native_edit.py -q` verde; in CI nessuna riga `windows` per questi test | Sonnet | Alto: causa non indagata; la CI gira solo su Ubuntu, la prova si fa a mano su Windows |

### Corsia 1 — Weave (SPEC 002/003/005 complete, quaderno `:15-17`)
SPEC:
- SPEC 002: `docs/specs/synapse-weave/specs/RYZHUK_WEAVE_SPEC_002.md`;
- SPEC 003: `docs/specs/synapse-weave/specs/RYZHUK_WEAVE_SPEC_003_LIVE_WORKSPACE.md`;
- SPEC 005: `docs/specs/synapse-weave/specs/RYZHUK_WEAVE_SPEC_005_SEMANTIC_FUSION.md`.

Ogni sezione ha una tappa e un file di test nella tabella «Sezione SPEC → tappa» qui sotto.

| Id | Obiettivo | File toccati | Riuso | Prova | Modello | Rischio |
|---|---|---|---|---|---|---|
| S05 | Contratto comune dei ponti, ponte Weave v0.7.1 e voce Weave in `ToolCatalog` con il suo permesso: `ToolCatalog.register` (`tool_catalog.py:348`) sull'istanza di `store.py:670`. Risolve o spiega i 7 rossi `windows` di `test_weave_gateway.py` (`tests_baseline.txt:9-15`) | `contracts/bridge.py`, `schemas/contracts/bridge-message.schema.json` (nuovo), `tests/contracts/test_bridge.py`, `tests/fakes/__init__.py`, `tests/fakes/fake_weave.py`, `weave_bridge.py` (nuovo), `store.py` (vicino a `:670`), `weave_gateway.py` (`merge_disjoint` `:77` resta come riserva), `tests/test_weave_gateway.py`, `scripts/tests_baseline.txt`, `THIRD_PARTY_NOTICES.md`, `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py` | P Ataraxy-Labs/weave v0.7.1 `weave-cli-x86_64-pc-windows-msvc.zip` (Apache-2.0; README: MIT OR Apache-2.0) | 1 (bridge), 7, 13: `python -m pytest tests/contracts/test_bridge.py tests/test_weave_gateway.py -q`. Casi: richiesta, risposta, timeout ed errore col programma finto; la voce `weave` di `ToolCatalog` esiste ed è negata senza permesso; riga in «Programmi esterni» con versione, URL e SHA256 | Opus | Medio: binario solo per Windows x64 |
| S06 | SPEC 002: obiettivi e confini (§1–2), IBCT (§4), claim semantici con scadenza (§6), dimostratore (§17) | `weave_ibct.py`, `weave_claims.py` (nuovi), test | R weave `crates/weave-cli/src/land.rs`, `commands/claim.rs` (Apache-2.0); R prototipo nostro `docs/specs/synapse-weave/examples/weave_prototype_v0.1.py` | `python -m pytest tests/test_weave_ibct.py tests/test_weave_claims.py -q` | Sonnet | Medio: SPEC lunga (400 righe) |
| S07 | SPEC 002: stesso file, casi A, D ed E (§5.1, §5.4, §5.5), feed causale (§7), assegnazione (§9), crash e atomicità (§11), protezioni (§12), test di accettazione (§16) | `weave_feed.py`, `weave_assign.py` (nuovi), `weave_ibct.py`, test | R weave `v2/classify.rs` (classi NO_OVERLAP/SYMBOL_OVERLAP) | `python -m pytest tests/test_weave_same_file.py tests/test_weave_feed.py tests/test_weave_assign.py tests/test_weave_crash.py tests/test_weave_acceptance.py -q` | Sonnet | Medio |
| S08 | Tutta la SPEC 003 tranne §8: oggetti (§1), composizione (§2), consistenza (§3), protocollo di scrittura (§4), stesso file (§5), transazione e crash (§6), lease e fencing (§7), protezioni (§9), test (§10). Rispetta i non-obiettivi (§11) | `weave_live.py` (nuovo), test | R weave `crates/weave-crdt/src/{anchor,identity}.rs`; R amaar-mc/wit `src/cli/commands/lock.ts` (licenza da verificare) | `python -m pytest tests/test_weave_live.py tests/test_weave_live_crash.py -q` | Sonnet | Alto: non è verificato che Weave copra la SPEC 003 (sez. 7) |
| S09 | SPEC 005: livelli 1–2 (§1), classificazione (§2), pipeline (§3), linguaggi (§10: `ast` per Python, binario Weave per gli altri; Tree-sitter, approvato dal capo, per gli altri linguaggi), criteri §11 dei livelli 1–2 | `weave_fusion.py` (nuovo), test | R weave `crates/weave-core/src/merge.rs`, `v2/*.rs` | `python -m pytest tests/test_weave_fusion.py -q` | Sonnet | Alto: Tree-sitter è una dipendenza nuova |
| S10a | SPEC 005: livelli 3–5 (§1), intent-bound (§4), esempio completo come test (§5), strategie (§6), gate di fusione (§7), invalidazioni (§8), «illusioni di correttezza» (§9: nessun VERIFIED senza test), criteri §11 dei livelli 3–5. Poi SPEC 002 §5.2–5.3 (stessa funzione, compatibile e incompatibile) | `weave_fusion.py`, `weave_fusion_intent.py` (nuovo), test | come S09 | `python -m pytest tests/test_weave_fusion_intent.py tests/test_weave_fusion.py -q` | Sonnet | Alto: livelli 4–5 mai provati. Vincolo: confronto dei percorsi dichiarati senza casefold prima di applicare i candidati (revisione #33, 10/12/2026) |
| S10b | Cablaggio e API: architettura e componenti (SPEC 002 §3), flusso completo (002 §8), protocollo e API locali (002 §10), API v1 (003 §8). `weave_*` in `WeaveGateway` (`weave_gateway.py:147`). Banco finale contro worktree + git, con metriche (002 §14) e domande da misurare (003 §12). Niente `server.py` | `weave_gateway.py`, `weave_api.py` (nuovo), `scripts/banco_weave.py` (nuovo), `docs/benchmark/weave.md`, test | come S09 | `python -m pytest tests/test_weave_api.py tests/test_weave_gateway.py -q` e `python scripts/banco_weave.py` → `docs/benchmark/weave.md` (dove Weave vince e dove no: il valore si misura, quaderno `:17`) | Sonnet | Medio |
| S10c | Pannello unico di Weave nella plancia (SPEC 002 §13), con rotte in `server.py` e righe nel registro contratti | `server.py`, `index.html`, `.cline/memory/contract-registry.md`, `tests/test_weave_ui.py` (nuovo) | nessuno | `python -m pytest tests/test_weave_ui.py -q` | Sonnet | Medio: file caldi |

#### Sezione SPEC → tappa → test
| SPEC | Sezione | Tappa | File di test |
|---|---|---|---|
| 002 | §1 obiettivi, §2 confini | S06 | `test_weave_ibct.py` |
| 002 | §3 architettura | S10b | `test_weave_api.py` |
| 002 | §4 IBCT | S06 | `test_weave_ibct.py` |
| 002 | §5.1, §5.4, §5.5 stesso file | S07 | `test_weave_same_file.py` |
| 002 | §5.2, §5.3 stessa funzione | S10a | `test_weave_fusion_intent.py` |
| 002 | §6 claim | S06 | `test_weave_claims.py` |
| 002 | §7 feed causale | S07 | `test_weave_feed.py` |
| 002 | §8 flusso completo | S10b | `test_weave_api.py` (dalla richiesta alla funzione) |
| 002 | §9 assegnazione | S07 | `test_weave_assign.py` |
| 002 | §10 protocollo e API | S10b | `test_weave_api.py` |
| 002 | §11 crash, §12 protezioni | S07 | `test_weave_crash.py` |
| 002 | §13 UI | S10c | `test_weave_ui.py` |
| 002 | §14 metriche | S10b | banco `docs/benchmark/weave.md` |
| 002 | §16 test di accettazione | S07 | `test_weave_acceptance.py` |
| 002 | §17 dimostratore | S06 | riuso R (prototipo) |
| 003 | §1–7, §9, §10 | S08 | `test_weave_live.py`, `test_weave_live_crash.py` (§6) |
| 003 | §8 API v1 | S10b | `test_weave_api.py` |
| 003 | §11 non-obiettivi | S08 | vincolo: cosa non si costruisce |
| 003 | §12 domande da misurare | S10b | banco |
| 005 | §1 livelli 1–2, §2, §3, §10 | S09 | `test_weave_fusion.py` |
| 005 | §1 livelli 3–5, §4–9 | S10a | `test_weave_fusion_intent.py` |
| 005 | §11 criteri | S09 (livelli 1–2), S10a (3–5) | come sopra |
| — | Non requisiti: 002 §0 (sintesi), §15 (roadmap), §18 (tecnologie da studiare), §19 (decisione); 003 §0 (obiettivo); 005 §0 (problema), §12 (componenti da studiare, usati come riuso) | — | — |

### Corsia 2 — il resto
| Id | Obiettivo | File toccati | Riuso | Criteri §13 e prova | Modello | Rischio |
|---|---|---|---|---|---|---|
| S11 | Lettura di Mission Control e SearchJob. Per ogni modulo: modo C/R/P/E con file:riga del repo sorgente, oppure «nessun pezzo utile» col motivo. SearchJob: `C:/Users/volob/Desktop/SearchJob` (AGPL-3.0, ammessa, quaderno `:43`). Mission Control: https://github.com/builderz-labs/mission-control (MIT) (confermato dal capo, sez. 0) | `docs/riuso/H-mission-control.md`, `docs/riuso/I-searchjob.md`, `scripts/verifica_riuso.py` (nuovo) (PR di soli documenti più lo script) | è la tappa di riuso | 20: `python scripts/verifica_riuso.py docs/riuso/H-mission-control.md docs/riuso/I-searchjob.md`. Lo script fallisce se una riga non ha file:riga o se una riga C non ha la licenza | Sonnet | Medio: repo esterno da leggere |
| S12 | Canali e privacy: `Channel`, `BoardPost`, `visible_to`. Un solo filtro in `context_builder.build_context` (`context_builder.py:94`) e negli incarichi (`organization.py:157`). Riga 4 della tabella privacy | `contracts/channel.py`, `schemas/contracts/board-post.schema.json` (nuovo), `context_builder.py`, `organization.py`, `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`, `tests/contracts/test_channel.py`, `tests/test_architecture_context.py` | R camel@c52c11c `task_channel.py` (Apache-2.0); R mcp_agent_mail@564ec94 (NOASSERTION) | 1 (channel), 2: `python -m pytest tests/contracts/test_channel.py tests/test_architecture_context.py -q`. Casi: tabella di visibilità con i due canali privati; chiave sentinella mai nel contesto; nessun altro modulo costruisce prompt da `BoardPost` | Opus | Alto: privacy |
| S13 | Eventi della squadra: `squad-event.schema.json` (`oneOf` per `kind`: `squad.chat`, `squad.board`, `squad.agentMessage`, `squad.agentStatus`, `squad.turnCost`, `edit.live`, `edit.proposal`, `gate.ask`, `squad.checkpoint`), pubblicati da `publish` (`server.py:236`). Riga 1 della tabella privacy, parte SSE | `schemas/contracts/squad-event.schema.json` (nuovo), `server.py`, `event_buffer.py`, `.cline/memory/contract-registry.md`, `tests/contracts/test_squad_events.py` | nessuno | 8, 2: `python -m pytest tests/contracts/test_squad_events.py -q`. Casi: ogni `kind` pubblicato è valido per lo schema; la chiave sentinella non compare negli eventi emessi durante una chiamata finta | Opus | Basso |
| S14a | Capo-squadra, backend: `LEAD_SYSTEM` (`organization.py:12`) riformula; `room_chat` (`organization.py:105`) aspetta «Approva piano». Un solo `LeadAgent`: `lead_agent.py:30`, `agent_orchestrator.py:351` e l'uso in `execution_engine.py:8,66`. Si collegano le istanze esistenti e non se ne creano di nuove (spec §1): `GOVERNED_RUNTIME.bus` (`server.py:493`), `SERVICE.inbox` (`cognitive_service.py:69`, `OwnerInbox` `:27`) e `AgentInbox` (`agent_inbox.py:18`). Ogni Handoff va in copia al capo-squadra (spec riga 147) | `organization.py`, `lead_agent.py`, `agent_orchestrator.py`, `execution_engine.py`, `agent_inbox.py`, `collaboration.py`, `server.py`, `tests/test_room_chat.py` (nuovo) | R camel `task_channel.py` | 19: `python -m pytest tests/test_room_chat.py -q`. Casi: `room_chat` non delega senza l'ok (provider finto); un solo bus e una sola inbox; Handoff visibile al capo-squadra | Sonnet | Medio: file caldi, unione di due classi |
| S14b | Capo-squadra, interfaccia: una chat, conversazioni tra agenti in sola lettura, bacheche. Pulsante pausa [‖] globale e per agente (spec righe 100-105) su `Gate.paused` (`gate.py:76`) e `LeadAgent.pause_agent` (`lead_agent.py:154`) | `server.py`, `index.html`, `.cline/memory/contract-registry.md`, `tests/test_squad_ui.py` (nuovo), `tests/test_guscio_browser.py` | R disler swimlane (nessuna licenza: solo l'idea) | 19 (interfaccia): `python -m pytest tests/test_squad_ui.py -q`. Casi: con la pausa globale `Gate.may_start` (`gate.py:94`) nega; la pausa di un agente lo ferma e gli altri continuano | Sonnet | Medio: file caldi |
| S15a | Vendor `@codemirror/merge` 6.13.0: si rigenera `web/vendor/codemirror/cm6.bundle.js` con il bundler (approvato, sez. 0), scrivendo ricetta e versioni in `PROVENANCE.txt` | `web/vendor/codemirror/cm6.bundle.js`, `web/vendor/codemirror/LICENSE` (nuovo), `web/vendor/codemirror/PROVENANCE.txt` (nuovo), `THIRD_PARTY_NOTICES.md`, `tests/test_vendor_codemirror.py` (nuovo) | V @codemirror/merge 6.13.0 (MIT) | 13: `python -m pytest tests/test_vendor_codemirror.py -q`. Casi: il bundle espone la vista di fusione; ci sono `LICENSE` e `PROVENANCE.txt`; c'è la riga in `THIRD_PARTY_NOTICES.md` | Sonnet | Medio: il bundle non ha una ricetta oggi |
| S15b | Editor live e proposte: `edit.live` da due fonti (hook di `NativeEditor` a `native_edit.py:62` e osservatore del worktree a 300 ms, solo stdlib); lease sui file sopra `_lock` (`:184`); pannello delle proposte con propose, apply e rollback | `native_edit.py`, `worktree_observer.py` (nuovo), `server.py`, `index.html`, `.cline/memory/contract-registry.md`, `tests/test_worktree_observer.py`, `tests/test_proposals.py` (nuovi) | R vibe-kanban@09576b3 `diff_stream` (Apache-2.0); R agent-inbox@f1616f3 4 azioni (MIT) | 15 (proposte), 16: `python -m pytest tests/test_worktree_observer.py tests/test_proposals.py -q`. Casi: hash del checkout uguale prima e dopo propose, apply e rollback; `edit.live` da tutte e due le fonti entro 1 s (orologio finto) | Sonnet | Medio |
| S16a | Agenti esterni, contratto e recinto. `ExternalAgentRun` con l'elenco delle esclusioni; `EngineKind` (`external_engines.py:15-20`) aggiunge `claude-code`, `codex`, `gemini-cli` e `copilot-cli`. In `providers.py` l'ambiente diventa esplicito e minimo (oggi `Popen` a `:954` eredita tutto) e il prompt passa su stdin, non nella riga di comando (`:941`). La CLI vede solo il suo worktree (`worktree.py`, `agent_workspace.py`), senza `.env`, `data/` e vault. `TOKEN_FILE` (`server.py:139`) segue la cartella dati dell'istanza. Nuove regole AST: `subprocess` con `claude`, `codex`, `gemini` o `copilot` solo nel driver; nessun test apre `data/` del repo. Righe 2, 3 e 5 della tabella privacy | `contracts/external_agent.py`, `schemas/contracts/external-agent-run.schema.json` (nuovo), `external_engines.py`, `providers.py`, `worktree.py`, `agent_workspace.py`, `server.py`, `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`, `tests/contracts/test_external_agent.py`, `tests/test_external_agent_env.py`, `tests/test_external_agent_worktree.py`, `tests/test_architecture_data.py`, `tests/test_architecture_costs.py` (nuovi) | nessuno | 1 (external_agent), 2, 3, 5: `python -m pytest tests/contracts/test_external_agent.py tests/test_external_agent_env.py tests/test_external_agent_worktree.py tests/test_architecture_data.py tests/test_architecture_costs.py -q`. Casi: argv senza chiavi né prompt; `environ` con la sola variabile attesa; worktree senza `.env`, `data/x.db`, `vault/k`; `subscription`+`anthropic`+altra CLI rifiutato | Opus | Alto: sicurezza e segreti |
| S16b | Agenti esterni, driver. `external_agent_driver.py` (nuovo) prende il posto di `providers._terminal` (`providers.py:915`): la chiamata in `run` (`providers.py:1163`) passa al driver. Driver Claude Code: `claude -p`, stream-json letto come a `providers.py:1019`, `--permission-prompt-tool mcp__ryzhuk__approve`, `--max-budget-usd` con chiave API, parametro `resume`. Strumento `approve` in `mcp_server.py` → `Gate.check`/`Gate.ask`. `Gate.check` (`gate.py:110`) e `Gate.answer` (`gate.py:173`) scrivono la decisione nel ledger. La CLI viene uccisa a riserva esaurita | `external_agent_driver.py`, `providers.py`, `mcp_server.py`, `gate.py`, `ledger.py`, `tests/fakes/fake_claude.py`, `THIRD_PARTY_NOTICES.md`, `tests/test_external_agent_driver.py`, `tests/test_gate_ledger.py` (nuovi) | C claude-agent-sdk-python@57b4e4b `message_parser.py` e una parte di `subprocess_cli.py` (MIT; bug evitati: `subprocess_cli.py:42,60-72`, `message_parser.py:400`) | 4, 6, 15 (CLI): `python -m pytest tests/test_external_agent_driver.py tests/test_gate_ledger.py -q`. Casi: il finto chiama `approve` e la decisione è nel ledger; il finto viene ucciso al tetto; con la CLI finta che scrive nel worktree, l'hash del checkout non cambia prima dell'ok | Opus | Alto: sicurezza; `_terminal` ha già dei chiamanti |
| S17 | Contatori delle CLI: ponte ccusage, con voce in `ToolCatalog` e il suo permesso (`tool_catalog.py:348`, istanza `store.py:670`). Regola del contatore per Codex, Gemini CLI e Copilot CLI: `api_key` solo con un contatore in tempo reale, altrimenti CLI bloccata oppure `ask` con addebito pessimistico | `ccusage_bridge.py` (nuovo), `external_agent_driver.py`, `store.py` (vicino a `:670`), `tests/fakes/fake_ccusage.py`, `tests/fakes/fake_codex.py`, `tests/test_architecture_costs.py`, `THIRD_PARTY_NOTICES.md`, `tests/test_ccusage_bridge.py` (nuovo) | P ccusage 20.1.2 `@ccusage/ccusage-win32-x64` (MIT); E Codex CLI (Apache-2.0 (noto)), Gemini CLI (Apache-2.0 (noto)), Copilot CLI (proprietaria (noto)) | 4, 7, 13, 3: `python -m pytest tests/test_ccusage_bridge.py tests/test_architecture_costs.py -q`. Casi: una CLI senza contatore in `api_key` è bloccata; ponte ccusage col finto (richiesta, risposta, timeout, errore); voce `ccusage` in `ToolCatalog` | Opus | Alto: contatori e modalità headless di Gemini non verificati (sez. 7) |
| S18 | Modelli dalla plancia senza il pannello Uffici: `POST /api/offices/staff` (`server.py:6598`) con alias `/api/squads/roles`; `/api/offices` (`server.py:6256`) in sola lettura; `CATALOG` (`providers.py:59`) aggiornato coi prezzi | `server.py`, `providers.py`, `index.html`, `cost_model_router.py`, `THIRD_PARTY_NOTICES.md`, `.cline/memory/contract-registry.md`, `tests/test_squad_roles.py` (nuovo) | C genai-prices@843c444 `data.json` (MIT); R litellm `bandit.py` (idea) | 14: `python -m pytest tests/test_squad_roles.py -q`. Casi: dopo `POST /api/offices/staff` il turno successivo usa il modello nuovo; l'alias risponde uguale; `CATALOG` ha i prezzi con la data | Sonnet | Medio: prezzi DeepSeek non riverificati |
| S19 | Progetto dall'inizio alla fine (§6bis): `ProjectPhase`, `payload["phase"]` e `payload["project_id"]` nel `WorkflowStore` (`durable.py:307`, stati `TRANSITIONS` `:92`). Tre ok (idea, spec, prodotto) legati all'hash con `OwnerInbox.act` (`owner_inbox.py:48`); un fallimento porta a `failed` o `rolled_back`. Linea del tempo nella plancia | `contracts/project.py`, `schemas/contracts/project-phase.schema.json` (nuovo), `durable.py`, `owner_inbox.py`, `server.py`, `index.html`, `THIRD_PARTY_NOTICES.md`, `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`, `tests/contracts/test_project.py` | C agent-governance-toolkit@2a3d252 `approval_protocol/digest.py`, `binding.py` (MIT) | 1 (project), 17: `python -m pytest tests/contracts/test_project.py -q`. Casi: da `draft` a `closed`; ogni ok mancante blocca; un ok con hash vecchio è rifiutato | Opus | Medio: gate e approvazioni |
| S20 | Ripresa senza rifare chiamate a pagamento. Checkpoint (`long_running_runtime.py`) e ripresa (`recovery_controller.py:42`) leggono il ledger. Residui della PR #5: `_chain_spend` (`governed_runtime.py:299,367`) passa dal ledger. Spec §8: `no_progress_guard` (`no_progress_guard.py:17,24`) e `transition_awareness.py` sul percorso di ripresa; per Claude Code, `--resume` con l'id letto da `session_log_reader.py`, passato al parametro `resume` del driver di S16b, senza modificare il driver. Se tornano verdi, si tolgono le righe `tests_baseline.txt:16-17` | `long_running_runtime.py`, `recovery_controller.py`, `durable_execution.py`, `governed_runtime.py`, `no_progress_guard.py`, `transition_awareness.py`, `scripts/tests_baseline.txt`, `tests/test_resume_no_repeat.py` (nuovo) | R dbos@060bc7c `_recovery.py` (MIT); R langgraph@92eb24c `interrupt.py` (MIT) | 9: `python -m pytest tests/test_resume_no_repeat.py tests/test_recovery_controller.py -q`. Casi: con `WorkflowStore` e un provider finto che conta le chiamate, il conteggio non sale dopo la ripresa; due passi senza progresso fermano l'agente; la CLI finta riceve `--resume` | Opus | Medio |
| S21 | Cloud con esecutore finto: `environment: "cloud"` dietro `ExternalAgentRun`, spento di default (`CloudBridgeConfig.enabled`, `cloud_bridge.py:31`). Avvio da `gate.may_start`, costo da `guard`/`settle`, solo proposte. Il test AST copre **tutto** il modulo `cloud_bridge.py`, con eccezioni esplicite (`urlopen` a `:152`, `VaultCloudStore`, e a `:192`, ciascuna col motivo) | `cloud_executor.py` (nuovo), `cloud_bridge.py`, `tests/fakes/fake_cloud.py`, `tests/test_architecture_costs.py`, `tests/test_cloud_executor.py` (nuovo) | nessuno | 18, 15 (cloud), 3: `python -m pytest tests/test_cloud_executor.py tests/test_architecture_costs.py -q`. Casi: esecutore finto spento di default; costo nel ledger; hash del checkout invariato | Opus | Basso. La parte vera è «cloud-2» (sez. 4) |
| S22 | Cruscotto dei costi: barra della spesa del mese, grafico, previsione e avvisi | `index.html`, `web/vendor/uplot/`, `web/vendor/sortable/` (ognuno con `LICENSE` e `PROVENANCE.txt`), `cost_alerts.py` (nuovo), `THIRD_PARTY_NOTICES.md`, `tests/test_cost_alerts.py` (nuovo) | V uPlot@16c5066 (MIT); V SortableJS@48b626b (MIT); C Claude-Code-Usage-Monitor@c59a83b `calculations.py`, `p90_calculator.py` (MIT) | 13, 12 (barra, provata in S25): `python -m pytest tests/test_cost_alerts.py -q` | Sonnet | Basso |
| S23 | Cancellazione Uffici, interfaccia (sez. 3, parte UI), | vedi sez. 3 | nessuno | 10, 14: `python -m pytest tests/test_guscio_browser.py -q` (prova riscritta in P1, 09/12/2026: `onboarding.py` e `tests/test_onboarding.py` sono stati cancellati dalla potatura); la plancia funziona senza pannello Uffici | Sonnet | Medio: test del browser |
| S24 | Cancellazione Uffici, backend e documenti (sez. 3); `company_blueprint`, `web_quality`, `release` e `onboarding` sono già stati cancellati in P1. Mappatura di `profile_for` su DIRECTION e test di «Effetto sui profili» | vedi sez. 3 | nessuno | 10: il `git grep` di sez. 3 «Prova di S24» è vuoto; i test di sez. 3 «Effetto sui profili» sono verdi; `python scripts/verify_contract_registry.py` verde; suite completa in CI; riscrivere `.clinerules/20-frontend-parity.md:19` senza `test_web_quality.py` (cancellato in P1) | Sonnet | Medio: importatori nascosti |
| S25 | Chiusura: prova reale sul PC del capo, documenti aggiornati, errori riuniti, script di confronto per il riuso | `docs/roadmap.md`, `docs/architettura.md`, `docs/STATO-SVILUPPO.md`, `docs/ottimizzazione/`, `scripts/verifica_provenienza.py` (nuovo) | — | 11, 12, 13: `scripts/attendi-ci.sh` con 8 controlli `quality` verdi su `main`; `python scripts/verifica_provenienza.py` (ogni `# Adattato da` e ogni vendor ha la sua riga in `THIRD_PARTY_NOTICES.md`); prova reale (chat col capo-squadra, bacheca privata, proposta accettata e annullata, barra dei costi, pausa) con l'esito scritto nella PR | Sonnet | Medio: tempo del capo |

### Criterio §13 → tappe
La tappa in grassetto chiude il criterio.

| # | Criterio (breve) | Tappe | Prova finale |
|---|---|---|---|
| 1 | I contratti nuovi rifiutano i casi della sez. 9 | S01 (costi), S03 (squad, handoff), S05 (bridge), S12 (channel), S16a (external_agent), **S19** (project) | `python -m pytest tests/contracts/ -q` |
| 2 | Privacy: tabella «dato → percorsi» (sez. 2bis) | S01 (log, ledger), S13 (SSE), S16a (argv, environ, worktree, `data/`), **S12** (contesto) | i test della sez. 2bis |
| 3 | Porta unica dei costi | **S02** (`providers.run`, `httpx.post`, `httpx.Client`, `urlopen`), S16a (`subprocess`), S17, S21 (`cloud_bridge.py` intero) | `python -m pytest tests/test_architecture_costs.py -q` |
| 4 | Tetto di 10 €/mese controllato prima della chiamata; un agente esterno si ferma | S01, S16b (ucciso al tetto), **S17** (CLI senza contatore) | test con provider e CLI finti |
| 4b | Riserva a pagamento di un agente locale → `ask`; spese ritrovate; override | S01 (override), **S02** | `tests/test_cost_governor.py` |
| 5 | Claude in abbonamento solo da Claude Code | **S16a** | `tests/contracts/test_external_agent.py` |
| 6 | Le approvazioni di Claude Code passano da `Gate` | **S16b** | `tests/test_gate_ledger.py` (decisione nel ledger) |
| 7 | Ponti P: richiesta, risposta, timeout, errore | S05 (Weave), **S17** (ccusage) | test coi finti in `tests/fakes/` |
| 8 | Eventi validi per `squad-event.schema.json` | **S13**; S14b, S15b, S19 e S22 usano `kind` già nello schema | `tests/contracts/test_squad_events.py` |
| 9 | Ripresa senza rifare passi a pagamento | **S20** | `tests/test_resume_no_repeat.py` |
| 10 | Nessun `Office` nuovo fuori da `DIRECTION` | **S03**; S23–S24 non lo rompono | `tests/test_architecture_offices.py` |
| 11 | Python 3.10 e suite completa in CI | ogni tappa; **S25** su `main` | 8 controlli `quality` verdi (`scripts/attendi-ci.sh`) |
| 12 | Prova reale sul PC Windows del capo | S04 (prerequisito: le 10 righe `windows` tolte), S22 (barra dei costi), **S25** | prova a mano, esito nella PR di S25 |
| 13 | Riuso annotato | S04, S05, S15a, S16b, S17, S18, S19, S22; **S25** controlla | `python scripts/verifica_provenienza.py` |
| 14 | Modello scelto dalla plancia senza il pannello Uffici | **S18**; S23 toglie il pannello | `tests/test_squad_roles.py` |
| 15 | Nessun file cambia prima dell'approvazione | S15b (proposte), **S16b** (CLI), S21 (cloud) | hash del checkout identico con proposte, CLI finta e cloud finto |
| 16 | `edit.live` da entrambe le sorgenti | **S15b** | `tests/test_worktree_observer.py` |
| 17 | Progetto dall'inizio alla fine | **S19** | `tests/contracts/test_project.py` |
| 18 | Cloud dietro lo stesso contratto | **S21**; la prova reale è «cloud-2», rimandata (registro, sez. 9) | `tests/test_cloud_executor.py` |
| 19 | `room_chat` aspetta l'ok | **S14a**, S14b (interfaccia) | `tests/test_room_chat.py` |
| 20 | Mission Control e SearchJob mappati | **S11** | `python scripts/verifica_riuso.py ...` |

Le tappe da S06 a S10c non hanno un criterio §13 diretto. Le chiude la tabella «Sezione SPEC → tappa → test»: il
capo ha deciso le SPEC complete, senza riduzioni.

### Parti dello spec senza criterio §13, ma coperte
| Parte dello spec | Tappa |
|---|---|
| Pulsante pausa [‖], globale e per agente (righe 100-105) | S14b |
| Istanze esistenti `GOVERNED_RUNTIME.bus`, `SERVICE.inbox` e `AgentInbox` (§1) | S14a |
| Handoff in copia al capo-squadra (riga 147) | S14a |
| Voci di `ToolCatalog` per Weave e ccusage | S05, S17 |
| `no_progress_guard`, `transition_awareness` e `--resume` di Claude Code (§8, righe 405-420) | S20 |
| Hash degli ok con `OwnerInbox.act` (§8) | S19 |

## 2bis. Privacy dei dati → tappa → test
Le righe sono quelle della tabella dello spec (righe 175-181). I riferimenti al codice sono riverificati su d597458.

| Dato | Percorsi nel codice | Tappa | Test |
|---|---|---|---|
| Chiave API del vault | `store.credential_secret` (`store.py:791`); usata in `hub.py:614,977`, `completion.py:104`, `embeddings.py:119`, `mission.py:682` e altri; eventi SSE da `publish` (`server.py:236`) | S01 (log e ledger, dentro `guard`/`settle`), S13 (eventi SSE) | `tests/test_privacy_sentinel.py`, `tests/contracts/test_squad_events.py`: la chiave sentinella non compare |
| Chiavi passate alle CLI | `providers.py:954` (`Popen` eredita tutto l'ambiente), `providers.py:941` (`{prompt}` nella riga di comando) | S16a | `tests/test_external_agent_env.py`: argv e `environ` della CLI finta |
| Codice del repo mandato a una CLI di terzi | `providers.py:962` (`cwd`), `worktree.py`, `agent_workspace.py` | S16a | `tests/test_external_agent_worktree.py`: nel worktree non ci sono `.env`, `data/x.db` e `vault/k` |
| Bacheca privata di un agente nel prompt di un altro | `context_builder.py:94`, `organization.py:157` | S12 | `tests/contracts/test_channel.py::test_visibility_table`, `tests/test_architecture_context.py` |
| `data/` reale | i test del server sono già sistemati (bb15bb5); resta `TOKEN_FILE` (`server.py:139`) | S16a | `tests/test_architecture_data.py`: fallisce se un test apre un percorso sotto `data/` del repo |

## 2ter. Tappe «Progetti» (PG0a…PG10, spec 2026-12-09, sez. 11)
Non fanno parte delle 30 tappe S01–S25. Una PR ciascuna; tutte toccano `ryzhuk_os/`, quindi con revisione indipendente.
- **PG0a «Recinto»** (decisione di Carlo, ok del capo 09/12/2026): nel turno subito dopo T6 e prima di T7. Cwd di base
  vuota e rifiuto di `cwd` sulla radice per gli agenti `terminal` e per il terminale degli agenti (`providers.py:962`,
  `hub.py:925`); `files.is_sensitive` alla fonte; test che un agente non legge `data/fernet.key`, il vault e
  `data/token.txt`. Non dipende da S19.
- **PG0b:** il resto della riga PG0 dello spec (`egress.outbound`, test AST `tests/test_egress_choke.py`, gate dei
  connettori, `sso`). Nel turno dopo T7. **Fatta il 10/12/2026**, divisa in tre PR (#44, #45, #47): PG0b-1 il filtro e il test AST; PG0b-2 era troppo grande per una PR rivedibile, quindi 2a (gate, sso, terminale) e 2b (cuciture).
- **PG0c:** i due difetti lasciati da PG0b (hash mascherati con `redazione_pii`, login Google). **Fatta il 10/12/2026** (PR #54, #53), decisioni di Carlo da confermare dal capo (quaderno).
- **S14c** (abbinamento del pannello con codice): dopo PG0b, decisione del 10/12/2026 da confermare dal capo (quaderno).
- **PG1–PG10:** dopo S19 (dopo T18), con le dipendenze e l'ordine della tabella dello spec, sez. 11.
- **Nota per S19 (da PG2):** l'elenco dei progetti è la tabella `projects` dello `Store` (`STORE.projects()`,
  chiave `projects` di `snapshot()`), non `missions`: il punto della spec S19 (sez. 6bis, riga 329) che legge
  «l'elenco dei progetti» da `missions` va letto così. `missions` resta l'elenco delle missioni. Il `project_id`
  di una `ProjectCard` è lo stesso `payload["project_id"]` del work order radice di S19 (test di PG2).

## 3. Uffici da cancellare (elenco approvato dal capo, sez. 0)
- Gli importatori sono stati verificati con Grep su `main` (d597458), e l'esecutore li riverifica prima di
  cancellare. La copia del worktree `.claude/worktrees/spec-plancia` non si conta.
- Fonte: `tmp/riuso/uffici.md` (voci 1–29).

### Si cancella (S24, tranne dove è scritto S23)
| File | Chi lo importa o lo usa | Cosa cambia negli importatori |
|---|---|---|
| `tests/fixtures/contracts/events/valid-customer-brief-created.json` | `tests/contracts/test_cloudevent_parity.py:35-37`, `MANIFEST.sha256:5-7` | si tolgono le righe dal test e dal manifest |
| `tests/fixtures/contracts/events/valid-customer-brief-confirmed.json` | come sopra | come sopra |
| `tests/fixtures/contracts/events/valid-quote-accepted.json` | come sopra | come sopra |

### Si toglie una parte del file
| File e righe | Cosa | Chi lo usa | Tappa |
|---|---|---|---|
| `ryzhuk_os/web/index.html`: commento `2602`, `ufficiPanel` `2668-2752` (pulsante `2730`), procedura guidata `2831`, `creaUfficioPanel` `2835-2923` (chiamata `offices/generate` `2868`), rotta `org/uffici` `7620`, voce di menu `7807` | pannello Uffici e creazione di un ufficio | `tests/test_guscio_browser.py:311,313,777,778,1058` (si aggiornano) | S23 |
| `ryzhuk_os/web/index.html:5114` | testo d'esempio «supporto clienti» | — (si sostituisce con un esempio neutro) | S23 |
| `ryzhuk_os/server.py:6259-6300` | rotta `/api/offices/generate` (governata da `guard` già in S02) | il pannello sopra; riga `offices_generate` in `.cline/memory/contract-registry.md:314` (si toglie) | S24 |
| `ryzhuk_os/dashboard.py:269-363` | `OFFICE_DRAFT_FIELDS` (`:269`), `office_generation_prompt` (`:284`), `parse_office_draft` (`:308`), `validate_office_draft` (`:328`) | solo `server.py:6272,6291,6296`, cioè la rotta sopra | S24 |
| `ryzhuk_os/offices.py`: profili WEB (`:129`), DESIGN (`:204`), STRATEGY (`:273`), CONTENT (`:343`) | profili dei vecchi uffici | `OFFICE_PROFILES` (`:411`); `dashboard.py:32,84,132`; (`onboarding.py` e il suo test sono già stati cancellati in P1); attraverso `profile_for` (`:420`): `collaboration.py:17,77,115`, `governor.py:24,215`, `division_bundle.py:38,137`, `offices.py:435`. Dettagli ed effetti nel paragrafo «Effetto sui profili» qui sotto | S24 |
| `tests/test_dashboard.py`: import `:7,9,12` e test delle bozze d'ufficio `:76-102`, `:241-271` | test di `office_generation_prompt`, `parse_office_draft`, `validate_office_draft` | — (si tolgono con le funzioni di `dashboard.py:269-363`) | S24 |
| `tests/fixtures/contracts/events/invalid-missing-actor.json`, `invalid-uppercase-extension.json` | si modificano, non si cancellano: si toglie il riferimento al cliente | `test_cloudevent_parity.py` | S24 |
| Documenti (voce 23 di `uffici.md`) | si segnano «superati», non si cancellano: spec office-lab 2026-09-23 (§1, §3, §4–7, §10, §20); piani 03, 03a e 04; citazioni in `ONBOARDING.md`, `docs/README.md`, `docs/cline/START-HERE.md`, `docs/STATO-SVILUPPO.md` e `DIVISION-AUTO-CONFIGURATOR.md`; piani 00, 00a, 02, 07, 11a, 12 e 13-04; spec premium 2026-09-22 | — | S24 |

### Effetto sui profili (S24)
In S24 `profile_for` (`offices.py:420`) mappa i valori vecchi (WEB, DESIGN, STRATEGY, CONTENT) su DIRECTION
(`offices.py:82`), e i quattro profili escono da `OFFICE_PROFILES` (`:411`). Effetti verificati con `git grep`:

| Chi usa `profile_for` | Cosa cambia |
|---|---|
| `governor.py:215` (`responsible_role=profile_for(owning_office).lead`) | un ordine con `Office.WEB` ha come responsabile «Portfolio Director» (`offices.py:86`) invece di «Web Office Lead» (`:133`) |
| `collaboration.py:77,115` | ruoli e destinatari degli Handoff presi dal profilo DIRECTION |
| `division_bundle.py:137`, in `roles_from_office` (`:126`) | `system_prompt` = `profile.prompt` (`:146`): il prompt WEB si sposta in `division_bundle.py` e l'output resta uguale (scelta (a), decisa da Carlo) |
| `offices.py:435` (`specialists_for`) | specialisti presi dal profilo DIRECTION |

Test da adattare in S24:
- `tests/test_governor.py:113-118` (si aspetta «Web Office Lead»);
- `tests/test_division_bundle.py:54`, `tests/test_division_bundle_export_route.py:144`,
  `tests/test_division_bundle_site_cross_check.py:65,164` (`roles_from_office(Office.WEB, …)`): cambia solo l'origine del prompt (scelta (a) di Carlo);
- `tests/test_offices.py:93` (`profile_for(office).office is office` per ogni `Office`: con la mappatura non vale più
  per i valori vecchi);
- da riverificare con la suite in CI: `tests/test_collaboration.py:94-136`, che usa `Office.WEB` con i ruoli del Web
  Office («Frontend/UI Engineer», «Product Designer», «AppSec Engineer»).

### Prova di S24
Il comando deve dare un risultato vuoto:

```
git grep -n -E 'company_blueprint|offices_generate|office_generation_prompt' -- ryzhuk_os tests scripts
```

Con la cancellazione di `web_quality` (approvata) il pattern è `'company_blueprint|offices_generate|office_generation_prompt|web_quality'`.

### Si tiene
- `Office` (`contracts/work_order.py:12-17`): i valori vecchi restano leggibili (S03), senza migrazione dei dati.
- `dashboard.offices()` (`dashboard.py:81`), ridotta a DIRECTION più i ruoli del `Governor` (`uffici.md`, voce 18).
  La usano `GET /api/offices` (`server.py:6256`), lo staff (`server.py:6612`) e `assistant_adapter.py:329,404,535`.
  La riduzione la fa S24; `staffing()` (`:112`) resta.
- `/api/offices` in sola lettura e `POST /api/offices/staff` (`server.py:6598`) con alias `/api/squads/roles`
  (S18); le righe del registro `contract-registry.md:313,315-316` restano.
- `division_bundle` (voci 24–29 di `uffici.md`) e `prompt_studio.py:13-17`. Restano anche `cli.py:134,149`
  (`Office(args.origin)` nel comando bundle), che con S03 accetta i valori vecchi e scrive DIRECTION.
- `unit_ceilings`: chiuso. Lo usa solo `division_bundle.py` (7 righe), che resta, quindi resta anche lui.

## 4. «cloud-2» (rimandata: descritta, non pianificata)
Decisione del capo (quaderno `:42`, `decisioni-capo.md:36`): per ora niente server (0 €), e il criterio 18 si chiude
con l'esecutore finto di S21. «cloud-2» parte solo con un nuovo ok del capo e un suo spec, e copre:
- un server vero (fornitore e costo mensile da scegliere col capo; da decidere se sta dentro o fuori dal tetto di
  10 €);
- la connessione da `cloud_bridge.py` (oggi spento di default, `:31`), con i segreti presi solo dal vault;
- l'esecuzione di un agente esterno nel cloud, dietro lo stesso `ExternalAgentRun`;
- l'interruzione (stop dalla plancia, macchina spenta) e la ripresa da checkpoint (come S20);
- il costo della macchina e dei token nel ledger, via `guard`/`settle`;
- la prova reale, che prende il posto del finto di S21 nel criterio 18.

## 5. Stime
- **Fonte:** `tmp/piano/brief-piano-unico.md:27-28`, tempi misurati dalla regia con esecutore Opus su una tappa
  media.
- **Valori:** CI 2–3 min; esecutore ~20–25 min; critico 6 min; fixer 5–6 min; ri-revisione 2 min.

| Voce | Calcolo | Minuti |
|---|---|---|
| Ciclo di una tappa | esecutore 20–25 + CI 2–3 + critico 6 + fixer 5–6 + ri-revisione 2 + CI 2–3 | 37–45 |
| Lavoro totale (**in parte non misurato**: per le 15 tappe Sonnet si usa il tempo di Opus) | 30 tappe × 37–45 | 1110–1350 (≈ 18,5–22,5 h) |
| Percorso critico (**in parte non misurato**, come sopra) | 18 turni (sez. 1) × 37–45; un turno dura quanto la tappa più lunga dei due posti | 666–810 (≈ 11,1–13,5 h) |

Il percorso critico è il posto A dei turni:
S01 → S02 → S05 → S06 → S07 → S08 → S09 → S10a → S10b → S16b → S10c → S17 → S18 → S19 → S22 → S23 → S24 → S25.

Non misurato, quindi fuori dai numeri sopra:
- il tempo dell'esecutore Sonnet;
- le tappe grandi (Weave S06–S10b; S15a col bundle, +1 h secondo lo spec §10.3, non misurata);
- la prova reale su Windows (S04, S25);
- i giri di debug oltre il primo fixer (regola dei 2 rossi uguali).

## 6. Tappe nuove obbligatorie (brief, punto 3) → dove stanno
| Richiesta | Tappa |
|---|---|
| Uffici→Squadre (enum e contratti, `contracts/handoff.py:53`) | S03 |
| `native_edit` verde su Windows (editblock di Aider) | S04 |
| Lettura di Mission Control e SearchJob con mappa C/R/P/E | S11 |
| Cloud con esecutore finto | S21 |
| «cloud-2» rimandata, solo descritta | sez. 4 e registro |
| Progetto dall'inizio alla fine (§6bis) | S19 |
| Chiusura dei 5 buchi del tetto tramite governor | S02 (porta in S01) |
| Ponti ed esterni con licenza e provenienza: Weave v0.7.1 | S05 |
| ccusage | S17 |
| CLI Codex, Gemini, Copilot | S16a (`EngineKind`), S17 (contatori) |
| Vendor web (@codemirror/merge, uPlot, SortableJS) | S15a, S22 |

## 7. Rischi e punti non verificati
| Rischio | Prima tappa che lo verifica | Come | Piano B |
|---|---|---|---|
| Pilotaggio headless di Gemini CLI | S17 | prova col finto, poi una prova reale a costo zero (versione e `--help`) sul PC del capo | Gemini solo con chiave API a consumo dentro `guard`; la CLI resta bloccata |
| Contatori di costo delle CLI (Codex, Gemini, Copilot) | S17 | si cerca un contatore in tempo reale per ciascuna; senza contatore niente `api_key` | CLI bloccata in `api_key`, oppure `ask` con addebito pessimistico (riserva piena) |
| Prezzi DeepSeek | S18 | confronto tra `genai-prices` `data.json` e la pagina ufficiale dei prezzi, con la data | prezzo a mano in `CATALOG` con l'avviso «prezzo da riverificare» nella plancia |
| Licenze «(noto)» (Codex, Gemini e Copilot CLI; wit; disler senza licenza) | S05 per Weave, S11 per Mission Control, S17 per le CLI | si rilegge il file LICENSE al commit usato e lo si annota in `THIRD_PARTY_NOTICES.md` | ammessa anche una licenza GPL/AGPL o la sua assenza (quaderno `:43`), sempre con provenienza; se i termini vietano l'uso, la CLI resta bloccata |
| Weave non copre la SPEC 003 | S08 | requisito per requisito della SPEC 003 contro le funzioni del binario v0.7.1 | `merge_disjoint` (`weave_gateway.py:77`) + worktree, e le parti mancanti in Python (`weave_live.py`) |
| Causa ignota dell'errore di `native_edit` e `selfedit` su Windows | S04 | debug sistematico e prova a mano su Windows | se la causa è nel file system di Windows, la si isola e la si annota; le 10 righe restano nella baseline col motivo e il criterio 12 resta aperto |
| `providers._terminal` ha dei chiamanti (chiamata in `run`, `providers.py:1163`) | S16b | `run` chiama il driver; i test esistenti di `providers` restano verdi | `_terminal` resta e passa da `guard`, iscritto nell'elenco chiuso del test AST |
| RAM libera 0,6–1,1 GB | ogni turno | `max_task: 2` | un posto solo: il percorso critico sale a 30 cicli (≈ 18,5–22,5 h) |
| La CI gira solo su Ubuntu: i rossi di Windows non si vedono | S04, S05, S25 | prova a mano sul PC del capo | rossi annotati in `scripts/tests_baseline.txt` col motivo |

## 8. Ordine delle azioni prima di S01
1. Piano e ok della sez. 0 approvati dal capo (08/12/2026).
2. PR di soli documenti: il piano va in `docs/superpowers/plans/2026-12-08-plancia-squadra.md`.
3. Turno T1: S01 e S04.

## 9. Registro di avanzamento
| Tappa | PR | Stato | Data | Note |
|---|---|---|---|---|
| piano | | da fare | | copia in `docs/superpowers/plans/` |
| S01 | #10 | unita | 09/12/2026 | merge `feb704e` |
| S02 | #13 | unita | 09/12/2026 | merge `23c92cf`. Buchi chiusi con `Metered`; la voce di `settle` riprende tutti i campi di `add_message`; FIM ed embedding fuori listino contano la stima pessimistica; prova d'architettura per funzione. Deviazioni: toccati `store.py` e `scripts/weave_real_provider_smoke.py`; tentativi e job falliti si pagano con `settle`; restano `assistant_adapter.py` e `cloud_bridge.py` (S21) in `PENDING` |
| S03 | #12 | unita | 09/12/2026 | merge `55f67de`. Squad/SquadMember e schemi; listino controllato in `squads.py` alla creazione o modifica (nessuna rotta crea squadre); regola «cambia ruolo o agente» solo a parità di ufficio; `accept_handoff` accetta solo l'agente atteso; ordini nuovi in DIRECTION. Restano le rotte `/api/operating/handoffs*`, `_accept_chat_submission` e il pannello consegne della PR #1 |
| S04 | #9 | unita | 09/12/2026 | merge `4faef86`. Causa: `selfedit` calcolava lo sha256 sul testo normalizzato (CRLF→LF) mentre `files.write` lo confronta con i byte su disco |
| S05 | #16 | unita | 09/12/2026 | merge `455045b`. Contratto comune dei ponti `contracts/bridge.py`, ponte Weave v0.7.1 (sola lettura: summary, explain, check), permesso `weave`, voce in quarantena nel catalogo, 7 rossi `windows` del gateway risolti (CRLF). Deviazioni: nuovo `bridge_process.py` generico (S16a lo considera nella prova sui `subprocess`); parametro `seeds` in `ToolCatalog` (semina pigra sotto lock, non nel costruttore di `Store`). Nessuna rotta o pulsante chiama ancora il ponte |
| S06 | #18 | unita | 09/12/2026 | merge `5295d79`. `weave_ibct.py` e `weave_claims.py` (transazioni IBCT e claim semantici con scadenza); `weave_gateway.py` esteso con `expected_sha256` (CAS dentro `_writer_lock`). Deviazioni: payload = testo funzione, solo `replace_symbol` su funzioni Python top-level; dataclass nei moduli (nessun contratto registrato); libro delle transazioni in memoria; commit col gateway Python, non col ponte; `approve()` richiede `approval_check` (Gate) e rifiuta l'auto-approvazione. Restano a S07/S08: persistenza, recovery, permessi/Gate/ledger obbligatori. Banali nel quaderno |
| S07 | #24 | unita | 09/12/2026 | merge `930ea8d`. `weave_feed.py` (diario, feed causale, outbox), `weave_assign.py` (manuale/auto/mista), `weave_ibct.py` esteso (rebase, classify con API_OVERLAP, regimi per file, SPEC congelata, protezioni §12, recovery) e diviso in `weave_rules.py`. Deviazioni: candidato non persistito (dopo un arresto STALE e rebase), §12.5 e §12.6 rimandati a S08/S10b. 47 test nuovi; 2 giri di revisione (1 grave, 10 medi). Errori 41-46 |
| S08 | #27 | unita | 09/12/2026 | merge `a50fb18`. `weave_live.py` (+ `_fs`, `_leases`, `_rules`, `_verify`): testa unica con CAS e outbox in una transazione SQLite, lease con epoch e fencing, vista isolata, protezioni §9, rollback, recovery, esecutore dei controlli (debito §12.5/§12.6 di S07). Permesso nuovo `weave_scrittura`; `verify` chiede sempre anche `comandi`. Weave v0.7.1 copre solo il merge per entità: il resto della SPEC 003 è in Python (`merge_disjoint` per lo stesso file). 77 test. Debiti: `weave_live.py` è di 1147 righe, da dividere in S10b. Rimandati a S10b: §8 API v1, cablaggio `approval_check`/Gate, `IbctBook`/`ClaimBoard`, persistenza di `CausalFeed`, metriche §12, debito §12.5 `record_test_run(executor=...)` (già assegnato a S10b). Rete non isolata dal sistema operativo (S16a). Errori 49-56 (nella PR 80-87) |
| S09 | #33 | unita | 10/12/2026 | merge `6059825`. `weave_fusion.py` e `weave_fusion_symbols.py` (livelli 1–2); `tree-sitter` e `tree-sitter-language-pack` in `pyproject.toml`; finto dei test corretto in #40; test dell’annidamento ancora debole su `main` (commit `264e66b` su `s09-fix`). Deviazioni: linguaggi senza parser in serie (il ponte Weave è in sola lettura); tipi non ancora nel registro dei contratti (S10b) |
| S10a | | da fare | | |
| S10b | | da fare | | |
| S10c | | da fare | | |
| S11 | #15 | unita | 09/12/2026 | merge `f705de6`. Mappe `docs/riuso/H-mission-control.md` (23 moduli) e `I-searchjob.md` (20) e `scripts/verifica_riuso.py`; criterio 20 chiuso. Deviazione: aggiunta la modalità N. Nessun codice copiato |
| S12 | #19 | unita | 09/12/2026 | merge `16ff1d4`. `contracts/channel.py` (Channel, BoardPost, visible_to), schema board-post, un solo filtro (`context_builder.board_block`), incarichi con `shared_output`, BACHECA nel prompt ma non nel filo salvato. Deviazioni: `visible_to` vuole anche `squad_id`; per il capo umano è sempre no; BoardPost ha stato (aperto/fissato/archiviato) e `moderate`; lo specialista non riceve la propria bacheca privata verso il capo umano; piano del capo-squadra senza bacheca (S14a). `server.py:264` non passa `board=`: in produzione la bacheca non entra ancora in nessun prompt. Revisione opus a 3 giri (2 gravi di fuga indiretta) |
| S13 | #25 | unita | 09/12/2026 | merge `c153594`. `squad-event.schema.json` (9 kind), `SquadEventGate` in `publish` (schema, un invio per evento, nessuna chiave del vault), `Store.credential_secrets()`; tolte `POST /api/events/hooks` e `/emit`, tenute `GET`/`DELETE` dei ganci (eccezione alla potatura). Campi in snake_case (da decidere prima di S14b). Errori 47-48 |
| S14a | #28 | unita | 09/12/2026 | merge `35787e3`. `room_chat` propone un piano (`OwnerInbox`, hash, ledger) e delega solo dopo «Approva piano» dalla rotta del capo (`from_owner`); un solo `LeadAgent` in `lead_agent.py`; bus e inbox del server collegati; passaggi in copia al capo-squadra con evento `squad.agentMessage`. Nessuna rotta tolta (tutte con chiamante, prova nella PR). Debiti: il piano in attesa sta in memoria e si perde al riavvio; `board=` non passato a `server.py` (nessun archivio bacheca); il token del pannello non si distingue da un client MCP, quindi `from_owner` vale per sessione e token del pannello, non per le chiavi API: serve un token suo per il pannello (S14b o dopo); l'ok in chat ora richiede il codice breve o `planHash`, il pulsante è di S14b. Errore 57 |
| S14b | #35 | unita | 10/12/2026 | merge `43e0240`. `squad_panel.py`: cookie del pannello per «Approva piano», pausa per agente, rotte `/api/squads/*` (chat, approvazione, conversazioni, bacheche, passaggi, pausa). Deviazioni: tocca `gate.py` e `lead_agent.py`; bacheche vuote senza archivio; pulsante «Approva piano» rimandato alla nuova interfaccia. Limite del token: domanda aperta nel quaderno |
| S15a | | da fare | | |
| S15b | | da fare | | |
| S16a | | da fare | | |
| S16b | | da fare | | |
| S17 | | da fare | | |
| S18 | | da fare | | |
| S19 | | da fare | | |
| S20 | | da fare | | |
| S21 | | da fare | | |
| D1 (debiti T5, a) | | da fare | | Prima di S22: sigillare `event_hooks.secret` in `store.py` e mascherare l'URL in `GET /api/events/hooks`. Prova: test che il segreto non è in chiaro su disco né nella risposta |
| D2 (debiti T5, b) | | da fare | | Prima di S22: lo schema `squad-event` deve trovarsi anche con installazione non editabile (`package-data` in `pyproject.toml` o schema dentro `ryzhuk_os/`). Prova: test che carica lo schema dal pacchetto |
| S22 | | da fare | | |
| S23 | | da fare | | |
| S24 | | da fare | | |
| S25 | | da fare | | |
| I13 (extra) | #20 | unita | 09/12/2026 | merge `23ed927`. Guardia di rete nei test (`tests/guardia_rete.py`, `conftest.py`, `test_00_guardia_rete.py`, `test_network_guard.py`); test corretti con finti (safe_http, FIM, tiktoken, HubCase). Limite: `python -m unittest tests.test_x` su un solo file non ha la guardia |
| P1 (extra, potatura) | #22 | unita | 09/12/2026 | merge `a6b0e56`. Cancellati 26 moduli (16 doppioni, 10 senza uso) e 24 file di test, ridotti 3; tenuti `structured`, `recovery_reuse`, `reusable_result`. Prova di S23 riscritta, righe S24 senza `company_blueprint`/`web_quality`/`release`/`onboarding`. 1 rosso della prima CI (nome `online.py` in una lista chiusa di `test_architecture_costs.py`), corretto. Revisore opus: nessun HIGH |
| P2 (extra, studio) | chiusura | fatta | 09/12/2026 | `docs/riuso/potatura-giro-2.md`: studio rotta per rotta, sola lettura; decide il capo |
| cloud-2 | — | rimandata | 08/12/2026 | quaderno `:42`, `decisioni-capo.md:36`; non chiude il criterio 18 reale |
| PG0a | #31 | unita | 09/12/2026 | recinto: Docker per i comandi dei modelli, gate `fuori_recinto` con Docker spento, cwd mai sulla plancia, deny Claude Code, file riservati (7.4). 4 giri di revisione Opus (gravi 3→2→1→0); limiti e residui nel quaderno; errori 59-73 |
| PG0b-1 | #45 | unita | 10/12/2026 | `egress.py` (`outbound`), test AST `tests/test_egress_choke.py` con `tests/uscite_approvate.json` e controllo di se stesso su `tests/fakes/egress_bypass.py`. Revisione con giri di correzione (padding base64); errori in `errori-pg0b-1.md` |
| PG0b-2a | #44 | unita | 10/12/2026 | gate dei connettori con argomenti mascherati (B1), `sso.exchange` solo verso l'host dell'emittente (B13), test del terminale fuori recinto. Divisione: PG0b-2 in due PR piccole e rivedibili, 2a su gate/sso/terminale |
| PG0b-2b | #47 | unita | 10/12/2026 | `outbound` cucito su provider, FIM, embedding, connettori, Telegram, avvisi ed events; `DA_CUCIRE` vuoto; `egress.configure` in `server.py`; `refresh` in `Store`; `egress.is_sensitive_name` condiviso con `hub.py`. Deviazione: `redact` solo con `redazione_pii` (spec 7.4); errori in `errori-pg0b-2b.md` |
| PG0c-1 | #54 | unita | 10/12/2026 | con `redazione_pii` il filtro usa `guardrails.redact_personal`: esce intero solo il digest sha256 etichettato (lista permessa); `redact` invariato. Test `tests/contracts/test_egress_hash_pii.py`; errori in `errori.md` (90) |
| PG0c-2 | #53 | unita | 10/12/2026 | SSO Google: `token_endpoint` ammesso se pubblicato in https dalla discovery dell'`issuer` configurato, riserva `RYZHUK_OS_OIDC_TOKEN_HOST`, niente redirect. Test `tests/test_pg0c_sso_google.py` |
