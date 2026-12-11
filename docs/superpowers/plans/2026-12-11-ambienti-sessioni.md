# Piano — «Ambienti di lavoro e sessioni degli agenti» (Ryzhuk OS)

> Spec di riferimento: `docs/superpowers/specs/2026-12-10-ambienti-sessioni-design.md` (ok del capo 10/12, §12).
> Riuso: `docs/riuso/ambienti-sessioni.md`; quaderno r.16-18, 124, 176.

- **Base:** `main` @ 827c799; file e simboli citati verificati con `grep`/`ls` l'11/12/2026. **Obiettivo:** portare `main` alla spec: ambienti (worktree git vero +
  contenitore + segreti + permessi), sessioni di agenti interni ed esterni con Pausa unica, gestore automatico, terminali della regia, area della plancia.
- **Approvazione:** il piano lo approva Carlo (decisione del capo, 08/12 e 10/12/2026). Dopo l'ok si esegue una tappa alla volta secondo i turni della sezione 2.
- **Numerazione:** quella della spec (sezione 11), con una sola divisione decisa qui: AS7 diventa **AS7a** (R1-R6, tetto) e **AS7b** (R7, R8, ripresa all'avvio), perché
  R7/R8 dipendono da MZ4d (piano motore, #66) e da PC2 (spec Provider-cloud). In tutto **16 tappe**.
- **Modelli:** come la spec, con una correzione: AS0 passa da Sonnet a **Opus** (contratti e `authorize` in `permissions.py`: regola «Opus per sicurezza, segreti e
  contratti»).

## 0. Prerequisiti esterni (verificati su 827c799; finché uno manca, la tappa resta «bloccata» nel registro)

| Serve a | Prerequisito | Stato oggi | Prova |
|---|---|---|---|
| AS1 | PG2 (tabella `projects` nello `Store`, `project_id`) della spec Progetti | da fare | `ryzhuk_os/project_intelligence/` senza archivio persistente |
| AS3 | S16a (`ExternalAgentRun`, ambiente minimo, prompt su stdin) | da fare | `contracts/external_agent_run.py` assente; registro del piano squadra r.430 |
| AS4a | S16b (`external_agent_driver.py`, `approve` via `Gate`) | da fare | file assente; r.431 |
| AS8b | S15b (`worktree_observer.py`) | da fare | file assente; r.429 |
| AS4a | S14b (pausa per agente, `Gate.agent_paused`) | **unita** (#35) | `gate.py:69`, `:101` |
| AS7b | MZ4d (#66: crea `motore.recover()` senza gestore) | da fare (piano motore #66) | `motore.recover()` assente |
| AS7b | PC2 (spec Provider-cloud: `provider_quota.py`, `provider_fallback.py`) | da fare | file assenti; spec Provider-cloud r.261 |

Collegamenti con il piano motore (#66), decisi dal capo: **MZ5** crea la porta `AmbienteSessioni` e dipende da AS4a e AS4b; **MZ7** dipende da AS6, AS7a e AS7b.

## 1. Vincoli per ogni tappa

- **Partenza:** branch da `main` aggiornato, worktree proprio (`.claude/worktrees/<tappa>`), lettura della sezione di spec indicata, della riga del piano e di
  `docs/ottimizzazione/errori.md`. Errori nuovi in `docs/ottimizzazione/errori-<tappa>.md` o nella descrizione della PR.
- **TDD:** prima il test, con la **prova rossa** scritta nella PR (comando e riga d'errore), poi il codice minimo.
- **Moduli autorevoli, estesi e mai aggirati:** `permissions.py` (`Capability` `:33`, `assistant_agent` `:761`, `assistant_levels` `:787`, `fuori_recinto` `:210`),
  `gate.py` (`allows` `:112`, `check` `:115`, `ask` `:162`, `answer` `:191`, `paused` `:79`), `ledger.py` (`write` `:134`, `write_cost` `:184`), segreti solo da
  `store_secret_broker.py` (`issue` `:46`, `redeem` `:75`) sopra `local_vault/__init__.py`; `Store`, `cost_governor.py`.
- **Python 3.10** (niente `tomllib`, `ExceptionGroup`, `except*`). Test di architettura in `tests/test_architecture_sessions.py`, non in `test_architecture.py`.
- **Niente rete né token nei test:** processo finto, Docker finto, ACP finto, orologio, RAM e costi finti in `tests/fakes/` (esiste: `__init__.py`, `egress_bypass.py`,
  `fake_weave.py`); git solo in cartelle temporanee.
- **Dipendenze:** nessuna nuova. `psutil` non è nel progetto e non si aggiunge (RAM con la libreria standard, AS7a). `pyte` si **copia** in `vt_screen.py` (domanda 12.12
  ancora aperta: come dipendenza **serve ok del capo**). Client ACP copiato dallo schema Apache-2.0 (decisione 5). Ogni copia: `# Adattato da <progetto>/<percorso>` in
  cima e riga in `THIRD_PARTY_NOTICES.md` con licenza e commit.
- **Contratti nuovi:** dataclass in `ryzhuk_os/contracts/<nome>.py`, schema in `schemas/contracts/<nome-col-trattino>.schema.json`, test in `tests/contracts/`; non si
  aggiungono a `contracts/__init__.py`. Ogni contratto o rotta `/api/` tocca `.cline/memory/contract-registry.md` e `CONTRACT_MODULES` di
  `scripts/verify_contract_registry.py`.
- **File caldi** (una sola tappa per turno, anche rispetto ai piani Squadra e Progetti): `server.py`, `web/index.html`, `permissions.py`, `gate.py`, `cost_governor.py`, `store.py`, `sandbox.py`,
  `THIRD_PARTY_NOTICES.md`, registro contratti.

### 1.1 Regola T6bis (quaderno r.124, spec sezione 5 «Emendamento»)

1. Ogni agente lavora **solo nel suo worktree**; il progetto non è mai montato in scrittura per un modello.
2. L'`esecutore-tappa` apre la PR e si ferma (**non unisce**); `revisore-pr` legge il diff in modo indipendente; i difetti si correggono nello stesso branch.
3. **Secondo revisore indipendente** (un altro `revisore-pr`, contesto nuovo) se il diff tocca file che l'host esegue: `.bat`/`.cmd`, `conftest.py`, hook e config di git
   (`.githooks/`, `.gitattributes`, `.gitmodules`), `.gemini/`, `.claude/`, `node_modules/.bin`, `pyproject.toml`. Nessuna tappa li prevede: se una ne ha bisogno (per
   esempio una fixture in `tests/conftest.py`), lo dichiara nella PR e scatta il secondo revisore.
4. Unisce **solo l'agente `unione-pr`**, con `scripts/unisci-tappa.sh <n>`, dopo l'esito di `revisore-pr` (e del secondo, se serve) e con la CI verde (8 controlli
   `quality`). Mai il capo, mai l'esecutore.

## 2. Ordine, dipendenze e turni

Turni (massimo 3 tappe in parallelo, solo su file disgiunti; con RAM libera sotto 1,5 GB al massimo 2):

| Turno | Tappe | Perché sono disgiunte |
|---|---|---|
| T1 | AS0 | da sola: `permissions.py`, registro contratti |
| T2 | AS1 ‖ AS-T1 | AS1: `git_worktrees.py`, `environments.py`, `store.py`. AS-T1: `shells.py`, `server.py`, registro contratti |
| T3 | AS2 | da sola: `sandbox.py` |
| T4 | AS3 ‖ AS3b | AS3: `env_secrets.py` (nuovo, non tocca `sandbox.py`). AS3b: `egress_proxy.py`, `sandbox.py` |
| T5 | AS4a | da sola: `agent_sessions.py`, `store.py`, `ledger.py` |
| T6 | AS4b | da sola: `agent_profiles/`, `agent_sessions.py` |
| T7 | AS5 ‖ AS6 | AS5: `acp_client.py`, `agent_profiles/acp_*.py`, `THIRD_PARTY_NOTICES.md`. AS6: `session_freeze.py`, `agent_sessions.py` |
| T8 | AS-T2 ‖ AS7a | AS-T2: `regia_terminali.py`, `vt_screen.py`, `THIRD_PARTY_NOTICES.md`. AS7a: `resources.py`, `session_manager.py`, `cost_governor.py`, `store.py` |
| T9 | AS-T3 ‖ AS7b | AS-T3: `regia_terminali.py`, `terminal_rules.py`. AS7b: `session_manager.py`, `session_recovery.py` |
| T10 | AS8a | da sola: `server.py`, registro contratti |
| T11 | AS8b | da sola: `web/index.html`, documenti |

## 3. Tappe

Formato: **file** (C = da creare, verificato assente; T = da toccare, verificato presente) · **test prima** e prova
rossa · **accettazione** (criteri della spec, sezione 10) · **modello**. Revisione sempre con `revisore-pr` (1.1).

### AS0 — Contratti, capacità, `authorize`, gestore come agente (spec §3, §4, §5)
- **File:** C `ryzhuk_os/contracts/environment.py`, `agent_session.py`, `manager_decision.py`; C `schemas/contracts/environment.schema.json`, `agent-session.schema.json`,
  `manager-decision.schema.json`; T `permissions.py` (gruppo «Ambienti e sessioni», 10 capacità `default=OFF`, `manager_agent`, `authorize`); T
  `.cline/memory/contract-registry.md`, `scripts/verify_contract_registry.py`; C `tests/contracts/test_environment.py`, `test_agent_session.py`,
  `test_manager_decision.py`, `tests/test_permissions_sessions.py`.
- **Firme:** `class EnvState(str, Enum)`, `class SessionState(str, Enum)`, `ENV_TRANSITIONS: dict[EnvState, frozenset[EnvState]]`, `def check_transition(table, old, new)
  -> None` (alza `InvalidTransition`); `def manager_agent(store) -> dict`; `def authorize(store, gate, actor: Actor, capability: str, detail: str) -> None`.
- **Test prima:** andata e ritorno + esempi non validi contro lo schema; tabella degli stati cella per cella; `authorize`: capo → solo ledger, nessun `Gate.check` (gate
  finto che fallisce se chiamato); regia → `Gate.check`; gestore → solo `Gate.allows`, mai `check`/`ask`. Rossa: `ModuleNotFoundError: ryzhuk_os.contracts.environment`,
  poi `AssertionError` sul gate finto chiamato per il capo.
- **Accettazione:** criteri 1, 5, 7, 9 (riga firmata, catena valida). `secret_refs` accetta solo nomi. **Modello:** Opus.

### AS1 — Worktree git veri e ambienti nello `Store` (spec §3, §5 punto 4)
- **File:** C `ryzhuk_os/git_worktrees.py` (unico modulo che lancia `git worktree`), C `ryzhuk_os/environments.py`; T `store.py` (tabella `environments`); C
  `tests/test_git_worktrees.py`, `tests/test_environments.py`, `tests/test_architecture_sessions.py` (nasce qui: AST, `authorize` prima istruzione dei metodi di
  `EnvironmentService`).
- **Firme:** `create(repo, path, branch, base_ref) -> WorktreeInfo`, `attach(path) -> WorktreeInfo`, `list_worktrees(repo) -> list[WorktreeInfo]`, `remove_safe(path) ->
  None` (alza `DirtyWorktree` con elenco); `EnvironmentService.create(actor, project_id, ...)`, `.attach(actor, ...)`, `.archive(actor, env_id)`, `.delete(actor,
  env_id)`, ognuna con `authorize` come prima istruzione.
- **Test prima:** repo git in `tmp_path`; `git worktree list` contiene il branch; impronta uguale dopo `attach`; `remove_safe` rifiuta con modifiche non salvate o commit
  non pubblicati; regia rifiutata su ambiente sporco; gestore mai; AST: ogni metodo pubblico di `EnvironmentService` inizia con `authorize`. Rossa: `ModuleNotFoundError`, poi worktree assente da `git worktree list`.
- **Accettazione:** criteri 2, 3, 4 (senza contenitore), 6 (parte servizi), 9, 18 (ambienti al riavvio). **Dipende da:** AS0, PG2. **Modello:** Sonnet (regole di
  cancellazione già scritte nella spec).

### AS2 — Profili del recinto e un contenitore per sessione (spec §5 punti 1-2)
- **File:** T `sandbox.py` (profili: immagine, mount, rete, cartella `ro` `/run/ryzhuk`; `IMAGE` `:17`, `NETWORK` `:18` restano il profilo predefinito); C
  `ryzhuk_os/container_spec.py` (formato devcontainer, solo lettura del formato); C `tests/fakes/fake_docker.py`, `tests/test_sandbox_profiles.py`,
  `tests/test_container_spec.py`; T `tests/test_architecture_sessions.py` (AST: `docker` solo in `sandbox.py`/`container_spec.py`, `git worktree` solo in
  `git_worktrees.py`).
- **Firme:** `@dataclass(frozen=True) class Profile`, `def wrap(cmd, cwd, *, profile: Profile | None = None, ...)`, `def create_container(session_id, profile) ->
  list[str]`, `stop_container`, `start_container`, `rm_container`; `def mount_problem(path) -> str | None` (radice, `data/`, `.env`, vault, home come radice).
- **Test prima:** vettore `docker` del Docker finto per creazione, `stop` alla Pausa, `start` alla ripresa, `rm` solo a `closed`; mount vietati rifiutati; senza Docker e
  `container` → `SandboxUnavailable`. Rossa: `TypeError: wrap() got an unexpected keyword argument 'profile'`.
- **Accettazione:** criteri 4 (parte contenitore), 12 (parte senza rete), 15 (parte Docker), 20 (docker e `git worktree` solo nei moduli dedicati). **Dipende da:** AS1.
  **Modello:** Opus.

### AS3 — Segreti nell'ambiente (spec §5.1, §5 punto 1)
- **File:** C `ryzhuk_os/env_secrets.py` (file `<session_id>.env` 0600, `shlex.quote`, nome `^[A-Z_][A-Z0-9_]*$`, cancellazione in `finally` e al riavvio); C
  `tests/test_env_secrets.py`.
- **Firme:** `def redeem_for_session(broker, session, env) -> dict[str, str]` (per segreto: `issue` poi `redeem`, handle nuovo a ogni avvio/ripresa), `def
  write_env_file(dir, session_id, values) -> Path`, `def launch_command(session_id, agent_argv) -> list[str]`, `def purge_stale(dir) -> int`.
- **Test prima:** marcatore finto mai in contratto, ledger, log, trascrizione, worktree, argomenti di `docker create/run/exec`; `$(touch x)` non crea `x`; nome non valido
  rifiutato; file cancellato a fine, a errore, al riavvio; due sessioni non leggono il file l'una dell'altra. Rossa: `ModuleNotFoundError: ryzhuk_os.env_secrets`.
- **Accettazione:** criteri 10, 11. **Dipende da:** AS2, S16a. **Modello:** Opus.

### AS3b — Uscita di rete delle CLI: proxy compagno (spec §5 punto 3, §6)
- **File:** C `ryzhuk_os/egress_proxy.py` (proxy `CONNECT` in stdlib, lista host per agente, rifiuti nel ledger); T `sandbox.py` (profilo di rete `allowlist`: rete
  interna e compagno per sessione); C `ryzhuk_os/provider_hosts.py` (tabella host per agente, registri dei pacchetti chiusi); C `tests/test_egress_proxy.py`,
  `tests/test_sandbox_network.py`.
- **Firme:** `def allowed(host: str, port: int, allow: frozenset[str]) -> bool`, `def serve(bind, allow, on_deny)`, `def network_plan(session_id, agent_kind, consent) ->
  list[list[str]]` (vettori docker).
- **Test prima:** Docker finto riceve `network create --internal`, compagno su interna + bridge, CLI solo `--network=<interna>` (mai bridge/`host`); senza consenso
  agente-provider la sessione non parte; proxy finto in-process rifiuta host fuori lista. Rossa: `ModuleNotFoundError: ryzhuk_os.egress_proxy`.
- **Accettazione:** criteri 12, 33, 36. Limite dichiarato: **non verificato con Docker vero** fino alla prova finale. **Dipende da:** AS2. **Modello:** Opus.

### AS4a — Sessioni: stati, costi in euro, Pausa unica (spec §3, §5 punto 6, §7)
- **File:** C `ryzhuk_os/agent_sessions.py`; T `store.py` (tabella `agent_sessions`); C `tests/fakes/fake_agent_cli.py`, `tests/test_agent_sessions.py`,
  `tests/test_agent_sessions_costs.py`; T `ledger.py` (costi di sessione con `write_cost`), `tests/test_architecture_sessions.py` (esteso: `authorize` prima istruzione di
  `SessionService`; `subprocess` solo nei moduli dedicati).
- **Firme:** `SessionService.start(actor, env_id, agent_kind, prompt, budget_eur, request_id)`, `.pause(actor, id)`, `.resume(actor, id)`, `.stop(actor, id, reason)`,
  `.close(actor, id)`, `.record_cost(id, cumulative)`, `.recover_on_boot() -> list[str]`.
- **Test prima:** delta dei costi con id `session_id:seq`, cumulativo che riparte da 0 = segmento nuovo, mai voci negative; conversione con `usd_per_eur` e cambio in
  `reason`; tetto in euro → `stopped`; senza costo → tetto a tempo e turni; freno generale e `agent_paused` mettono in Pausa; riavvio → `resumable` o `failed`. Rossa:
  `ModuleNotFoundError: ryzhuk_os.agent_sessions`.
- **Vincolo (revisione AS0, #69):** test: col freno tirato o regia in pausa, Riprendi della regia è rifiutato (criterio 35). `authorize` lascia libera
  `sessioni_controllo` col freno (copre pausa e stop): il blocco della ripresa sta in `SessionService.resume`.
- **Da decidere prima del codice (stato `quota_esaurita`, PR #76):** (1) serve anche `starting→quota_esaurita`, o una CLI che esce subito
  per la quota resta `starting→failed`? (2) dove si conserva `riprendi_dopo`: in un campo di `AgentSession` (oggi assente) o solo nel
  cooldown della catena (spec Provider-cloud 3.2)? (3) `pause_mode` ha un valore fisso in `quota_esaurita`?
- **Accettazione:** criteri 5, 6, 15 (agente finto), 17, 18, 34, 35. **Dipende da:** AS1, AS3, AS3b, S16b. **Modello:** Opus.

### AS4b — Profili dei cinque agenti, PTY, ripresa nativa, `egress.outbound` (spec §6)
- **File:** C `ryzhuk_os/agent_profiles/__init__.py`, `claude_code.py`, `cline.py`, `goose.py`, `codex.py`, `openhands.py` (ordine della decisione 6); T
  `agent_sessions.py` (prompt e input via `egress.outbound`, `egress.py:559`); C `tests/test_agent_profiles.py`, `tests/test_session_reattach.py`.
- **Firme:** `class AgentProfile(Protocol)`: `launch_argv(env, session) -> list[str]`, `resume_argv(native_id) -> list[str]`, `transport -> str`, `quota_signal ->
  re.Pattern | None`.
- **Test prima:** per ogni profilo il vettore di ripresa è quello della tabella §6; un segreto finto nel prompt esce redatto verso il trasporto finto; ricollegamento col cursore: dopo un distacco, la lettura col cursore della sessione non perde né duplica righe (criterio 19). Rossa:
  `ModuleNotFoundError: ryzhuk_os.agent_profiles`, poi `AssertionError` su righe duplicate o mancanti nel test del cursore.
- **Accettazione:** criteri 14, 19, 32. **Dipende da:** AS4a. **Modello:** Opus.

### AS5 — Client ACP minimo (spec §6, decisione 5)
- **File:** C `ryzhuk_os/acp_client.py` (copia adattata dallo schema `agentclientprotocol/agent-client-protocol`, Apache-2.0), C `ryzhuk_os/agent_profiles/acp_claude.py`;
  T `THIRD_PARTY_NOTICES.md`; C `tests/fakes/fake_acp_agent.py`, `tests/test_acp_client.py`.
- **Firme:** `class AcpClient`: `initialize()`, `new_session(cwd) -> str`, `prompt(session_id, text)`, `cancel(session_id)`, `load_session(native_id)`,
  `on_permission(callback)` (inoltro a `Gate.ask`).
- **Test prima:** con l'agente ACP finto su stdio: avvio, prompt, annulla, permesso inoltrato, ripresa con id nativo. Rossa: `ModuleNotFoundError: ryzhuk_os.acp_client`.
- **Accettazione:** criterio 13. **Dipende da:** AS4b. **Modello:** Sonnet.

### AS6 — Congela (spec §7, decisione 4)
- **File:** C `ryzhuk_os/session_freeze.py` (Docker `pause`/`unpause`, POSIX `SIGSTOP`/`SIGCONT`, Windows `NtSuspendProcess`/`NtResumeProcess` via `ctypes`); T
  `agent_sessions.py` (`freeze`/`thaw`); C `tests/test_session_freeze.py`.
- **Firme:** `def freeze(target) -> bool`, `def thaw(target) -> bool`, `def supported() -> bool`.
- **Test prima:** Docker finto riceve `pause` con l'id giusto; processo finto POSIX riceve i segnali; funzioni NT finte chiamate; se mancano, «Congela» risulta spento.
  Rossa: `ModuleNotFoundError`.
- **Vincolo (revisione AS0, #69):** congela e scongela separati: congela può tornare libero col freno, scongela mai. Oggi `sessioni_congela` è fuori da
  `_BRAKE_FREE` (`permissions.py`) perché le comprende entrambe.
- **Accettazione:** criterio 16. Prova vera su Windows del capo a fine progetto. **Dipende da:** AS4a. **Modello:** Opus.

### AS7a — Gestore: risorse, R1-R6, tetto (spec §8)
- **File:** C `ryzhuk_os/resources.py` (RAM/CPU con stdlib: `ctypes` `GlobalMemoryStatusEx` su Windows, `/proc/meminfo` su Linux; nessun `psutil`); T `cost_governor.py`
  (estrae `month_spent_eur` da `_decide` `:412`); C `ryzhuk_os/session_manager.py`; T `store.py` (tabella `manager_decisions`); C `tests/test_resources.py`,
  `tests/test_session_manager.py`, `tests/test_cost_governor_month.py`.
- **Firme:** `def snapshot() -> ResourceSnapshot | None`, `def month_spent_eur(store) -> float`, `class SessionManager`: `tick(now) -> list[ManagerDecision]`,
  `force(decision_id)`, `cancel(decision_id)`.
- **Test prima:** orologio, RAM, CPU e cambio finti: criteri 21-30 uno per test; gate finto che fallisce se il gestore chiama `check` o `ask`. Rossa:
  `ModuleNotFoundError: ryzhuk_os.resources`.
- **Accettazione:** criteri 21-30. **Dipende da:** AS4a, AS6. **Modello:** Opus.

### AS7b — Gestore: R7 senza progresso, R8 quota esaurita, ripresa all'avvio (spec §8, L1, L2, L4)
- **File:** T `session_manager.py`; C `ryzhuk_os/session_recovery.py`; C `tests/test_session_manager_progress.py`.
- **Firme:** `def detect_quota(profile, output) -> datetime | None`, `def requeue_on_boot(store, motore) -> int`.
- **Test prima:** `tests/test_session_manager_progress.py` con orologio, uscita dell'agente e `motore` finti: sessione senza progresso oltre la soglia (R7); segnale di quota
  dal profilo, ripresa all'orario letto, passaggio al fornitore successivo (R8); all'avvio le sessioni da riprendere sono rimesse in coda una sola volta. Rossa:
  `python -m pytest tests/test_session_manager_progress.py -q`, riga attesa `ModuleNotFoundError: ryzhuk_os.session_recovery`, poi `AssertionError` sulla decisione R7.
- **Accettazione:** criteri 46, 47, 48. **Dipende da:** AS7a, MZ4d (#66, `motore.recover()` senza gestore), PC2 (spec Provider-cloud, `provider_quota`/`provider_fallback`). **Modello:** Opus.

### AS-T1 — Catalogo delle shell (spec §6.1)
- **File:** C `ryzhuk_os/shells.py`; T `server.py` (`GET /api/shell`, capacità `sessioni_lettura`), registro contratti; C `tests/test_shells.py`.
- **Firme:** `def catalog(which=shutil.which) -> list[ShellInfo]`, `def resolve(shell_id: str | None) -> ShellInfo`.
- **Test prima:** `which` finto: `cmd`, `powershell`, `pwsh`, `wsl`, `gitbash` (mai `System32\bash.exe`); mancante = `COMSPEC`; id sconosciuto = errore in italiano.
  Rossa: `ModuleNotFoundError: ryzhuk_os.shells`.
- **Accettazione:** criterio 37. **Dipende da:** AS0. **Modello:** Sonnet.

### AS-T2 — Strumenti `terminale_*` della regia e schermo VT (spec §6.1, domanda 12.12)
- **File:** C `ryzhuk_os/regia_terminali.py`, C `ryzhuk_os/vt_screen.py` (copia adattata di `pyte`, LGPL-3.0, con provenienza); T `THIRD_PARTY_NOTICES.md`; C
  `tests/test_regia_terminali.py`, `tests/test_vt_screen.py`.
- **Firme:** `terminale_apri(actor, shell, cartella|ambiente)`, `terminale_scrivi(actor, tid, testo)`, `terminale_tasti(actor, tid, tasti)`, `terminale_leggi(actor, tid,
  cursore)`, `terminale_schermo(actor, tid)`, `terminale_attendi(actor, tid, regex|silenzio_ms, timeout)`, `terminale_chiudi(actor, tid)`.
- **Test prima:** criteri 38, 39, 41-45 con PTY e orologio finti. Rossa: `ModuleNotFoundError`.
- **Accettazione:** criteri 38, 39, 41, 42, 43, 44, 45; le capacità `terminale_*` restano `default=OFF` e non si accendono finché AS-T3 non è unita (niente scrittura sulle
  shell senza le regole sui comandi). **Dipende da:** AS-T1, AS0, AS1, AS3b, AS4b. **Modello:** Opus.

### AS-T3 — Regole sui comandi dei terminali (spec §6.1)
- **File:** C `ryzhuk_os/terminal_rules.py` (consenti/chiedi/nega, setting `terminali_regole`); T `regia_terminali.py`; C `tests/test_terminal_rules.py`.
- **Firme:** `def decide(rules, command: str) -> Literal["consenti", "chiedi", "nega"]`.
- **Test prima:** `tests/test_terminal_rules.py`: tabella consenti/chiedi/nega per comando; «nega» non scrive sul terminale finto; livello «libero» senza tetto fisso, con `Gate.ask`
  finto che fallisce se chiamato. Rossa: `python -m pytest tests/test_terminal_rules.py -q`, riga attesa `ModuleNotFoundError: ryzhuk_os.terminal_rules`.
- **Accettazione:** criteri 40, 8 (livello «libero» senza tetto fisso; `Gate.ask` finto fallisce se chiamato); a unione avvenuta le capacità `terminale_*` possono essere
  accese. **Dipende da:** AS-T2. **Modello:** Opus.

### AS8a — Rotte sottili ed eventi (spec §4)
- **File:** T `server.py` (`/api/ambienti`, `/api/sessioni`, `/api/gestore`; attore da `is_admin` o regia), registro contratti; C `tests/test_routes_sessions.py`; T
  `tests/test_architecture_sessions.py` (ogni rotta passa un attore).
- **Test prima:** stessa risposta per capo e regia a «libero»; rotta senza capacità rifiuta senza chiamare il servizio; eventi SSE `session.state`, `session.cost`,
  `env.state`, `manager.decision`; `request_id` idempotente. Rossa: `python -m pytest tests/test_routes_sessions.py -q`, riga attesa `404 != 200` sulle rotte `/api/ambienti` ancora assenti.
- **Accettazione:** criteri 6, 8, 28. **Dipende da:** AS1-AS7b (AS1, AS2, AS3, AS3b, AS4a, AS4b, AS5, AS6, AS7a, AS7b). **Modello:** Sonnet.

### AS8b — Area della plancia e documenti (spec §9)
- **File:** T `ryzhuk_os/web/index.html`; C `tests/test_sessions_ui.py`; T `docs/architettura.md`, `docs/roadmap.md`, `docs/STATO-SVILUPPO.md`.
- **Test prima:** `tests/test_sessions_ui.py` legge `index.html`: presenza dell'id nuovo `id="areaSessioni"` (la parola «sessioni» c'è già in `index.html`), pulsanti legati alle capacità, avviso per due sessioni sullo stesso worktree, testo
  «costo non misurabile». Rossa: `python -m pytest tests/test_sessions_ui.py -q`, riga attesa `AssertionError: id="areaSessioni" assente in index.html`.
- **Accettazione:** criterio 31 (pulsanti non permessi spenti, avviso con due sessioni sullo stesso worktree, «costo non misurabile»); stile scuro con contrasto, effetti
  solo su azione. **Dipende da:** AS8a, S15b, AS-T3. **Modello:** Sonnet.

## 4. Fine del progetto

CI verde su `main`; prova reale con `Avvia.cmd` solo a progetto finito (Docker vero per AS3b e AS2, Congela su
Windows, una sessione Claude Code e una Cline); retrospettiva in `docs/ottimizzazione/ambienti-sessioni.md`;
`python -I scripts/riunisci_errori.py`; nessun branch o worktree rimasto.

## 5. Registro di avanzamento

| Tappa | PR | Stato | Token | Durata |
|---|---|---|---|---|
| AS0 | #69 | unita (46331c8) | 392k | 43 min |
| AS1 | | da fare (attende PG2) | | |
| AS-T1 | #71 | unita (7d9a7ce) | 293k | 21 min |
| AS2 | | da fare | | |
| AS3 | | da fare (attende S16a) | | |
| AS3b | | da fare | | |
| AS4a | | da fare (attende S16b) | | |
| AS4b | | da fare | | |
| AS5 | | da fare | | |
| AS6 | | da fare | | |
| AS7a | | da fare | | |
| AS7b | | da fare (attende MZ4d #66 e PC2) | | |
| AS-T2 | | da fare | | |
| AS-T3 | | da fare | | |
| AS8a | | da fare | | |
| AS8b | | da fare (attende S15b) | | |

## 6. Rischi aperti

| Rischio | Effetto | Cosa si fa |
|---|---|---|
| Prerequisiti esterni non pronti (PG2, S16a, S16b, S15b, MZ4d, PC2) | metà delle tappe bloccate | parte subito AS0, poi AS-T1 (dipende da AS0) (AS2 attende AS1, che attende PG2; AS3b attende AS2); la regia ordina i turni insieme ai piani Squadra e Progetti |
| AS3b non verificato con Docker vero; una CLI può ignorare `HTTPS_PROXY` | CLI senza rete o, con `fuori_recinto`, con rete libera | rete interna come unica uscita; prova vera a fine progetto; decisione 11 |
| Limite TLS (spec §5 punto 3) | codice e segreti collegati possono uscire verso il provider ammesso | consenso per agente-provider che nomina i segreti (decisione 10); dichiarato in plancia |
| `pyte` come copia (LGPL-3.0) e domanda 12.12 aperta | se il capo sceglie la dipendenza, AS-T2 cambia | si procede con la copia; come dipendenza **serve ok del capo** |
| RAM senza `psutil` | lettura fragile su sistemi diversi | `snapshot()` può restituire `None`: R2 e R3 non agiscono (criterio 29) |
| Congela su Windows usa API NT non documentate | comportamento diverso dal finto | «Congela» spento se le funzioni mancano; prova sul PC del capo |
| File caldi condivisi con i piani Squadra e Progetti (`server.py`, `index.html`, `store.py`, `permissions.py`) | conflitti tra PR | un turno per file caldo su tutti i piani attivi |
| Programmi esterni (adattatore `claude-agent-acp` in Node, CLI degli agenti, Docker) | servono installati per la prova reale | i test usano finti; installarli sul PC chiede l'ok del capo |
