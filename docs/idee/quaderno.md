# Quaderno delle idee e delle decisioni

Idee, decisioni del capo e domande aperte delle conversazioni di progettazione. Si legge prima di proporre. Ogni
voce ha la data; le decisioni che cambiano una regola vanno anche in `AGENTS.md`.

## Decisioni
- **11/12/2026, il capo:** 22.1 il repo resta pubblico per ora; 23.1 le cinque contraddizioni A-E della scheda `docs/superpowers/plans/2026-12-11-decisioni-spec-chat-mappa.md` (punti 1-5) sono approvate come proposte: A e B unite con la PR #86, C, D ed E nella PR #94 con un solo giro; 24.1 spec MZ1 approvata, con la regola: sui temi riservati al capo Carlo chiede sempre, anche se già deciso in passato; 25.1 la pulizia dei worktree rimasti la fa il capo.
- **11/12/2026, il capo: codice nel cloud.** Il codice si fa nel cloud con `scripts/lancia-cloud.ps1` e il PC resta libero: al massimo un subagent locale alla volta. Regola in `AGENTS.md`, fase «Esecuzione».
- **11/12/2026, il capo:** 17.1 spec chat rapida e mappa approvate (PR #59); 18.1 i segreti dei vecchi ganci si svuotano una sola volta all'avvio, solo la colonna `secret`, senza DROP; 19.1 tutti i passaggi di stato mancanti si aggiungono alla spec ambienti.
- **10/12/2026:** domanda 16.1 assunta da Carlo per silenzio (fixer + critico delta sulla #59).
- **10/12/2026:** PR #59, falla del registro firmato chiusa nella spec con fixer e critica completa (domanda 14.2).
- **10/12/2026:** perimetro non congelato, le idee nuove entrano subito (domanda 15.2).
- **10/12/2026:** ganci in uscita tolti (domanda 12.1); la tabella resta nei DB vecchi, non letta.
- **10/12/2026:** velocità e token, regole in `processo-di-lavoro.md` e `checklist-spec.md`.
- **10/12/2026 — Provider e cloud, lacune chiuse (spec da approvare):** C1 = 1 e 2 (macchine o container remoti
  gestiti come gli ambienti locali **e** account cloud completi via OpenTofu); C2 = 1 (tetto di spesa cloud separato, 0 €
  finché il capo non lo alza dal pannello). Regola: **ogni «manca» elencato diventa subito progetto disegnato**; le dieci
  lacune L1-L10 del ciclo A-Z sono chiuse nelle spec Motore e Ambienti-sessioni. Spec:
  `docs/superpowers/specs/2026-12-10-provider-cloud-design.md`.
- **10/12/2026 — Ambienti di lavoro e sessioni degli agenti (spec da approvare):** A1 il controllo ce l'hanno il capo
  dalla plancia e una regia AI con le stesse API, sempre da permessi, gate e registro; B1 un ambiente è cartella del
  progetto + `git worktree` vero + contenitore Docker o recinto + strumenti, segreti e permessi; C1 le sessioni sono di
  agenti interni ed esterni (Claude Code, Codex, Cline, Goose, OpenHands), con avvio, terminale dal vivo, pausa e
  ripresa, stop, stato e costi. Spec: `docs/superpowers/specs/2026-12-10-ambienti-sessioni-design.md`.
- **10/12/2026 — Motore del progetto A-Z:** spec madre dedicato (scelta 1 del capo), costruito sopra Progetti e Ambienti-sessioni; da approvare.
- **10/12/2026 — Collaudo solo a progetto finito:** la prova reale della plancia sui flussi nuovi si fa una volta, a
  progetto terminato, non a fine di ogni blocco; nei blocchi bastano CI verde e test di contratto.
- **10/12/2026 — Domanda senza risposta per 1 ora:** la regia la scrive in testo con opzioni numerate, lancia un timer a +1 ora e, allo scatto, decide come il capo (da confermare) e prosegue in modalità notte; restano esclusi segreti, cancellazioni, storia, dipendenze e cambi di regole. Regola in `docs/ottimizzazione/regia.md`.
- **08/12/2026 — Obiettivo: solo uso personale.** Niente vendita: `ROADMAP-PREZZO` non è più un obiettivo.
- **08/12/2026 — Traguardo «finito»:** nucleo (incarico dalla plancia, modello vero, approvazione delle modifiche,
  ferma/riprendi, costi) + agenti di codice esterni pilotati (Goose, Cline, OpenHands, Claude Code) + più agenti
  insieme + modelli locali. L'uso da telefono non fa parte del traguardo.
- **08/12/2026 — Uffici per siti e sportello clienti/preventivo: da eliminare.** Il codice si cancella solo con l'ok
  esplicito del capo su un elenco preciso di file.
- **08/12/2026 — Idee grandi tenute tutte** (Synapse/Weave, evoluzione, simulazioni, PC-telefono/schermo). Ordine:
  nucleo + Synapse/Weave insieme, poi le altre una alla volta con spec approvata.
- **08/12/2026 — Weave come da spec** (SPEC 002/003/005: fusione dello stesso file, live workspace, fusione
  semantica). Carlo aveva consigliato di ridurlo a worktree + `git merge` (costo: motore nostro da mantenere, valore
  non provato); il capo lo tiene. Il valore si misura con una prova contro worktree + git.
- **08/12/2026 — Prima missione vera:** modello via API, tetto di 10 € al mese.
- **08/12/2026 — Riuso «tutte e 4»:** si copia codice dentro Ryzhuk OS da agenti esterni (Goose, Cline, OpenHands),
  Mission Control, SearchJob e Weave, invece di usarli solo come programmi esterni. Costo detto: Rust e TypeScript
  vanno riscritti, la manutenzione è nostra, la licenza si verifica pezzo per pezzo (`THIRD_PARTY_NOTICES`). Ogni
  pezzo ha una mappa C/R/E (copia, riscrivi, esterno).
- **08/12/2026 — Chi approva:** come nell'altro progetto, il capo approva idea, spec e prodotto; Carlo approva i
  piani di esecuzione (chiude la domanda aperta 2).
- **08/12/2026 — Allineamento del repo:** cancellati i branch già uniti in `main` (`ci-verde`, `metodo-carlo`,
  `assistant-program`, `grafica-g`, `codex/ryzhukos-premium-architecture-spec`), locali e su GitHub. `master`, la PR #1
  e `fix/codec-e-fstring` sono in analisi: si porta in `main` solo il buono.
- **08/12/2026 — Metodo di Carlo:** Ryzhuk OS adotta lo stesso flusso di lavoro dell'altro progetto del capo: sei
  fasi, sessione di regia con subagent nuovi in worktree, una PR per tappa, registro degli errori unico, hook
  pre-push, PC libero (le suite le esegue la CI). Le regole tecniche di `.clinerules/` restano valide.
- **08/12/2026 — Repo locale sempre allineato a GitHub** (regola non negoziabile in `AGENTS.md`): a fine di ogni
  lavoro `main` locale coincide con `origin/main`; restano solo i branch e i worktree dei lavori in corso.
  `scripts/stato-lavori.sh` lo mostra.
- **08/11/2026 — Prima il piano, poi il consenso** (dalla memoria del progetto): nessun lavoro parte senza un piano
  verificato e un sì esplicito. Superata dalla decisione «Chi approva» dell'08/12: il sì sui piani di
  esecuzione lo dà Carlo, al capo restano idea, spec e prodotto.
- **08/12/2026 — Plancia della squadra, spec approvato** (`docs/superpowers/specs/2026-12-08-plancia-squadra-design.md`):
  - dipendenze nuove: sì a tutti (Weave v0.7.1, ccusage, Codex/Gemini/Copilot CLI, `@codemirror/merge`, SortableJS,
    uPlot), con licenza e provenienza annotate;
  - bacheca privata a due canali: `private_to_owner` (il capo-squadra non vede né contenuto né conteggio) e
    `private_to_lead`;
  - cloud: niente server per ora (0 €), **superato il 10/12/2026**: ora è progettato (macchine remote e account via
    OpenTofu, tetto cloud separato a 0 € finché il capo non lo alza), vedi
    `docs/superpowers/specs/2026-12-10-provider-cloud-design.md`; criterio 18 chiuso con l'esecutore finto, prova reale
    alla tappa «cloud-2».
- **08/12/2026 — Licenze:** RyzhukOS è solo per uso personale e non sarà distribuito, venduto o ceduto. Codice GPL,
  AGPL o senza licenza ammesso; la provenienza si annota sempre (`# Adattato da` e `THIRD_PARTY_NOTICES.md`). Se l'uso
  cambia, quei pezzi vanno riscritti.
- **08/12/2026 — Piano «Plancia della squadra» approvato** (`docs/superpowers/plans/2026-12-08-plancia-squadra.md`), con
  queste decisioni del capo:
  - dipendenze nuove: sì a Tree-sitter (S09) e a un bundler esbuild o rollup, solo per la build (S15a), con licenza e
    provenienza annotate;
  - Uffici: sì all'elenco della sez. 3 del piano (cancellazione in S23 e S24);
  - sì a riscrivere `.clinerules/20-frontend-parity.md:19` per cancellare `web_quality.py` e
    `tests/test_web_quality.py` (S24);
  - «Mission Control» è `builderz-labs/mission-control` (MIT): S11 lo legge insieme a SearchJob.
- **09/12/2026 — Potatura del nucleo (turno P):** ok del capo a togliere 26 moduli doppioni o senza uso, con i loro test
  (PR #22); tenuti `structured` (lo adatta S14a) e `recovery_reuse` (lo adatta S20). Il codice delle idee grandi
  (simulazioni, evoluzione, PC-telefono, calcolo remoto, segreti) resta fino alla loro spec. Secondo giro rotta per rotta:
  studio in `docs/riuso/potatura-giro-2.md`; la cancellazione la decide il capo.
- **09/12/2026 — Potatura, giro 2 (decisioni del capo):** (1) dal giro 2 non si toglie nessun modulo: `team_dev` e
  `role_eval` sono idee grandi («evoluzione» e «modelli locali»), gli altri 4 valgono poco. (2) Le 91 rotte mai
  chiamate si tolgono area per area dalla tappa che tocca l'area, con prova (grep dei chiamanti); le 24 d'ingresso
  esterno restano.
- **09/12/2026 — Decisioni di Carlo del T5:** (1) i campi di `squad-event` sono in snake_case; gli eventi SSE vecchi e
  `board-post` restano in camelCase finché la tappa che tocca la loro area non li migra. (2) Il debito §12.5
  (`record_test_run(executor=...)`) si chiude in S10b. (3) Due tappe «debiti T5» prima di S22: sigillare
  `event_hooks.secret` in `store.py` e mascherare l'URL in `GET /api/events/hooks`; mettere lo schema `squad-event`
  nel pacchetto (`package-data` o dentro `ryzhuk_os/`). (4) `scripts/commit.sh` spinge a ogni commit, contro la regola
  «meno push»: errore 58 scritto, correzione proposta in `docs/ottimizzazione/t6.md` ma non applicata.

- **09/12/2026 — Area «Progetti»: spec approvato** (`docs/superpowers/specs/2026-12-09-progetti-design.md`, uscite in
  `docs/superpowers/specs/2026-12-09-progetti-uscite.md`). Richiesta del capo: riprendere lo sviluppo di progetti
  iniziati da altri, da un'area dove scegliere un progetto noto o collegare un repo GitHub o una cartella locale.
  Decisioni:
  - mappa del progetto nostra più un agente esterno per l'approfondimento;
  - copia locale dei repo GitHub in una cartella dell'utente, fuori dalla plancia;
  - PR solo con l'ok del capo;
  - le regole degli autori (`AGENTS.md`, `CLAUDE.md` e simili) si mostrano al capo, che decide;
  - i comandi dei progetti altrui chiedono l'ok ogni volta, con comando e recinto davanti;
  - «Approfondisci» (a pagamento) solo a pulsante, con la stima del costo;
  - `gh` e `tree-sitter-language-pack` approvati;
  - recinto anticipato: PG0a nel turno subito dopo T6 (piano, sez. 2ter).
- **09/12/2026 — Nuova plancia (grafica):** decisioni in breve (dettaglio nello spec della plancia).
  - Stile sala controllo scura (fondo ~#0B0F14, accento ciano, pannelli in vetro); prima un prototipo cliccabile.
  - Scheletro nuovo in un blocco dedicato prima di T10; framework moderno (Svelte o React) con build, dipendenze approvate.
  - Priorità: ordine e comprensione immediata prima dell'effetto «wow»; struttura ispirata ai migliori prodotti.
  - Editor live = codice + anteprima in tempo reale + differenze da approvare (assunto di Carlo, «dimmi se no»).
  - Decisioni di Carlo «dimmi se no»: le regole d'ordine restano 11 (si aggiunge la 11, la 7 resta); schema
    OpenHands/Devin (chat a sinistra, schede Codice | Anteprima | Terminale | Modifiche | Piano a destra); si parte da
    OpenHands (MIT: React 19, Tailwind 4, Monaco, xterm), con rimpiazzo di HeroUI, zustand e react-query o ok del capo;
    `@codemirror/merge` 6.13.0 va nell'elenco delle dipendenze da far approvare.
- **09/12/2026 — Più squadre in parallelo:** il capo vuole completare un progetto nel minor tempo e con qualità
  altissima, con più squadre insieme (frontend, backend, grafica, animazioni…) e agenti che uniscono i pezzi; la
  considera «forse la cosa più importante». Scelte: (1) prima i contratti, scritti da una squadra di architetti;
  (2) unione continua, pezzo per pezzo, con test di contratto, Weave e CI; (3) il piano mostra 2 o 3 ritmi (1, 2 o 4
  squadre) con tempo e costo, il capo sceglie per progetto; (4) spec in scrittura, allarga la sez. 6bis dello spec
  della plancia; tappe dopo S19, con «Progetti».
- **10/12/2026: il capo approva il prototipo v7 della plancia**, schede dell'Editor comprese (Lavoro · Modifiche · Piano); 8/10 dal critico; difetti noti in `docs/plancia/requisiti-dal-prototipo.md`.
- **10/12/2026, il capo: licenze mai un limite.** Ryzhuk OS è solo per uso personale; qualunque materiale si importa e si rende funzionante; per le licenze restrittive Carlo dice al capo di contattare l'autore. Regola in `AGENTS.md`, «Riuso».
- **10/12/2026, il capo: cancellazione dei branch.** I branch già uniti (o con contenuto già su `main`, verificato) Carlo li cancella da solo a fine lavoro; quelli non uniti mai da solo: arrivati a 10, un messaggio al capo con l'elenco e un comando unico.
- **10/12/2026, il capo: nessun login.** Clic su `Avvia.cmd` e la plancia si apre; chiave automatica invisibile (stile Jupyter); via SSO e nome e password.
- **10/12/2026, il capo: cloud (5a-5e).** (5a) Hetzner è il primo cloud. (5b) Una macchina dura al massimo 4 ore di default. (5c) Ordine dei provider: Hetzner → RunPod → Vast. (5d) Un tetto di spesa per ogni provider, chiave `cloud.provider_cap_eur.<provider>`. (5e) La funzione va portata dentro Ryzhuk OS: Libcloud non ha driver per Hetzner, RunPod e Vast, quindi si scrivono adattatori REST nostri in `ryzhuk_os/compute/adapters/cloud/` che passano da `egress.outbound`; si copiano `retry.py` e il driver DigitalOcean di Libcloud e le parti utili degli SDK ufficiali; OpenTofu resta un processo esterno. Spec nella PR #58, non ancora unita.
- **10/12/2026, il capo: chat rapida (Q1-Q4).** (Q1) Pannello flottante nella plancia con scorciatoia da tastiera e zero dipendenze. (Q2) Legge tutto e agisce solo dopo l'ok del capo; legge sessioni e agenti in modo passivo, senza fermarli né farsi notare. (Q3) Le chat si salvano alla chiusura e si consultano per intero, in una lista con data, ora e dati. (Q4) La spesa conta nel tetto API comune di 10 €, con un contatore suo. Spec nella PR #59, non ancora unita.
- **10/12/2026, il capo: stile grafico della plancia.** Hi-tech professionale, tema scuro con colori chiari a contrasto; effetti visivi solo se legati a un'azione o a un dato, mai luci senza motivo. Anteprima della mappa delle connessioni, v3: spunti da Netflix Vizceral (particelle), Kiali (errore come rombo, soglie) e Grafana (anello segmentato, zoom); uscita viola `#C4B5FD`, entrata ciano, degradato `#FFB949`, errore rosso.

- **10/12/2026 — Anteprima mappa v3 approvata** («molto meglio così»): il suo stile è requisito della spec.
- **10/12/2026 — Docker, progetto mai montato in scrittura (T6bis):** ogni agente lavora in una copia separata (worktree); **l'unione la fa un altro agente, mai il capo**. Disegno di Carlo: l'agente unificatore unisce solo dopo revisione indipendente e CI verde; se il diff tocca file che l'host esegue (`.bat`/`.cmd`, `conftest.py`, hook e config di git, `.gemini/`, `.claude/`, `node_modules/.bin`, `pyproject.toml`) serve un secondo revisore indipendente. T6bis decisa.
- **10/12/2026 — Chi approva i piani:** Carlo, da solo (conferma del capo). Al capo restano idea, spec e prodotto.
- **10/12/2026 — Chat rapida con modello remoto:** legge sempre tutto (opzione B); ciò che legge va al fornitore. Giro mirato sulla PR #59 sì; PR #58 da unire.

## Domande aperte
- ~~**(11/12/2026, AS0) Passaggi di stato mancanti nella spec ambienti**~~ **Chiusa (11/12/2026, 19.1): si aggiungono tutti**,
  prima di AS1 e AS4a: `creating→broken`, `broken→archived`, `starting→failed`, `queued→closed`, `paused→queued` e lo
  stato «quota esaurita» della regola R8.
- ~~**(10/12/2026) Ok del capo a unire la PR #58**~~ **Chiusa (10/12/2026, ore 17:55): sì, da unire.**
- ~~**(10/12/2026) Giro mirato sulla PR #59**~~ **Chiusa (10/12/2026, ore 17:55): sì, giro mirato (fuga di `Gate.waiting()`, Public Suffix List).**
- ~~**(10/12/2026) Domanda A/B/C sulle letture della chat rapida con un modello remoto**~~ **Chiusa (10/12/2026, ore 17:55): opzione B, legge sempre tutto.** Costo detto: ciò che legge va al fornitore.
- **(10/12/2026) Idea del capo: la regia apre terminali e li comanda.** L'agente che parla con il capo e distribuisce il lavoro avvia agenti su un terminale scelto da lui (cmd, PowerShell, pwsh, WSL), ci scrive e lo legge direttamente; i limiti li decide il capo (cade il tetto fisso «chiedi» su `sessioni_input` della spec #50). Esiste già: PTY in `terminal.py` e `terminal_sessions.py`. Mancano la scelta della shell e lo strumento di lettura per la regia. **Deciso dal capo (10/12/2026): dentro la spec #50**, con un giro mirato del fixer.
- **(10/12/2026, PG0b) Deviazione su `redact`, da confermare:** `outbound` toglie sempre segreti letterali, valori dei file sensibili e credenziali dalla forma (Bearer, X-Hub-Token); PII ed esadecimali solo con `redazione_pii` accesa (spec 7.4). Deciso da Carlo per assenza del capo. Motivo: con `redact` sempre attivo lo sha256 di `leggi_file` diventava `TOKEN-RIMOSSO`, `scrivi_file` falliva, e date, SHA di git ed email negli argomenti MCP venivano rotti.
  **Confermata da Carlo (10/12/2026, regola dell'ora): si tiene così (consigliata).** Deciso da Carlo per assenza del capo. **Confermata dal capo (10/12/2026).**
- **(10/12/2026, PG0b) Limite noto, fatto con la PR #54:** con `redazione_pii` accesa anche lo sha256 di `leggi_file` viene mascherato e `scrivi_file` sui file esistenti fallisce. Proposta: escludere dalla PII gli esadecimali lunghi, oppure far mandare a `leggi_file` lo sha in una forma non toccata.
  **Deciso (10/12/2026): è un difetto da correggere escludendo dalla PII gli hash (esadecimali lunghi) (consigliata).** Deciso da Carlo per assenza del capo. **Confermata dal capo (10/12/2026).** **Fatto, PR #54** (PG0c-1). Regola finale: con `redazione_pii` accesa esce intero solo un digest di 64 caratteri esadecimali subito dopo un'etichetta sha256 (`sha256`, `sha256_atteso`, `sha-256`, con `:` o `=`): lista permessa; il resto resta mascherato (`guardrails.redact_personal`). Limiti aperti: (a) un digest MAIUSCOLO etichettato e seguito da cifre può lasciare uscire un frammento (caso da laboratorio); (b) la regex delle email in `guardrails.py` ha costo quadratico sui testi lunghi senza `@` (preesistente; proposta: limitare le ripetizioni).
- **(10/12/2026, PG0b) Google SSO, fatto con la PR #53:** con la regola «stesso host» (#44) il login Google si rompe, perché l'emittente è accounts.google.com e il token sta su oauth2.googleapis.com. Proposta fuori spec: un'impostazione `RYZHUK_OS_OIDC_TOKEN_HOST`. Serve la decisione del capo.
  **Deciso (10/12/2026): `sso.exchange` accetta il `token_endpoint` pubblicato dalla discovery dell'emittente; `RYZHUK_OS_OIDC_TOKEN_HOST` solo come riserva (consigliata).** Deciso da Carlo per assenza del capo, da confermare. **Fatto, PR #53** (PG0c-2, `sso.token_endpoint_for`). Limiti aperti: (c) `sso.verify_id_token` confronta `iss` alla lettera, mentre Google documenta anche la forma senza `https://`; (d) il login Google vero non è ancora provato (collaudo a progetto finito).
  **Superata dal capo (10/12/2026): nessun login.** «Voglio cliccare per aprire il software e basta»: si tolgono SSO e login con nome e password; `Avvia.cmd` passa al browser una chiave automatica invisibile (come Jupyter).
- **(10/12/2026, PG0b) Dipendenze mancanti:** 12 librerie sono importate ma mancano in `pyproject.toml` (elenco `FUORI_PYPROJECT` in `tests/test_egress_choke.py`). Si aggiungono come dipendenze dichiarate o si tolgono gli import? Serve l'ok del capo.
  Proposta di Carlo: restano facoltative. **Deciso dal capo (10/12/2026): si aggiungono tutte e 12 a `pyproject.toml`** (ok alle 12 dipendenze).
- **(10/12/2026, S14b) Token del pannello:** la separazione pannello/agenti non regge contro un processo locale ostile con shell sull'host (Sec-Fetch-Dest falsificabile; cookie non legati alla porta). Correzione proposta: abbinamento una tantum con un codice mostrato in console o nella tray. Cambia la spec: decide il capo.
  **Deciso (10/12/2026): opzione 1, abbinamento con codice (consigliata).** Deciso da Carlo per assenza del capo, da confermare. Scartate: 2 lasciare il limite documentato, 3 rimandare a PG0b. Tappa da fare dopo PG0b (che tocca `server.py`), prima di esporre il pannello fuori da 127.0.0.1.
  **Superata dal capo (10/12/2026):** niente codice da digitare; la chiave automatica invisibile di `Avvia.cmd` fa da abbinamento e assorbe S14c.
- **(10/12/2026) Branch remoti `s14b-fix` e `s09-fix`:** verificato da Carlo che tutto il loro contenuto è già su `main` (PR #33, #35, #43; limite noto in `squad_panel.py:12`). Si cancellano con la regola sotto.
- **(10/12/2026) Spec in attesa del capo:** ambienti di lavoro e sessioni (PR #50, 12 domande nella sezione 12; la 12 conferma l'idea A1, B1, C1) e motore del progetto dalla A alla Z (PR #51, domande nella sezione 8 più il controllo finale). Sono spec: la regola dell'ora non vale, decide solo il capo.
  **Risposte del capo date il 10/12/2026 (25 domande) e scritte nelle spec** (commit fa79112 e 9a5df1b, con gli emendamenti alla spec Progetti per `tappa/*`). Restano il critico sulle parti cambiate, l'unione e il piano.
- **(09/12/2026, S02) Prezzo vero di FIM ed embedding:** `deepseek-chat` (FIM) e `text-embedding-3-small` (embedding) non hanno un prezzo nel calendario prezzi, quindi contano la stima pessimistica. Serve il prezzo vero da inserire nel calendario.
- **(09/12/2026, S02) Buchi ancora aperti** in `PENDING` di `tests/test_architecture_costs.py`: `assistant_adapter.py` (`providers.run`) e `cloud_bridge.py` (gateway LiteLLM, chiude S21).
- **(09/12/2026, S03) Creare squadre:** la tappa che aggiunge la rotta per creare o modificare squadre deve chiamare `squads.check_offered_models`; oggi nessuna rotta lo fa.
- **(09/12/2026, S03) Resto della PR #1** (`origin/integrazione-ricerca-fase-1`): rotte `/api/operating/handoffs*`, `_accept_chat_submission` in `server.py` e pannello consegne in `index.html`, per la tappa che tocca quei file (S14b o S13).
- **(09/12/2026, S11) Avvertenza sul riuso di SearchJob:** SearchJob richiede Python 3.14, quindi ogni pezzo C va riportato a 3.10. Due pezzi sono da NON copiare: «abbonamento = costo 0» (H12) e `_cost` che dà 0.0 a un modello senza prezzo (I12), contro la regola «sconosciuto non è zero».
- **(09/12/2026, T4) `room_chat` e il testo del capo:** passa agli specialisti il testo della chat del capo così com'è (lo spec dice: solo l'incarico derivato). È fuori da S12; per la tappa che tocca `hub`.
- **(09/12/2026, T4) `hub._call` e gli span:** salva nei span i primi 500 caratteri del prompt (oggi contiene solo la bacheca comune, ma ogni blocco nuovo di prompt finisce lì).
- **(09/12/2026, T4) `shared_output` vale False di base:** un chiamante futuro che manda l'uscita in un filo persistente (`room:`) deve ricordarsi di attivarlo. Per S14a/S13 e per il test d'architettura.
- **(09/12/2026, T4) Bacheca non collegata:** `server.py:264` crea `OrganizationCoordinator` senza `board=`, quindi oggi la bacheca non entra in nessun prompt in produzione. Da collegare (S14a/S13).
- **(09/12/2026, T4) Banali di S06 non corretti** (`weave_ibct.py`, `weave_gateway.py`): fine riga CRLF/LF misti riscrivono tutto il file; il ramo `expected_sha256` del gateway non verifica `base_text == current`; `approval_check` è chiamato prima del controllo di stato; `agent_id` non è normalizzato (strip); `current_text()` è riletto fuori dal `try` dopo la scrittura; l'fsync della cartella dopo `os.replace` dà REJECTED con «file intatto» ma il file è cambiato; l'id automatico `weave-tx-N` può collidere con id scelti. Per S07/S08.
- **(09/12/2026, I13) Limite della guardia di rete:** un singolo file lanciato con `python -m unittest tests.test_x` non ha la guardia (vale con pytest e con `unittest discover`).
- **(09/12/2026, T4) `mypy_baseline` nel pre-push:** non aggiunto, in locale supera 150 s (limite voluto 20 s). Da rivalutare se `mypy_baseline` diventa incrementale sui soli file toccati.
- **(09/12/2026, T5) snake_case contro camelCase:** i campi degli eventi della squadra sono in snake_case (spec
  sez. 6 e 9); gli eventi SSE vecchi e `board-post` usano camelCase. Da decidere prima di S14b. S14b ha usato snake_case per l’evento nuovo
  (`squad.agentStatus`); i vecchi eventi restano da allineare.
- **(09/12/2026, T5) Debito §12.5:** `IbctBook.verify` non sa chi ha eseguito i test, quindi un agente potrebbe
  attestare i propri. Da cablare in S08/S10b con `record_test_run(executor=...)`.
- **(09/12/2026, T5) Ganci in uscita (`GET /api/events/hooks`):** il capo (10/12/2026, ore 17:55) chiede una **valutazione approfondita prima di decidere**; resta aperta. Ripristinato come eccezione alla potatura: i ganci
  già salvati continuano a partire con `events.dispatch`. L'URL è in chiaro e `event_hooks.secret` non è sigillato in
  `store.py`: da sigillare o mascherare. `events.py` e `event_hooks` sono candidati a potatura (decisione del capo).
- **(09/12/2026, T5) Schema `squad-event` fuori dal pacchetto:** se l'installazione non è editabile lo schema non
  si trova; serve `package-data` in `pyproject.toml` (o lo schema dentro `ryzhuk_os/`).
- **(09/12/2026, T5) Tipi mypy già rossi su `local_simulation_runtime.py`:** preesistenti, rossi anche prima di S07.
  Da verificare se `tests_baseline` (`mypy_baseline`) li copre o se sono fuori dalla baseline.
- **(09/12/2026, T5) Test bloccato dalla guardia di rete:** `TestCodeHttp::test_completion_is_available_over_http`
  esce in rete (`api.deepseek.com`, `completion.fim_suggestions`) a file intero in locale; errore 48, da assegnare.
- **(09/12/2026, T5) `weave_ibct.py` diviso:** le regole sono in `weave_rules.py` (762 + 263 righe);
  `docs/architettura.md` aggiornato in questa chiusura.
- ~~**(09/12/2026, T6bis) Progetto montato in scrittura in Docker**~~ **Decisa il 10/12/2026 (vedi «Decisioni»): copia separata per agente, unione fatta da un agente unificatore.**
- **(09/12/2026, T6; fatto in S14b, resta la domanda del 10/12 qui sopra) Token proprio del pannello:** il token di `data/token.txt` è quello con
  cui lavora la plancia ed è lo stesso che si dà ai client MCP: non si distingue. Per questo «Approva piano» in chat
  vale (`from_owner`) per la sessione e per quel token, non per le chiavi API. Per una distinzione vera il pannello
  avrebbe un token suo; consigliato farlo in S14b (insieme al pulsante «Approva piano» con `planHash`). Se non si fa,
  chi ha il token può approvare comunque dalla rotta della Inbox: il rischio non cresce, ma la regola «solo il capo»
  non è dimostrabile.
- **(09/12/2026, PG0a) Limiti del recinto degli agenti** (`ryzhuk_os/enclosure.py`; prova in
  `tests/test_recinto.py`):
  - la barriera vera c'è solo con Docker acceso: i comandi scelti da un modello girano nel contenitore, con montata
    solo la cartella di lavoro. Con Docker spento ogni comando chiede il sì del capo (permesso `fuori_recinto`, di
    base «chiede»); se il capo lo accende, i comandi girano con i suoi permessi e possono leggere `data/`;
  - una CLI aggiunta dal capo (agente `terminal` senza `createdBy`) gira fuori dal contenitore: le si toglie la
    plancia come cartella, ma con un percorso assoluto legge ancora `data/fernet.key`
    (`test_limite_una_cli_del_capo_non_claude_legge_ancora_con_percorso_assoluto`);
  - Claude Code riceve con `--settings` i deny `Read`/`Edit` su `data/**` e sulla radice della plancia. Per la
    documentazione ufficiale (https://code.claude.com/docs/en/permissions.md) quei deny non fermano un sottoprocesso
    (uno script Python o Node che apre il file da sé): serve il sandbox di Claude Code o Docker;
  - «comandi» (B10, `run_commands`) con `shellCwd` sulla radice resta fuori da PG0a: `cat` consentito può leggere
    `data/`. Per la tappa che tocca `tools.py`;
  - `provider_executor.py` (`_run_terminal`, senza gate) è usato solo da `scripts/weave_real_provider_smoke.py`, non
    dalla plancia; se entra nella plancia deve passare dal recinto;
  - la cartella di lavoro non sta mai dentro la plancia né su un percorso di rete (`\\server`, `\\?\`); un modello
    lavora solo nella cartella del progetto o nella sua cartella vuota. Chi usa il repo di Ryzhuk OS come cartella
    del progetto ha gli agenti `terminal` nella cartella vuota per agente;
  - un comando oltre 2000 caratteri non si approva: si rifiuta, mai tagliato. Con Docker spento un agente scelto da
    un modello non può mettere `{prompt}` negli argomenti (il prompt arriva solo su stdin);
  - i file riservati si riconoscono anche nelle varianti di Windows (punto o spazio finale, `:flusso` NTFS, nome
    corto 8.3, collegamenti) con l'unica lettura per i modelli `files.read_for_model` (menzioni, missione, indice,
    completamento; niente FIM per un file riservato).
  - lancio sull'host (`enclosure.host_argv`): l'eseguibile si cerca solo nelle cartelle assolute del PATH (mai nella
    cartella di lavoro, anche `NoDefaultCurrentDirectoryInExePath=1` per i figli); un percorso relativo si rifiuta.
    `cmd` (`/d /s /c`) solo per `.bat`/`.cmd` trovati nel PATH o per `cmd` esplicito, e allora niente `{prompt}`
    negli argomenti né caratteri `& | < > ^ % "` o a capo. Claude Code del capo parte con `--setting-sources user`
    (https://code.claude.com/docs/en/cli-reference.md): ignora `.claude/settings.json` e `settings.local.json` del
    progetto, dove un modello potrebbe aver scritto hook; con `--strict-mcp-config` (`claude --help`: «Only use MCP
    servers from --mcp-config») ignora anche `.mcp.json` del progetto e i server MCP dell'utente: chi li vuole li
    passa nel comando con `--mcp-config <file>`;
  - anche il terminale degli agenti e quello del capo (`terminal.py`, ogni shell) partono con
    `NoDefaultCurrentDirectoryInExePath=1`: `git` non lancia un `git.bat` scritto nella cartella. Nel terminale cmd
    un file della cartella si lancia con `.\nome.bat`;
  - scelta: la cartella del progetto resta montata in scrittura per i modelli (devono scrivere codice). Il lancio
    sull'host chiude solo la ricerca dell'eseguibile nella cartella e le impostazioni di progetto di Claude Code; un
    programma del capo che legge la propria configurazione dalla cartella esegue ancora ciò che un modello ci ha
    scritto. Residui scoperti:
    - `.gemini/settings.json` del progetto (`mcpServers`) per la CLI Gemini;
    - `node_modules/.bin` usato da `npx`;
    - `conftest.py` caricato da `pytest`;
    - hook di git e `core.fsmonitor` in `.git/config`;
    - un comando del capo che è una shell (`bash -c`, `powershell`) con `{prompt}` messo da lui negli argomenti;
    - il lancio di `docker` stesso, cercato come prima;
    - rimedio vero: progetto montato in sola lettura o copia di lavoro separata per i modelli (decide il capo);
  - da sistemare in una tappa che può toccare `index.html`: il suggerimento «Usa {prompt} negli argomenti» (riga
    5637 circa) è falso per le CLI `.cmd`/`.bat` su Windows, dove `{prompt}` negli argomenti si rifiuta (solo stdin).

## Più squadre congelata come bozza (09/12/2026)
- **Decisione:** il capo congela la spec «Più squadre» come bozza di direzione, non approvata: `docs/superpowers/specs/2026-12-09-piu-squadre-bozza.md`.
- **Motivo:** 12 giri di critica, voti 8, 8, 8, 7, 6, 5; le falle sono quasi tutte preesistenti o legate a codice futuro.
- **Prossimo passo:** riverifica della spec a S19, quando esisterà il codice da cui dipende.
- **Debito attuale:** `hub.py:953`, `Hub._terminal_for` chiama `sandbox.wrap` senza `strict`: con Docker spento la shell parte sull'host e ha solo il gate `fuori_recinto`. **Voluto (decisione di Carlo, opzione 1, 10/12/2026, da PG0b):** niente modalità rigida; il test fissa che nulla parte senza il sì di `fuori_recinto`. Vedi PG0a (#31).

## Domande chiuse (08/12/2026)
- **09/12/2026 — Guardia di rete nei test:** chiusa, fatta in I13 (PR #20): `tests/guardia_rete.py` blocca ogni connessione verso host non locali in pytest e in `unittest discover`.
- **09/12/2026 — `master` contro `main`:** chiusa. `master` cancellato dopo l'analisi (etichetta locale `archivio/master-2026-12-09`), PR #1 chiusa (branch `origin/integrazione-ricerca-fase-1` da cui si porta il buono: vedi riga S03 del piano). La memoria gerarchica con cache del contesto (dalla PR #1) diventa un'idea senza tappa.
- Obiettivo del progetto e chi approva i piani: vedi «Decisioni».
- Remoto `origin`: punta al repository attuale (`gh repo view`).
- Prima CI: attiva, 8 controlli `quality` (PR #3).
- Ruff: versione fissata in `[dev]` (`ruff==0.16.8`).
