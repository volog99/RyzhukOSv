# Piano — «Motore del progetto dalla A alla Z» (Ryzhuk OS)

> Spec: `docs/superpowers/specs/2026-12-10-motore-progetto-design.md` (sez. 6 tappe, 7 criteri, 8 decisioni).
> Base: `docs/superpowers/specs/2026-12-09-progetti-design.md`. Riuso: `docs/riuso/motore-progetto.md`.
> Piano gemello: `2026-12-11-ambienti-sessioni.md` (non toccarlo). Forma: `2026-12-08-plancia-squadra.md`.

- **Obiettivo:** un nucleo che porta un progetto da «idea» a «chiuso» e si ferma solo per domande di preferenza o
  dato mancante. MVP = MZ0a…MZ7 con prova su un progetto finto in CI (spec sez. 6, criterio 28).
- **Base:** `main` @ 827c799. Verificato con ls: esistono `durable.py`, `work_orders.py`, `owner_inbox.py`,
  `feature_flags.py`, `templates.py`, `mission_contracts.py`, `scheduler.py`, `execution_engine.py`, `release_gate.py`,
  `failure_memory.py`, `improvement_loop.py`, `control_tower.py`, `skill_plugin_manager.py`, `worktree.py`, `egress.py`.
  **Non esistono ancora:** `ryzhuk_os/motore/`, `ryzhuk_os/migrazioni.py`, `contracts/motore.py`, `schemas/motore/`,
  `tests/motore/`, `project_intelligence/github.py` (arriva da PG10). I `file:riga` della spec sono a `282aa98`: ogni
  tappa li riverifica con grep prima di scrivere (le righe possono essere cambiate).
- **Approvazione:** il piano lo approva Carlo da solo (`AGENTS.md`); le decisioni 1-10 della spec sez. 8 sono del capo (10/12/2026).

## Regole per tutte le tappe
- Un subagent nuovo, un worktree, un branch `tappa/mz<id>`, una PR. La regia assegna e non scrive codice.
- **Ordine di chiusura:** PR aperta, CI `quality (3.10)…(3.13)` verde (8 controlli), agente `revisore-pr` (sempre se tocca
  `ryzhuk_os/`), poi unisce solo l'agente `unione-pr` con `scripts/unisci-tappa.sh <n>`. Nessuno unisce prima.
- **Spec figlio prima della tappa:** le tappe con sigla propria nella sez. 9 (MZ1, MZ2, MZ3, MZ4*, MZ5, MZ6*, MZ8…MZ13)
  partono solo con lo spec figlio approvato dal capo. MZ0a e MZ0b sono coperte dallo spec madre; MZ7 dal piano.
- **Contratti nuovi:** dataclass in `ryzhuk_os/contracts/motore.py` (importata dal modulo, non aggiunta a
  `contracts/__init__.py`), schema in `schemas/contracts/motore-*.schema.json`, test in `tests/contracts/`; ogni tipo
  ha `schema_version`; tocca `.cline/memory/contract-registry.md` e `CONTRACT_MODULES` in
  `scripts/verify_contract_registry.py`. Test di architettura nuovi in file propri (`tests/test_architecture_motore.py`).
- **Moduli autorevoli** estesi, mai aggirati: `permissions.py`, `gate.py`, `ledger.py`, `vault.py`/`store.py`, `Store`,
  `WorkflowStore`, `ToolCatalog`, `Governor`. Test senza rete né token (finti in `tests/fakes/`), Python 3.10.
- **Prova rossa nella PR:** ogni tappa scrive prima i test «Test prima» in un commit separato e nella descrizione della PR riporta il comando e l'esito rosso; solo dopo il codice e il verde.
- **Criteri comuni 29 e 30** (ledger verificabile; nessun segreto in uscita): regola di ogni tappa che scrive azioni, con test proprio nella PR della tappa.
- **File condivisi dei plugin:** `ryzhuk_os/motore/registro.py` (`PREDEFINITI`) e `ryzhuk_os/feature_flags.py` (`DEFAULTS`) li toccano tutte le tappe con plugin (marcate †): una sola per onda, in serie.
- Ogni errore nuovo va in `docs/ottimizzazione/errori-mz.md` o nella PR, mai in `errori.md`. Il registro (sez. 3) e la
  riga di roadmap si aggiornano nella PR di ogni tappa solo in descrizione (blocco in parallelo); li riunisce MZ7.
- Modello: Opus per sicurezza, segreti, contratti, transizioni; Sonnet per documenti e interfaccia.

## Dipendenze che chiedono l'ok del capo
Nessuna dipendenza Python nuova nell'MVP (`importlib.metadata`, `sqlite3`, `urllib` bastano). Da segnalare:
1. **`gh`** (GitHub CLI): già approvata (piano Progetti, PG10); MZ4b parte solo dopo PG10.
2. **DSPy** (MZ13): decisione 4 = nessuna ora; nuovo ok al momento della tappa (pacchetto MIT, extra opzionale).
3. **Playwright** (MZ8): già in `pyproject.toml:28` (extra `browser`); i browser scaricati sono un'installazione a runtime: ok al capo.
4. **CLI/API Gitea, GitLab, Bitbucket** (MZ4f-h): trasporto HTTP solo da `safe_http.py`, testi filtrati da `egress.outbound`, token da `StoreSecretBroker`; niente SDK. Se serve un SDK: domanda.
5. **Plugin esterni** (MZ12): codice di terzi eseguito; ogni plugin nuovo resta «scoperto» fino all'ok del capo (già deciso).
6. **Copia di `~/.claude/skills/carlo/previsioni.py`** (MZ2): strumento del capo, copia interna annotata in `THIRD_PARTY_NOTICES.md`; i corpi di `soddisfazione.py`, `autocritica.py`, `limiti.py` non sono letti: si leggono prima di copiarli.

## Collegamenti con altri piani (non toccare, da collegare)
- **Ambienti-sessioni:** MZ5 **crea** la porta `AmbienteSessioni` e dipende da AS4a, AS4b (AS4a: AS1, AS3, AS3b, S16b);
  MZ7 da AS6, AS7a, AS7b. MZ4d crea `motore.recover()` senza gestore (il gestore è di AS7b, che dipende da MZ4d: nessun ciclo). Scrivere nelle tappe: «dipende dal piano ambienti, tappa da collegare».
- **Progetti:** MZ4a da PG0b (fatto: #44-#47) e PG4 (`run_text_program`); MZ4b da PG10 (`gh`, PG5).
- **Provider-cloud:** MZ5a da PC2 (catena PC0→PC1→PC2, spec Provider-cloud: piano non ancora presente, da collegare).
- **Plancia squadra:** MZ9 da S15b (da fare); file caldi (elenco comune col piano ambienti): `server.py`, `web/index.html`, `permissions.py`, `store.py`, `sandbox.py`, `THIRD_PARTY_NOTICES.md`, registro contratti; per il motore anche `gate.py` e `cost_governor.py` (condivisi con AS0, AS1, AS4a, AS7a). Una sola tappa per turno su tutti i piani attivi: MZ5 e MZ9 in serie con PG, S e AS.

## Mappa e parallelismo (massimo 3 in parallelo, file disgiunti)
```
MZ0a -> MZ0b -> MZ1 -> MZ2
MZ0a -> MZ3 -> MZ3b (anche MZ1)
MZ0a -> MZ4a -> MZ4b -> MZ4c -> MZ4e
MZ0b -> MZ4d
{MZ4c, MZ4d, MZ4e, AS4a, AS4b} -> MZ5 -> MZ5a;   MZ5 -> MZ6a -> MZ6;   {MZ5, AS6, AS7a, AS7b} -> MZ7 -> MZ8, MZ10, MZ12
{MZ6, MZ10} -> MZ11;   {MZ1, MZ5, S15b} -> MZ9;   {MZ5, MZ9} -> MZ13;   MZ4b -> MZ4f, MZ4g, MZ4h
```
Onde († = tappa con plugin: tocca `registro.py` e `feature_flags.py`, una per onda): **O1** MZ0a (sola) | **O2** MZ0b, MZ3†, MZ4a (3) |
**O3** MZ1†, MZ4b, MZ4d (3) | **O4** MZ2†, MZ3b, MZ4c (3) | **O5** MZ4e | **O6** MZ5† (sola, in serie con `server.py`) |
**O7** MZ5a, MZ6a† | **O8** MZ6† | **O9** MZ7† | **O10** MZ8†, MZ9 | **O11** MZ10† | **O12** MZ11, MZ12†, MZ13 | **O13** MZ4f-h (3).
Le onde sono un massimo: se due tappe toccano lo stesso file, vanno in serie.
Rischio alto di conflitto: MZ0b e MZ4d toccano entrambe `durable.py` (O2/O3: MZ4d parte dopo l'unione di MZ0b).

## Tappe

### MZ0a — Contratti, fasi, registro e protocollo plugin (Opus)
- **Crea:** `ryzhuk_os/contracts/motore.py` (`Fase`, `Tappa`, `Piano`, `Domanda`, `Preferenza`, `DecisioneAutomatica`,
  `StatoPR`, `EsitoCI`, `Revisione`, `PropostaMiglioramento`); `schemas/contracts/motore-*.schema.json`;
  `schemas/motore/fasi.json` (con `ritorni`), `soglie.default.json`, `principi.json`; `ryzhuk_os/motore/__init__.py`,
  `protocollo.py` (`MotorePlugin`, `Contesto` a porte strette), `registro.py` (`register()`, `PREDEFINITI`, versione del contratto).
- **Tocca:** `ryzhuk_os/feature_flags.py` (`DEFAULTS`: `motore_progetto`), `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`.
- **Test prima (rosso: modulo assente):** `tests/contracts/test_motore_contratti.py` (round-trip e `schema_version`),
  `tests/motore/test_registro.py` (plugin con `versione_contratto` maggiore rifiutato; flag spento = non eseguito),
  `tests/motore/test_plugin_contratto.py` (plugin finto che usa `ctx.store` o `set_flag` fallisce: criterio 3), `tests/test_architecture_motore.py`,
  `test_aggiunta_plugin_senza_toccare_il_nucleo` (criterio 6: il diff del plugin finto tocca solo i percorsi ammessi).
- **Accettazione:** criteri 1 (parte «fasi.json coerente con `TRANSITIONS`»: il test è scritto e verde con le tabelle di oggi), 2, 3, 4, 6; 8 controlli verdi.
- **Firme:** `class MotorePlugin(Protocol): nome; versione_contratto; ruolo; dichiara(); esegui(ctx) -> Esito`; `Registro.register(plugin, flag, dipende)`.

### MZ0b — Migrazioni, tabelle, ritorni e riavvolgimento (Opus)
- **Crea:** `ryzhuk_os/migrazioni.py` (migrazioni numerate `su()`/`giu()` su `PRAGMA user_version`).
- **Tocca:** `ryzhuk_os/durable.py` (`TRANSITIONS` ~:92, nuova `RIAVVOLGIMENTI`, `WorkflowEngine.apply`/`replay`, `riavvolgi`);
  `ryzhuk_os/contracts/work_order.py` (campo opzionale `return_to`, `uscita_waiting_input_ammessa`); `ryzhuk_os/mission_contracts.py`
  (`update_from_mission_result` passa da `apply`); `ryzhuk_os/store.py` (tabelle `projects_runs`, `stage_runs`); `tests/test_durable.py:86` (ora ammesso).
- **Test prima:** `tests/test_migrazioni.py` (avanti, indietro, avanti: criterio 5); `tests/test_durable_ritorni.py` (una pausa da
  `risk_assessed` seguita da `-> running` rifiutata, uscita solo verso `return_to` o `cancelled`, `replay` coerente: criterio 1b);
  `tests/test_durable_riavvolgimento.py` (`rewound`, passi invalidati, riga nel ledger, `replay diverged`: 1c);
  `test_mission_result_passa_da_apply`. Rosso atteso: archi e metodi assenti.
- **Accettazione:** criteri 1b, 1c, 5; nessun test esistente cambia tranne `test_durable.py:86`; revisore Opus indipendente (tocca `durable.py`, file protetto in 3.6).
- **Firme:** `WorkflowEngine.riavvolgi(order, a_stato, motivo, attore)`; `uscita_waiting_input_ammessa(return_to, target) -> bool`; `migra(conn, verso: int)`.

### MZ1 — Domande, triage, regola dell'ora (Sonnet) †  [spec figlio]
- **Crea:** `ryzhuk_os/motore/domande.py` (triage regole prima, modello dopo), `ryzhuk_os/motore/esempi.py`,
  `schemas/motore/esempio.schema.json`, `ryzhuk_os/motore/plugin/fase_idea.py`, `plugin/triage.py`, `tests/motore/fixtures/domande_quaderno.json`.
- **Tocca:** `ryzhuk_os/owner_inbox.py` (durevole, oggi in memoria `:42`, con `scade_il`, `consigliata`), `ryzhuk_os/contracts/schedule.py`
  solo se serve, migrazione `esempi_motore` (via `migrazioni.py`), `motore/registro.py` e `feature_flags.py` (condivisi dei plugin).
- **Test prima:** `tests/motore/test_triage.py` (insieme fisso di domande vere con tipo atteso: criterio 7),
  `test_regola_ora.py` (orologio iniettato: scadenza = consigliata, etichetta «deciso, da confermare», categorie escluse non scadono: 9),
  `test_esempi.py` (input redatto, 39-40), `tests/test_owner_inbox_durevole.py` (sopravvive al riavvio),
  `test_domanda_gia_decisa_non_si_accoda` (8), `test_scadenza_ramo_riservato_si_ferma` (10: un caso per categoria).
- **Accettazione:** criteri 7, 8, 9, 10, 39, 40; tipo incerto = informazione mancante. **Dipende da** MZ0b.

### MZ2 — Profilo preferenze e previsione (Sonnet) †  [spec figlio]
- **Crea:** `ryzhuk_os/motore/preferenze.py` (fatti datati `valido_da`/`valido_fino`), `ryzhuk_os/motore/previsione.py`
  (copia adattata di `previsioni.py`, intestazione «Adattato da», voce in `THIRD_PARTY_NOTICES.md`), `plugin/profilo.py`.
- **Tocca:** `ryzhuk_os/hierarchical_memory.py` solo per leggere (nessuna modifica se possibile), `schemas/motore/soglie.default.json`, `motore/registro.py` e `feature_flags.py` (condivisi dei plugin).
- **Test prima:** `tests/motore/test_previsione.py` (decide solo con p >= 0,8 e Wilson >= 0,7 su >= 10; Brier; categorie mai automatiche),
  `test_preferenze.py` (un fatto nuovo chiude il vecchio; importazione del quaderno con data), `test_profilo_resta_locale` (33).
- **Accettazione:** criteri 12, 13, 33; con meno di 10 esiti il motore chiede sempre. **Dipende da** MZ1.

### MZ3 — Fasi di documento: riuso, spec, piano (Sonnet) †  [spec figlio]
- **Crea:** `ryzhuk_os/motore/plugin/fase_riuso.py`, `fase_spec.py`, `fase_piano.py`, `ryzhuk_os/motore/piano.py` (modello `Piano`/`Tappa`,
  registro generato), `schemas/motore/principi.json` (se non già in MZ0a).
- **Tocca:** `ryzhuk_os/templates.py` (nuovi modelli spec/piano via `templates.render`), `motore/registro.py` e `feature_flags.py` (condivisi dei plugin).
- **Test prima:** `tests/motore/test_fase_spec.py` (sezioni obbligatorie, criteri «quando X, il sistema Y», coerenza spec-piano),
  `test_piano.py` (dipendenze, file toccati, registro), `test_fase_riuso.py` (tabella con licenze, controllo automatico),
  `test_conferma_che_cambia_riapre_i_dipendenti` (11, con `riavvolgi` di MZ0b).
- **Accettazione:** criteri 11, 14, 15; la fase produce l'uscita obbligatoria di `fasi.json`; nessun file toccato fuori dall'elenco. **Dipende da** MZ0a.

### MZ3b — Controllo preventivo del piano (Sonnet)
- **Crea:** `ryzhuk_os/motore/preflight.py` (`risorse_esterne`, `dipendenze_nuove` del piano; domande in un solo gruppo: L5, L6).
- **Test prima:** `tests/motore/test_preflight.py` (una dipendenza nuova produce una sola domanda al capo, non N; segreto assente dal vault: nessun `approved` senza domanda).
- **Accettazione:** criteri 45 e 46 (L5, L6). **Dipende da** MZ1, MZ3.

### MZ4a — Forge senza shell, parte git (Opus)  [spec figlio]
- **Crea:** `ryzhuk_os/motore/forge.py` (`Protocol Forge`), `ryzhuk_os/motore/forge_adattatori/__init__.py`, `locale.py`;
  `tests/fakes/fake_forge_transport.py`, `tests/motore/test_forge_contratto.py`.
- **Tocca:** `ryzhuk_os/worktree.py` (solo se manca un'operazione; interfaccia piccola), registrazione in `tool_catalog.py` come strumento del catalogo.
- **Test prima:** contratto comune a ogni adattatore (`capacita()` dichiara cosa manca, operazione non supportata = errore, mai simulata);
  git in cartelle temporanee; nessuna shell (`run_program`/`run_text_program` di PG4); ogni testo uscente passa da `egress.outbound`.
- **Accettazione:** criteri 16, 17 e 38 (`Forge` locale); permessi come in spec sez. 4. **Dipende da** MZ0a, PG4 (da collegare; PG0b già unito).

### MZ4b — `gh`, PR e lettura della CI (Opus)  [spec figlio]
- **Crea:** `ryzhuk_os/motore/forge_adattatori/github.py`, `tests/motore/test_forge_github.py`.
- **Tocca:** collegamento a `ryzhuk_os/project_intelligence/github.py` (esiste dopo PG10: dipendenza da collegare).
- **Test prima:** trasporto finto `gh`; push e PR solo su `tappa/*`; token solo da `StoreSecretBroker`; esito CI in `EsitoCI`.
- **Accettazione:** criteri 32 e 38 (GitHub). **Dipende da** MZ4a, PG10 (`gh`: già approvato).

### MZ4c — `decidi_unione`, `unisci`, elenco protetto, anti «verde ad arte» (Opus)  [spec figlio]
- **Crea:** `ryzhuk_os/motore/unisci.py` (`decidi_unione(checks, revisione, diff) -> Decisione`), `motore/protetti.py`
  (costante dei percorsi, spec 3.6), `tests/motore/test_unisci.py`, `test_protetti.py`, `test_verde_ad_arte.py`.
- **Tocca:** `ryzhuk_os/motore/forge.py` (aggiunge `Forge.aggiorna_branch(tappa)`: merge di `main` nel branch, mai `push --force`; file protetto da 3.6, revisione indipendente), `ryzhuk_os/weave_ibct.py` (esiste; `IbctBook.classify` a :595, `API_OVERLAP` da `weave_rules.py`; solo lettura per il controllo «file toccati ⊆ dichiarati»), `scripts/controlli_pr.py` come modello (non si modifica; altrimenti revisione indipendente obbligatoria, `AGENTS.md`), `ryzhuk_os/permissions.py` (permesso `unione`).
- **Test prima:** `test_aggiorna_branch_conflitti` (43: merge di `main` prima di `decidi_unione`; con conflitto nasce la tappa figlia «risolvi conflitto»; dopo 2 tentativi domanda tecnica alla regia, mai al capo; file non dichiarato = unione automatica bloccata); unione automatica solo con le quattro condizioni della spec (CI tutta verde, revisione senza difetti ALTA, diff fuori dai protetti, tetto di spesa rispettato; il branch `tappa/*` è una quinta condizione, non una delle quattro); `test_decidi_unione` (18); rosso di infrastruttura rilanciato e non contato in `rossi_uguali_max` (48);
  test cancellati, conteggio che cala, nuovi `skip`/`xfail`, soglia abbassata = blocco (criterio 31); `--no-verify` non esposto.
- **Accettazione:** criteri 18, 19, 25, 31, 43 e 48 (decisione 9). **Dipende da** MZ4b.

### MZ4e — Guardie dei comandi vietati come regole del catalogo (Opus)
- **Tocca:** `ryzhuk_os/tool_catalog.py`, `ryzhuk_os/gate.py` (estensione, non aggiramento); **crea** `tests/motore/test_guardie.py`.
- **Test prima:** l'elenco di `.claude/hooks/bash_guard.py` e `stop_guard.py` (`--no-verify`, `reset --hard`, push su `main`) rifiutato dal catalogo.
- **Accettazione:** criterio 20. **Dipende da** MZ4c.

### MZ4d — Ripresa dopo il riavvio (Opus)
- **Tocca:** `ryzhuk_os/durable_execution.py` (crea `motore.recover()` senza gestore: il gestore è di AS7b, che dipende da MZ4d, quindi nessun ciclo), `ryzhuk_os/mission.py` (`resume`), `ryzhuk_os/long_running_runtime.py` (`ResumePacket`); **crea** `ryzhuk_os/motore/ripresa.py` (`recover(store, motore)`, esposta come `motore.recover()`, senza gestore; AS7b la chiama da `requeue_on_boot(store, motore)`) e `tests/motore/test_ripresa.py`.
- **Test prima:** le prove di ripresa che oggi falliscono (`docs/STATO-SVILUPPO.md`) diventano il rosso di partenza; poi un Progetto-run con tappa in corso riparte dopo il riavvio senza duplicare PR (idempotenza).
- **Accettazione:** criteri 22 e 42 (riavvio simulato verso `motore.recover()`; il ciclo del gestore e la voce di Windows si chiudono con AS7b). **Dipende da** MZ0b; **dopo l'unione di MZ0b** (stesso `durable.py`).

### MZ5 — Esecuzione di una tappa (Opus) †  [spec figlio]
- **Crea:** `ryzhuk_os/motore/plugin/esegui_tappa.py`, `motore/correzione.py` (impronta del rosso, contatori in `stage_runs`),
  `motore/spesa.py` (tetto 1 € per tappa, finestre d'uso), `tests/fakes/fake_agent_executor.py`, test omonimi; **crea la porta `AmbienteSessioni`** (adatta i servizi di AS4a/AS4b; la usano MZ5 e MZ7; posizione nello spec figlio).
- **Tocca:** `ryzhuk_os/execution_engine.py` (via `AgentExecutor`), `ryzhuk_os/lead_agent.py` solo per collegare, `cost_governor.py`/`gate.py` (estensione), `motore/registro.py` e `feature_flags.py` (condivisi dei plugin).
- **Test prima:** 2 rossi con la stessa impronta = stop con rapporto; 2 giri senza progresso = stop; tetto di tappa e mensile rispettati;
  prompt filtrati da `egress.outbound` (34); consenso del capo per ogni sessione CLI (35); `pip install` rifiutato dal proxy = una sola domanda con pacchetto e host, alternativa nel ledger (45); esiti scritti in `esempi_motore`.
- **Accettazione:** criteri 21, 23, 34, 35, 45 (L5, con MZ3b), 49. **Dipende da** MZ4c, MZ4d, MZ4e e dal piano ambienti (AS4a, AS4b: tappe da collegare). Tocca file caldi: in serie.

### MZ5a — Assegnazione agente-modello (Sonnet)
- **Crea:** `ryzhuk_os/motore/assegnazione.py` (scelta e sostituzione, L7, L1, L4), `tests/motore/test_assegnazione.py`, `tests/motore/test_quota_ripiego.py`.
- **Test prima:** tappe a rischio alto = Opus, coppia senza consenso A10 o in quota esaurita mai scelta (47); «usage limit reached» = seconda coppia della catena, una sola domanda senza catena (41).
- **Accettazione:** criteri 41 e 47. **Dipende da** MZ5 e da PC2 (spec Provider-cloud, da collegare: legge `provider.catena_ripiego`).

### MZ6a — Revisione minima del diff (Sonnet) †
- **Crea:** `ryzhuk_os/motore/plugin/revisione.py`, `tests/motore/test_revisione.py`; **tocca** `motore/registro.py` e `feature_flags.py` (condivisi dei plugin).
- **Test prima:** revisore = altra sessione e altro ruolo (`assert_distinct_roles`, `governor.py:100`); riceve solo diff, spec, criteri; al massimo 2 giri
  (`motore.giri_revisione_max`), poi domanda al capo.
- **Accettazione:** criterio 24 (ruolo distinto, solo diff/spec/criteri, tetto giri). **Dipende da** MZ5.

### MZ6 — Critico fresco delle spec, `Revisione` tipizzata (Sonnet) †  [spec figlio]
- **Crea:** `ryzhuk_os/motore/plugin/critico_spec.py`, `tests/motore/test_critico_spec.py`; **tocca** `motore/registro.py` e `feature_flags.py` (condivisi dei plugin). Tetto 3 giri (`motore.giri_critica_max`), al terzo con difetti aperti scrive al capo.
- **Test prima:** critico fresco senza la conversazione dell'autore; `Revisione` valida contro lo schema; al terzo giro con difetti aperti il motore si ferma e scrive al capo; un solo giro mirato dopo (decisione 10).
- **Accettazione:** criteri 4 (tipo `Revisione`) e 24 (tetto giri). **Dipende da** MZ6a.

### MZ7 — Rilascio e chiusura, «fine pulita» (Sonnet) †
- **Crea:** `ryzhuk_os/motore/plugin/chiusura.py`, `motore/documenti.py` (roadmap, registro errori dallo store), `tests/motore/test_chiusura.py`,
  `tests/motore/test_progetto_finto.py` (prova A-Z, criterio 28).
- **Tocca:** `ryzhuk_os/release_plane.py` (collegamento), `ryzhuk_os/failure_memory.py` (lettura), `motore/registro.py` e `feature_flags.py` (condivisi dei plugin).
- **Test prima:** a fine run `main` = `origin/main`, nessun branch/worktree; progetto finto dall'idea a `human_approval` con CI finta (l'allegato si fa a mano nell'MVP).
- **Accettazione:** criteri 26, 28, 50 e «fine pulita»; **chiude l'MVP**. Riunisce `errori-mz.md` in `errori.md` (`python -I scripts/riunisci_errori.py`). **Dipende da** MZ5 e AS6, AS7a, AS7b (piano ambienti, da collegare).

### Dopo l'MVP
- **MZ8 Collaudo nel browser (Sonnet) † [spec figlio]:** `motore/plugin/collaudo.py`, `registro.py`/`feature_flags.py` (condivisi dei plugin), scenari salvati, tracce e schermate come prove, un solo test `browser` fuori dalla CI. Dipende da MZ7. Installazione dei browser: ok del capo.
- **MZ9 Vista del capo e `/api/motore` (Sonnet) [spec figlio]:** logica in `ryzhuk_os/motore/rotte.py`, ma i `@route` stanno in `server.py` (`verify_contract_registry.py` legge i `@route` solo da lì), `ryzhuk_os/web/` (sezione nuova); aggiorna `contract-registry.md` per le rotte. Dipende da MZ1, MZ5, S15b; in serie con S15b e PG.
- **MZ10 Auto-miglioramento (Sonnet) †:** `motore/plugin/retrospettiva.py`, `registro.py`/`feature_flags.py` (condivisi dei plugin), `docs/adr/` (modello MADR riscritto, provenienza in `THIRD_PARTY_NOTICES.md`); usa `ImprovementLoop.propose`. Una regola senza controllo resta «proposta» (criterio 27). Dipende da MZ7.
- **MZ11 Sviluppo di sé (Opus) [spec figlio]:** applica `protetti.py` ai progetti «Ryzhuk OS»; diff sui protetti = ok del capo sempre. Dipende da MZ6, MZ10.
- **MZ12 Plugin esterni e catalogo (Sonnet) † [spec figlio]:** criteri 36 e 37; `motore/plugin_esterni.py`, `registro.py`/`feature_flags.py` (condivisi dei plugin), `motore/catalogo.py`, `schemas/motore/catalogo_plugin.json`; `entry_points(group="ryzhuk_os.motore")`, stato «scoperto» fino all'ok, riuso del percorso di `skill_plugin_manager.py`. Dipende da MZ0a, MZ7.
- **MZ4f / MZ4g / MZ4h Forge Gitea+Forgejo, GitLab, Bitbucket (Sonnet):** un file di adattatore ciascuno in `forge_adattatori/` più test (criterio 38, un parametro ciascuno), trasporto HTTP da `safe_http.py` e testi filtrati da `egress.outbound`; in parallelo fra loro (file disgiunti). Dipendono da MZ4b.
- **MZ13 DSPy (Opus) [spec figlio]:** esportazione esempi, metrica (domande risparmiate senza correzioni), ottimizzazione dei prompt. **Chiede l'ok del capo per la dipendenza.** Dipende da MZ5, MZ9.

## Registro di avanzamento
| Tappa | PR | Stato | Token | Durata |
|---|---|---|---|---|
| MZ0a | #68 | unita (d50223f) | 595k | 51 min |
| MZ0b | #70 | unita (6385a59) | 490k | 69 min |
| MZ1 | | da fare (serve spec figlio) | | |
| MZ2 | | da fare (serve spec figlio) | | |
| MZ3 | | da fare (serve spec figlio) | | |
| MZ3b | | da fare | | |
| MZ4a | | da fare (serve spec figlio, PG4) | | |
| MZ4b | | da fare (serve PG10) | | |
| MZ4c | | da fare | | |
| MZ4e | | da fare | | |
| MZ4d | | da fare | | |
| MZ5 | | da fare (serve AS4a, AS4b) | | |
| MZ5a | | da fare (serve PC2) | | |
| MZ6a | | da fare | | |
| MZ6 | | da fare | | |
| MZ7 | | da fare (serve AS6, AS7a, AS7b) | | |
| MZ8 | | dopo l'MVP | | |
| MZ9 | | dopo l'MVP (serve S15b) | | |
| MZ10 | | dopo l'MVP | | |
| MZ11 | | dopo l'MVP | | |
| MZ12 | | dopo l'MVP | | |
| MZ4f | | dopo l'MVP | | |
| MZ4g | | dopo l'MVP | | |
| MZ4h | | dopo l'MVP | | |
| MZ13 | | dopo l'MVP (ok DSPy) | | |

## Rischi aperti
1. **Catena lunga:** 15 tappe prima del primo vero uso; le attese su PG4, PG10, AS4a/b, AS6/AS7a/AS7b, PC2 e S15b possono fermare MZ4a, MZ4b, MZ5, MZ5a, MZ7, MZ9. La regia le controlla a ogni onda.
2. **`durable.py` è un file protetto e caldo:** MZ0b e MZ4d lo toccano; serve revisione indipendente e un ordine stretto.
3. **Ripresa dopo riavvio:** oggi con prove che falliscono (STATO-SVILUPPO); se MZ4d scopre una causa grande, si divide in due PR.
4. **Nessuna prova con modello vero fino alla fine** (decisione 8): rischio che il motore giri solo con i finti; il collaudo reale è a motore finito.
5. **Spec figli non scritti:** ogni tappa con sigla propria aspetta domande e ok del capo; la regia li prepara con un'onda di anticipo.
6. **Piani gemelli** (ambienti, Provider-cloud) non ancora uniti: i collegamenti sono nomi di tappa, da verificare quando i piani sono in `main`.
7. **Righe della spec a `282aa98`:** possono essersi mosse; ogni tappa riverifica con grep.
8. **Fonti non lette:** `soddisfazione.py`, `autocritica.py`, `limiti.py` (fuori repo); si leggono prima di copiarli.
