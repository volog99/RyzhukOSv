# SecretBroker → percorsi di esecuzione: stato, prove e decisioni richieste

> Fotografia di ottobre. Oggi esistono due componenti per concedere accessi temporanei. Il collegamento a tutti i servizi resta da verificare. [Stato aggiornato](../STATO-SVILUPPO.md)

- Data: 2026-10-08 · Branch di lavoro: `cline/bgf17qm6` · Commit di base: `d7456e2`
- Esito: **blocked**. Nessuna riga di codice di integrazione è stata scritta.
- Motivo in una riga: **`SecretBroker`, `SecretLease`, `SecretHandle` non esistono in questo repository**, e le
  decisioni che ne definiscono policy (TTL, monouso, revoca, cache), schema degli audit event, componente
  autorizzato a ricevere il `SecretHandle` e percorso di materializzazione della stringa non sono state prese.

Questo documento registra: (a) le prove della verifica, (b) l'inventario degli accessi diretti ai segreti,
(c) il confronto fra il contratto richiesto e la realtà del repository, (d) i punti di integrazione proposti
(non implementati), (e) le decisioni richieste, (f) i test T1–T17 e perché non sono eseguibili, (g) i limiti
d'ambiente misurati.

## 1. Verifica della premessa

Comandi eseguiti nella radice del repository e risultato reale:

| Comando | Risultato |
|---|---|
| `grep -rIl "SecretBroker\|SecretLease\|SecretHandle" --exclude-dir=.git --exclude-dir=.cline-home .` | **0 file** |
| `grep -rIl "SecretBroker" .` (senza esclusioni) | 3 file, tutti in `.cline-home/data/` = eco del prompt di questo task |
| `git log --all --oneline` | un solo ramo (`master`), storia lineare; nessun commit con quel componente |
| `grep -rIn "issue(\|redeem(" ryzhuk_os/` | 0 occorrenze |
| `ls ryzhuk_os/` | nessun modulo `secret_broker.py` / `secrets.py` / `broker.py` (esiste `compute/broker.py`, che riguarda il compute) |
| `grep -rIn "credential" ryzhuk_os/` | le credenziali vivono in `store.py` (tabella `credentials`) e vengono lette in chiaro con `Store.credential_secret()` |
| `grep -rIn "grant" ryzhuk_os/` | nessuna entità *grant* per credenziali (solo `git grant_type` in `sso.py` e `context_policy.grant`) |

Servizi autorevoli già presenti e non duplicati (mappa ufficiale `docs/implementation/compute-desktop-integration-map.md` §3):

| Preoccupazione | Modulo reale | Marker |
|---|---|---|
| Policy | `ryzhuk_os/permissions.py` (`OFF`/`ASK`/`ON`) | `__authoritative_service__ = "policy"` |
| Approval | `ryzhuk_os/gate.py` (`Gate.check`, `Gate.ask`, `Gate.answer`) | `__authoritative_service__ = "approval"` |
| Audit | `ryzhuk_os/ledger.py` (catena firmata, `Ledger.write`) | `__authoritative_service__ = "audit"` |
| Secrets | `ryzhuk_os/vault.py` (`EventVault`) + `store.seal/unseal` | `__authoritative_service__ = "secrets"` |
| Persistenza | `ryzhuk_os/store.py` (SQLite `data/hub.sqlite3`, schema in `SCHEMA`) | — |
| Sanitizzazione esistente | `guardrails.redact/blocked/leaked_secrets`, `security_controls.dlp` | — |

## 2. Inventario degli accessi diretti ai segreti (misurato)

Tutti i punti sotto leggono il segreto **in chiaro** da `Store.credential_secret()` o dall'ambiente di processo.
Nessuno passa da un broker, da un permesso per-credential o da una revoca per-credential.

| # | Sito | Ruolo | Uso del segreto |
|---|---|---|---|
| 1 | `ryzhuk_os/server.py:379` (`agent_view`) | vista agente | probe di prontezza (`providers.probe`) |
| 2 | `ryzhuk_os/server.py:4498` | endpoint di prova | probe + `providers.run` (`:4510`) |
| 3 | `ryzhuk_os/server.py:6416` | generazione ufficio | probe + `providers.run` (`:6428`) |
| 4 | `ryzhuk_os/router.py:196` | risoluzione destinazione | probe |
| 5 | `ryzhuk_os/router.py:259` | scansione credenziali | probe |
| 6 | `ryzhuk_os/hub.py:642` | compattazione thread | `providers.run` (`:653`) |
| 7 | `ryzhuk_os/hub.py:1036` | turni delle stanze | `providers.run` (`:1047`, `:1110`) |
| 8 | `ryzhuk_os/assistant_adapter.py:1227` | esecuzione missione | `providers.run` (`:1239`) |
| 9 | `ryzhuk_os/mission.py:393` | creazione agente | probe |
| 10 | `ryzhuk_os/mission.py:633` | riassunto missione | `providers.run` (`:639`) |
| 11 | `ryzhuk_os/completion.py:126` (`_fim_credential`) | completamento FIM | header HTTP proprio (`:113`) |
| 12 | `ryzhuk_os/embeddings.py:123` | embeddings | header HTTP proprio |
| 13 | `ryzhuk_os/openrouter_sync.py:39,58` | sincronizzazione modelli | header HTTP proprio |
| 14 | `ryzhuk_os/mirofish_tool.py:41,158` | tool MiroFish | header HTTP proprio |
| 15 | `ryzhuk_os/provider_executor.py:160` (`_api_key`) | esecuzione `ExecutionEngine` | chiave **dall'ambiente** (`_OPENAI_ENV`), canale parallelo a Store |
| 16 | `ryzhuk_os/model_gateway.py:553` | gateway modelli | presenza chiave **dall'ambiente** (`spec.key_env`) |
| 17 | `ryzhuk_os/remote_adapters.py:104` | compute remoto | token **dall'ambiente** (`token_env`) |
| 18 | `ryzhuk_os/sso.py:36`, `ryzhuk_os/connectors.py:112` | SSO / connettori MCP | segreti d'ambiente passati al processo figlio |

`providers.run` (`ryzhuk_os/providers.py:1174`) è il **punto unico di invio** dichiarato, ma riceve il segreto come
parametro posizionale `secret: str` e lo mette direttamente nell'header (`providers.py:368`, `:681`, `:875`).
Chi lo chiama: `hub.py:653,1047,1110`, `server.py:4510,6428`, `assistant_adapter.py:1239`, `mission.py:639`.

## 3. Contratto richiesto vs realtà del repository

`issue()` e `redeem()` chiedono una tupla di autorizzazione `(agent_id, task_id, project_id, credential_id)`,
grant, purpose, scope, TTL e consumo monouso persistente. Stato reale:

| Elemento richiesto | Esiste? | Dove / cosa manca |
|---|---|---|
| `agent_id` | sì | `store.agents.id`, presente nei percorsi provider |
| `credential_id` | sì | `store.credentials.id` |
| `task_id` | **no nei percorsi provider** | esiste in `store.tasks`, `cost_ledger.task_id`, `agent_message_bus`, `compute/isolation.py`; non è disponibile dentro `providers.run` né dentro `ProviderExecutor.execute` |
| `project_id` | **no nei percorsi provider** | esiste in `agent_message_bus`, contratti `improvement.py`/`research.py`/`handoff.py`; assente in Store-credential e nei percorsi provider |
| `grant_id` | **no** | nessuna entità o tabella di grant per credenziali |
| `purpose` | **no** | nessun campo `purpose` sulla credenziale; nessuna policy di ammissione |
| `scope` sulla credenziale | **no** | `credentials` = `id, provider, label, secret, base_url, created_at`; `scope` esiste solo su `api_keys` del pannello |
| revoca credenziale/grant | **no** | `revocation.py` riguarda dataset/modelli; `security_controls.KillSwitch` ha scope `global/project/agent/provider/tool`, nessuno per credenziale |
| lease + consumo monouso persistente | **no** | nessuna tabella lease per segreti (`compute_leases`/`compute_control` riguardano il compute) |
| audit con `reason` codificati | **no** | esistono `ledger.py` (autorevole, catena firmata) e `store.note_action`; i 15 codici `reason` richiesti non sono definiti da nessuna parte |
| `SecretHandle` non serializzabile | **no** | oggi il segreto è una `str` passata per argomento e messa in un header HTTP |
| sanitizzazione ricorsiva | **no** | esistono `guardrails.redact` (regex su testo) e `security_controls.dlp` (payload piatto + `leaked_secrets`); nessuna sanificazione ricorsiva di dict/list annidati |
| capability di policy per l'uso dei segreti | **no** | `permissions.CAPABILITIES` non ha alcuna chiave su credenziali/segreti |

Vincolo tecnico rilevato sull'audit: `ledger.Ledger.canonical()` firma `VERSION` + i campi della tupla `CAMPI`
(`ledger.py:37-49`) e `Ledger.write` accetta `action, outcome, actor, agent, detail, why`. **Aggiungere un campo
nuovo a `CAMPI` invalida la verifica della catena di tutte le righe già scritte**: i codici `reason` richiesti
devono essere mappati su campi esistenti, oppure serve un audit store distinto — decisione del Task Manager.

## 4. Punti di integrazione proposti (proposta, NON implementata)

1. `providers.run` (`providers.py:1174`) — punto unico di invio: sostituire il parametro `secret: str` con un
   `SecretHandle` opaco e redeemer interno; richiede però il passaggio di `agent_id`/`task_id`/`project_id`
   (oggi assenti) e cambia una firma pubblica usata da 5 moduli.
2. `providers.probe` (`providers.py:1357`) e `providers.credential_for` (`providers.py:1343`) — percorso di sola
   prontezza: non richiede il segreto, richiede solo la credenziale (nessun handle).
3. `provider_executor.ProviderExecutor._api_key` (`provider_executor.py:160`) — canale d'ambiente parallelo a Store.
4. Gli 11 siti `Store.credential_secret()` della tabella §2 — ciascuno con identità propria (chat, stanza, missione,
   editor): la tupla richiesta esiste solo in parte e va definita per ciascun percorso.
5. `Gate.check`/`Gate.ask` (`gate.py:114,149`) — autorizzazione e approvazione. Nota: `Gate.ask()` è **bloccante e
   interattiva** (attesa `attesa_approvazione`, default 120 s, `gate.py:164`): dentro un percorso provider
   sincrono un permesso `ASK` significa attesa di una persona al centro della chiamata HTTP. Va deciso il
   comportamento per `ASK` (attesa, rifiuto con `GateApprovalRequired`, o accodamento asincrono).

## 5. Decisioni richieste al Task Manager (blocker)

Formato: problema · comportamento corrente · comportamento atteso · opzioni · raccomandazione · rischio.

**B1 — Componente `SecretBroker` assente.** Corrente: il Task lo presuppone esistente; nessun file, nessun commit,
nessuna menzione fuori dall'eco del prompt (§1). Atteso: contratto `issue()`/`redeem()` implementato e versionato.
Opzioni: (a) il Task Manager fornisce contratto/owner del componente; (b) autorizza la creazione in questo task;
(c) annulla il task. Raccomandazione: (a), altrimenti (b) esplicito. Rischio: creare un nuovo contratto condiviso
senza approvazione viola il mandato del Worker.

**B2 — Tupla di autorizzazione incompleta.** Corrente: `agent_id` e `credential_id` esistono, `task_id`/`project_id`
no dentro i percorsi provider. Atteso: tupla esatta verificata in `issue()` e `redeem()`. Opzioni: (a) propagare
l'identità cambiando la firma pubblica di `providers.run`; (b) mappare su identificatori esistenti
(`work_order_id`, thread/stanza); (c) rinunciare a `task_id`/`project_id`. Raccomandazione: (a) con parametri
opzionali e deprecazione morbida. Rischio: (b)/(c) indeboliscono il binding e permettono lo stesso lease in
contesti diversi.

**B3 — Componente destinatario del `SecretHandle` e confine runtime non definiti.** Corrente: il segreto è una
stringa in chiaro nello stesso processo. Atteso: confinamento dichiarato e verificabile. Opzioni: (a) provider
in-process, handle vivo solo per la durata della chiamata; (b) provider in processo separato con canale dedicato.
Raccomandazione: (a) per gli 11 siti attuali e (b) come evoluzione. Rischio: senza decisione il confinamento non
è dimostrabile (criterio di stop del Task).

**B4 — Percorso di materializzazione non approvato.** Corrente: gli header HTTP richiedono una stringa
(`providers.py:368,681,875`; `completion.py:113`; `embeddings.py:123`). Atteso: stringa temporanea confinata e
invalidata a fine uso. Opzioni: (a) autorizzare la materializzazione per la sola durata della chiamata;
(b) vietarla. Raccomandazione: (a), coerente con `local_vault.py` che dichiara "nessuna API restituisce valori in
chiaro". Rischio: (b) spegne tutti i provider HTTP attuali.

**B5 — Scope e grant per credenziale inesistenti.** Corrente: qualunque agente che referenzia una credenziale la usa,
senza scope né grant revocabili. Atteso: scope effettivo = intersezione, grant revocabile. Opzioni: (a) colonna
`scope` su `credentials` + tabella grant; (b) riusare `api_keys.scopes`; (c) rimandare. Raccomandazione: (a) con
migrazione additiva. Rischio: definire la grammatica di scope senza approvazione = inventare policy.

**B6 — Policy TTL / monouso / revoca / cache non definite.** Corrente: nessun lease, nessun TTL, nessuna cache.
Atteso: policy esplicita e verificabile. Opzioni: (a) default conservativi documentati (TTL breve, monouso, nessuna
cache); (b) policy configurabile dal pannello. Raccomandazione: (a) subito, (b) dopo. Rischio: cache non definita
dopo la revoca = uso del segreto oltre la revoca.

**B7 — Meccanismo di consumo atomico persistente non scelto.** Corrente: inesistente. Atteso: consumo monouso
atomico sotto concorrenza. Opzioni: (a) tabella lease in `store.py` con `UPDATE ... WHERE status='issued'` dentro
transazione, sulla falsariga di `compute_leases`; (b) store dedicato. Raccomandazione: (a). Rischio: semantica
multi-processo di SQLite da verificare con test di concorrenza reali.

**B8 — Schema, backend e retention degli audit event non definiti.** Corrente: `ledger.py` (autorevole) e
`store.note_action`, nessun set di `reason`. Atteso: i 15 codici richiesti, senza segreti. Opzioni: (a) mappare su
`ledger` (`action=secret.issue/secret.redeem`, `outcome`, `why`); (b) audit store nuovo. Raccomandazione: (a), che
non tocca `CAMPI` e non rompe la catena storica. Rischio: un campo nuovo in `CAMPI` invalida le righe già scritte.

**B9 — Sanitizzazione ricorsiva non approvata.** Corrente: `guardrails.redact`/`blocked` e `security_controls.dlp`
lavorano su testo o payload piatto. Atteso: sanificazione ricorsiva prima di log, eventi, tracing, checkpoint,
metadata, eccezioni e payload. Opzioni: (a) estendere `guardrails` con un sanificatore ricorsivo e test dedicati;
(b) delegare a `security_controls.dlp`. Raccomandazione: (a). Rischio: due liste di pattern che invecchiano in modo
diverso se non si riusa l'esistente.

**B10 — Elenco dei percorsi provider da integrare.** Corrente: 18 siti misurati (§2). Atteso: elenco approvato.
Opzioni: (a) solo `providers.run` e `provider_executor`; (b) tutti e 18, a fasi. Raccomandazione: (b) in fasi,
partendo dai 5 chiamanti di `providers.run`. Rischio: integrare un sottoinsieme lascia accessi diretti "a metà",
che il Task considera già bloccante.

**B11 — Canale d'ambiente.** Corrente: `provider_executor.py:160`, `model_gateway.py:553`, `remote_adapters.py:104`,
`sso.py:36`, `connectors.py:112` leggono chiavi dall'ambiente. Atteso: decisione esplicita. Opzioni: (a) l'ambiente
resta canale legittimo ma tracciato; (b) vietarlo. Raccomandazione: (a) documentato. Rischio: (b) senza piano di
## 6. Test T1–T17 richiesti: stato reale

Nessuno dei test è stato scritto o eseguito. Motivo unico e verificabile: senza il componente (§1) un test
T1–T17 non può che essere **rosso**, e lasciare la suite rossa viola il criterio di stop "un test obbligatorio
fallisce". La tabella indica cosa serve a ciascun test per poter esistere.

| Test | Prerequisito mancante |
|---|---|
| T1 issue+redeem validi | componente + lease store + policy (B1, B6, B7) |
| T2 agente non autorizzato | binding agente→credenziale inesistente (B5) |
| T3 permesso OFF | capability di policy per i segreti inesistente (B1) |
| T4 permesso ASK con Gate | decisione sul comportamento bloccante di `Gate.ask` (B3/§4.5) |
| T5 task diverso, T6 agente diverso, T7 progetto diverso | `task_id`/`project_id` assenti nei percorsi provider (B2) |
| T8 lease scaduto | TTL e fonte temporale non definite (B6) |
| T9 lease già usato e concorrenza, T17 due redemption simultanee | meccanismo di consumo atomico non scelto (B7) |
| T10 lease revocato | revoca grant/credenziale inesistente (B5) |
| T11 scope ampliato o incompatibile | grammatica di scope inesistente (B5) |
| T12 secret assente dagli eventi | schema audit e mapping `reason` non definiti (B8) |
| T13 secret assente da log, eccezioni, tracing | sanificazione ricorsiva non approvata (B9) |
| T14 secret assente dagli oggetti di controllo | confine runtime e destinatario dell'handle non definiti (B3) |
| T15 provider funzionante | percorso di materializzazione non approvato (B4) |
| T16 revoca successiva di grant o credenziale | entità grant/revoca inesistenti (B5) |

## 7. Limiti d'ambiente misurati in questa sandbox

1. `python3 -m compileall -q ryzhuk_os` con Python **3.11.2** (interprete di sistema) → **81 errori di sintassi**
   (`unterminated string literal`), per esempio `ryzhuk_os/contracts/code_memory.py:94`: il codice usa f-string
   multi-riga (PEP 701, Python ≥ 3.12) benché `pyproject.toml` dichiari `requires-python = ">=3.10"`.
   Conseguenza: con l'interprete di sistema **nessun test è eseguibile**.
2. Recuperato CPython **3.12.15** (python-build-standalone via `curl`; `uv python install` fallisce per il
   certificato del proxy) e creato un venv con `tiktoken`, `cryptography`, `httpx`, `jsonschema`, `pytest`, `ruff`,
   `mypy` da PyPI.
3. `python -m unittest discover -s tests -t .` con quel venv →
   `Ran 2376 tests in 61.002s` · `FAILED (failures=6, errors=131, skipped=147)`.
   **Rosso preesistente**: `git status --short` era vuoto prima e dopo; nessuna mia modifica.
   Cause dominanti: 119 errori `ModuleNotFoundError: No module named 'ryzhuk_os.codec'`
   (`ryzhuk_os/work_orders.py:13` importa `.codec`, mentre il modulo esiste come `ryzhuk_os/contracts/codec.py`) e
   5 errori `No module named 'agenthub.contracts.artifacts'`.
4. Prova mirata sui moduli di sicurezza esistenti:
   `python -m unittest tests.test_vault_persistence tests.test_security_controls` → `Ran 16 tests` · **OK**.
   (Nella prima esecuzione il comando includeva anche `tests.test_gate`, modulo inesistente: 1 errore di
   caricamento, non un fallimento di merito.)
5. `.cline/memory/project-state.md` dichiara "1678 test, 0 falliti, 0 skipped" e baseline `a1628c9`, mentre il
   checkout reale è `d7456e2` con la suite rossa: **Memory Bank divergente dal repository**, da correggere
   (regola 07). Il gate ufficiale (`python -m scripts.quality_gate`) **non è stato eseguito**: non eseguibile qui.
6. `ruff 0.16.10` (installato da PyPI, non la versione del `.venv` del proprietario): `ruff check ryzhuk_os scripts
   tests` → **213 errori preesistenti**; `ruff format --check` → "371 files would be reformatted". Anche solo su
   `ryzhuk_os/permissions.py` e `ryzhuk_os/gate.py` (file non toccati) segnala 2 errori. `ruff.toml` dichiara
   `target-version = "py310"` mentre il codice usa sintassi ≥ 3.12: **anche il gate di lint non è riproducibile in
   questa sandbox** e i risultati sopra non riguardano il lavoro di questo task (diff composto solo da file
   `.md` e di Memory Bank).

## 8. Cosa NON è stato fatto (e perché)

- Nessun modulo nuovo: `SecretBroker`, `SecretLease`, `SecretHandle` sarebbero un contratto condiviso nuovo (B1).
- Nessuna modifica a `permissions.py`, `gate.py`, `ledger.py`, `vault.py`, `store.py`, `providers.py`,
  `provider_executor.py`: la tupla di autorizzazione, lo scope, la revoca, la policy TTL e lo schema audit non
  sono definiti (B2, B5, B6, B8).
- Nessuna tabella lease e nessun meccanismo di consumo atomico (B7).
- Nessun sanificatore ricorsivo (B9).
- Nessun test T1–T17 (servirebbe il componente; resterebbero rossi).
- Modifiche effettive: **solo documentazione e Memory Bank**.

## 9. Prossimo passo (dipende dalle decisioni del Task Manager)

Con B1–B12 risolte, l'ordine di implementazione a rischio minimo è: (1) contratto + codici d'errore + `SecretLease`
+ mappatura dei 15 `reason` su `ledger`; (2) tabella lease in `store.py` con consumo atomico transazionale e test
di concorrenza; (3) sanificatore ricorsivo riusando `guardrails`; (4) integrazione prima di `providers.run` e
`ProviderExecutor`, poi dei restanti siti §2 a fasi approvate; (5) T1–T17 eseguiti sulla macchina del proprietario
(Python 3.14, suite verde) con evidenza di comando e output.

migrazione rompe l'esecuzione reale (`ExecutionEngine`).

**B12 — Ambiente di verifica.** Corrente: nessun gate eseguibile in questa sandbox (§7). Atteso: gate eseguibile.
Opzioni: (a) verificare sulla macchina del proprietario; (b) preparare l'ambiente qui. Raccomandazione: (a).
Rischio: nessun test T1–T17 può essere dichiarato verde in questo ambiente.
