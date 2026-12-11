# Piano — «Chat rapida» (Ryzhuk OS)

> Spec di riferimento: `docs/superpowers/specs/2026-12-10-chat-rapida-design.md` (ok del capo 11/12/2026, unita con #59).

- **Base:** `main` @ 754dd54; file e simboli verificati con `grep` l'11/12/2026. I numeri di riga della spec sono vecchi:
  qui valgono i **nomi** e le righe di 754dd54.
- **Tappe:** quelle della spec §11, con due divisioni per stare sotto 100k di contesto: QC1 → **QC1a** (modelli) e **QC1b**
  (invio e rotte); QC4 → **QC4a** (gate e registri) e **QC4b** (azioni). In tutto 9.
- **Modelli:** «Opus per contratti, sicurezza, store, server»: QC0 e QC1b passano da Sonnet (spec §11) a Opus.
- **Approvazione:** il piano lo approva Carlo.

## 0. Scarti fra spec e codice

Gli scarti 1, 5 e 7 sono chiusi: la spec è corretta come proposto nella scheda (punti 3, 4, 5), approvata dal capo l'11/12/2026.

| # | Scarto | Cosa fa il piano |
|---|---|---|
| 1 | §2 e §5 punto 2 chiamano «terminali degli agenti» quelli di `TerminalSessionManager`, che in realtà tiene i terminali **del capo** (`server.py:308`, rotta `/api/terminal-sessions`). Quelli degli agenti sono `terminal.Terminal` dentro `Hub.run_terminal` | **Chiuso (spec §5 punto 2):** QC3 fa `peek` sui terminali del capo e aggiunge `Hub.terminals_snapshot()` per quelli degli agenti (sola lettura, senza consumare l'uscita); l'uscita dei comandi degli agenti si legge dal database |
| 2 | §11 mette il tetto di spesa in QC2, ma QC1 invia già a modelli a pagamento | `guard`/`settle` da QC1b; QC2 aggiunge contatore e rotta |
| 3 | `cost_governor.Metered` salda senza `details`: non può scrivere `task_id = chat-rapida:<id>` (§7) | La chat chiama `guard` e `settle(..., details={"task_id": ...})` direttamente |
| 4 | §11 mette «eventi senza testo» e «solo admin» in QC4, ma la risposta a pezzi nasce in QC1 (§4) | Eventi `{chat_id, seq}` e `is_admin` da QC1b |
| 5 | `providers.run` accetta strumenti nativi solo per `TOOLS_CAPABLE_PROVIDERS` (non Anthropic); la spec non dice come il modello chiama gli strumenti | **Chiuso (spec §6):** QC4b riusa il blocco di testo `strumento` con `tools.parse_calls`, uguale per tutti i modelli |
| 6 | §6 chiede «la capacità propria dello strumento», ma `invia_a_agente` e `scrivi_in_stanza` non ne hanno (`mcp_server.call_tool`) | Tutti e due usano `stanze`; memoria e quaderno `chat_scrittura` |
| 7 | §8: «salva nel quaderno» scrive in `docs/idee/quaderno.md`, file tracciato: il checkout principale resta sporco (regola «main allineato») | **Chiuso (spec §8, criterio 19):** QC6 scrive in `data/quaderno-chat-rapida.md`; le voci vanno nel quaderno con una PR |

## 1. Vincoli per ogni tappa

- Branch da `main` aggiornato, worktree proprio; sezione di spec e `errori.md`; errori nuovi in
  `docs/ottimizzazione/errori-<tappa>.md`. TDD con la prova rossa nella PR.
- **Separata (§1, §3):** niente `Store.messages`, stanze o cronologia; archivio solo `data/chat_rapida.db`, aperto solo da
  `quick_chat_store.py`. **Condivisi:** tetto di spesa, vault, gate, registro firmato.
- **Moduli autorevoli estesi, mai aggirati:** `permissions.py`, `gate.py`, `ledger.py`, `vault.py`, `cost_governor.py`,
  `egress.py`. Non si duplica il catalogo dei modelli (§2).
- Testi salvati sempre redatti (`guardrails.redact`, §3). Errori in italiano con codice stabile (§4).
- Nessuna dipendenza nuova (§1, criterio 22). Python 3.10. Modelli, trasporto, orologio e costi finti; database temporanei.
- Rotte sottili solo del capo (`is_admin` `server.py:372`; criterio 20). Contratti e rotte in
  `.cline/memory/contract-registry.md` e `scripts/verify_contract_registry.py`.
- Primitive di uscita nuove → `tests/uscite_approvate.json` e `tests/test_egress_choke.py`.
- PR: `esecutore-tappa`, `revisore-pr`, `unione-pr`. **Revisione indipendente obbligatoria** per QC3, QC4a, QC4b (§11).
  Ogni tappa aggiorna `docs/roadmap.md` (riga nella descrizione della PR).

## 2. Ordine, dipendenze, file caldi

QC0 → QC1a → QC1b → QC2 → QC3 (in fila: toccano entrambe `quick_chat.py`) → QC4a → QC4b → QC5 → QC6. QC4a non dipende dalla chat: si può anticipare appena #75 è
unita (chiude una falla che c'è già, criterio 24).

PR aperte l'11/12: **#75** (`server.py`, `gate.py`, `permissions.py`, `providers.py`, `store.py`, `mcp_server.py`, `hub.py`,
registro contratti); #77 (`store.py`) è unita e #78 non tocca file di questo piano. Con il piano mappa si condividono `server.py`,
`web/index.html`, `ledger.py`, `permissions.py`: **una sola tappa per volta su un file caldo**.

| Tappa | File caldi | Attende | Modello | Stima |
|---|---|---|---|---|
| QC0 | registro contratti | nessuna | opus | 45 min |
| QC1a | `providers.py` (#75) | QC0 | sonnet | 30 min |
| QC1b | `server.py` (#75), registro contratti | QC1a, #75 | opus | 70 min |
| QC2 | `ledger.py`, `server.py` | QC1b | sonnet | 35 min |
| QC3 | nessuno (`terminal_sessions.py`) | QC2 | opus | 75 min |
| QC4a | `gate.py`, `server.py`, `web/index.html` | #75 | opus | 60 min |
| QC4b | `permissions.py`, `server.py`, registro contratti | QC3, QC4a | opus | 75 min |
| QC5 | `web/index.html` | QC2, QC4b | sonnet | 75 min |
| QC6 | `web/index.html`, `server.py` | QC5 | sonnet | 50 min |

## 3. Tappe

### QC0 — Contratti e archivio separato (spec §3; criteri 1, 2, 5, 6, 16)
- **File:** C `ryzhuk_os/contracts/quick_chat.py` (`QuickChat`, `QuickChatMessage`, `CHAT_TRANSITIONS`; modello
  `contracts/environment.py` e `contracts/campi.py`), `schemas/contracts/quick-chat.schema.json`,
  `ryzhuk_os/quick_chat_store.py` (tabelle `chats`, `chat_messages`, `chat_sources` (§6); `create`, `append`, `close`,
  `recover_interrupted`, `get(after=seq)`, `list`, `rename`, `delete`), `tests/contracts/test_quick_chat.py`,
  `tests/test_quick_chat_store.py`; T registro contratti, `CONTRACT_MODULES`.
- **Vincoli:** ogni messaggio scritto appena arriva; `aperta -> chiusa|interrotta`, fuori tabella errore; redazione dentro
  `append` (non si fida del chiamante): `guardrails.redact` **e** il passaggio sui valori del vault come in `egress.outbound`
  (`egress.py:513`, `secrets()`), perché `redact` da solo non li toglie. Lo stesso vale per l'aggiornamento del parziale.
- **Parziale e `seq`:** `seq` cresce a ogni scrittura nella chat (messaggio nuovo o aggiornamento); la risposta in corso è un
  solo messaggio, creato con `append(parziale=True)` e riscritto per intero con `update_partial(id, testo)` (nuovo `seq`);
  `get(after=seq)` lo restituisce intero. Al riavvio resta com'è, segnato interrotto, senza doppioni.
- **Rossa:** `ModuleNotFoundError: ryzhuk_os.contracts.quick_chat`; poi: segreto finto **registrato nel vault e che non somiglia a nessun pattern** assente dopo riapertura, anche nel parziale (16),
  due `update_partial` e un riavvio lasciano un solo messaggio,
  `search_messages` e `cerca_conversazioni` non trovano nulla (2), chat `aperta` → `interrotta` al riavvio (6), chat vuota.
- **Dipende:** nessuna.

### QC1a — Elenco strutturato dei modelli (spec §2, §4; criterio 3)
- **File:** T `providers.py` (`models_list(store) -> list[dict]` con `provider, model, local, price, available, reason`,
  gemella di `models_menu` `:1360` dalle stesse fonti: `store.credentials()`, `CATALOG`, `pricing.rates`,
  `installed_models` `:1281`); C `tests/test_quick_chat_models.py`.
- **Rossa:** `AttributeError: models_list`; provider senza chiave assente; Ollama spento → locali non disponibili con motivo.
- **Dipende:** QC0.

### QC1b — Servizio, invio, rotte (spec §3, §4, §6.1; criteri 4, 7, 5, 17 in parte, 20 in parte)
- **File:** C `ryzhuk_os/quick_chat.py`, `tests/test_quick_chat_service.py`, `tests/test_quick_chat_api.py`; T `server.py`,
  registro contratti.
- **Rotte:** `GET /api/chat-rapida/modelli`, `POST /api/chat-rapida`, `POST .../<id>/messaggio` (con `request_id`),
  `POST .../<id>/modello` (messaggio `system` con `model_change`), `POST .../<id>/chiudi`, `GET /api/chat-rapida`,
  `GET .../<id>?dopo=seq`, `PATCH .../<id>`, `DELETE .../<id>` (con conferma).
- **Vincoli:** `providers.run` (`:1241`) con agente sintetico `kind="api"`, mai un agente vero; `egress.outbound` è già
  dentro `run`; `cost_governor.guard` prima e `settle(details={"task_id": "chat-rapida:<id>"})` dopo; `ask` o `deny` →
  `CostDenied`, il modello non parte; eventi `quickchat.chunk`/`quickchat.cost` solo `{chat_id, seq}`; titolo = primi 60
  caratteri redatti del primo messaggio, senza modello; il titolo passa dallo stesso filtro di `append`
  (`redact` più valori del vault) e la prova del criterio 16 controlla anche il titolo; `chat_id` di 12 esadecimali; invio al modello e strumenti girano su un thread di sfondo,
  mai nel gestore HTTP (`Gate.ask` blocca fino a 120 s, `gate.py:178`).
- **Rossa:** 404 su `GET .../modelli`; poi segreto finto che arriva redatto al trasporto finto (4), zero chiamate in più per
  il titolo (7), non admin rifiutato, evento senza testo, `POST .../messaggio` che risponde subito
  mentre il trasporto finto è ancora fermo.
- **Dipende:** QC1a, unione di #75.

### QC2 — Contatore e tetto (spec §7; criteri 17, 18)
- **File:** T `ledger.py` (`chat_spent(since)` accanto a `spent_since` `:214`, su `_scan_costs` `:237`, voci con `task` che
  inizia con `chat-rapida:`), `quick_chat.py`, `server.py` (`GET /api/chat-rapida/spesa`), registro contratti;
  C `tests/test_quick_chat_cost.py`.
- **Vincoli:** nessuna logica di tetto nuova (`monthly_cap_eur` `:217`, `usd_per_eur` `:229`); locale = 0 con fonte
  `locale`; senza listino «costo non misurabile», non 0.
- **Rossa:** `AttributeError: chat_spent`; spesa finta oltre il tetto (cambio 1,25) → modello finto mai chiamato.
- **Dipende:** QC1b.

### QC3 — Lettura passiva (spec §5; criteri 8-12, 15)
- **File:** C `ryzhuk_os/quick_chat_readers.py`, `tests/test_quick_chat_passive.py`, `tests/test_architecture_quick_chat.py`;
  T `terminal_sessions.py` (`TerminalSession.peek(cursor)` senza ascoltatore né lock, tupla immutabile
  `(dropped, transcript)` in un attributo; `TerminalSessionManager.snapshot_unlocked`), `hub.py` (`Hub.terminals_snapshot()`: copia di `_terminals` senza
  `read_available`, `write`, `run`), `quick_chat.py`.
- **Vincoli:** connessione `sqlite3.connect(Path(db).as_uri() + "?mode=ro", uri=True)` con `PRAGMA query_only=ON`,
  transazioni brevi con `LIMIT`, mai ripiego su `Store`; vietati `recall`, `search`, `purge_expired`, `ContextBroker`,
  `attach`; memoria con `SELECT` su `shared_memory`, scadenza e `can_read` (`hierarchical_memory.py:56`); tutto passa da
  `guardrails.redact`; fonti in `chat_sources`, non nel registro. Se `peek` non risulta sicuro: solo database e trascrizioni
  salvate (§12 punto 3).
- **Rossa:** il test completo della §5 «Il test che lo dimostra» (impronte, `set_trace_callback`, spie, ascoltatore finto,
  agente finto in turno, `wal_checkpoint(PASSIVE)`, AST): all'inizio `ModuleNotFoundError`.
- **Dipende:** QC1b.

### QC4a — Dettaglio pubblico del gate e registri (spec §6, §6.1; criteri 23, 24 senza eventi della chat)
- **File:** T `gate.py` (`Request` `:33`, `as_dict(public=False)`, `ask(..., public_detail=None)` `:178`, `check` lo inoltra
  solo se non è `None`, `waiting(public=False)` `:216`), `server.py` (`snapshot(public)` `:435`, `_events` `:6109` con
  `public=True`, `_state` `:567` e `GET /api/panel` `:1968` con `public=not is_admin()`; `GET /api/audit` `:3688`, la lista
  `audit` del panel e `GET /api/ledger` `:1948` senza `detail`/`why` per chi non è admin), `web/index.html` (colonne nascoste
  se mancano); C `tests/test_gate_public_detail.py`.
- **Vincoli:** senza `public_detail` il comportamento del gate resta identico (i finti di `tests/test_recinto.py` e
  `tests/test_pg0b_gate_sso.py` non cambiano).
- **Rossa (già rossa su `main`):** riga di un agente con `detail` e `why` privati letta da un non admin su `/api/audit`,
  `/api/panel`, `/api/ledger` (criterio 24); poi `ask` con `public_detail` che pubblica solo quello, `pending` completo.
- **Dipende:** unione di #75. Non dipende dalla chat.

### QC4b — Azioni col gate (spec §4, §6; criteri 13, 14, 20, 23, 24)
- **File:** T `permissions.py` (`quick_chat_agent(store)` sul modello di `assistant_agent` `:860` e `_effective_levels`;
  gruppo «Chat rapida»: `chat_lettura` `default=ON`, `chat_scrittura`), `quick_chat.py`, `server.py`
  (`POST .../<id>/approva`, `GET .../<id>/approvazioni/<richiesta>`), registro contratti; C `ryzhuk_os/quick_chat_tools.py`
  (elenco chiuso della §6), `tests/test_quick_chat_actions.py`.
- **Vincoli:** `Gate.allows` (`:124`): spento → rifiuto con `note_action`; altrimenti **sempre** `Gate.ask`, anche a
  «libero», con `alert_detail="chat rapida: un'azione aspetta il tuo ok"` e `public_detail`; `note_action` solo col
  riassunto pubblico, `why` vuoto; freno (`Gate.paused` `:79`) → rifiuto subito; `chat_lettura` controllata una volta
  all'apertura; evento `quickchat.approval` senza testo; le istruzioni trovate nei dati letti non sono ordini. Chiamate agli
  strumenti con `tools.parse_calls` (scarto 5). Shell, desktop e sessioni **fuori**.
- **Rossa:** con la capacità a «libero» l'azione finta parte senza `Gate.ask` (criterio 13); silenzio = no; avviso finto senza
  testo dell'azione (23); stringa riconoscibile assente da coda eventi e registri (24).
- **Dipende:** QC3, QC4a.

### QC5 — Riquadro flottante (spec §8, §9; criterio 21)
- **File:** T `web/index.html` (riquadro `role=dialog`, spostabile e ridimensionabile; `Ctrl+Maiusc+K`; alla riga `:11961`
  la ricerca aggiunge `&& !ev.shiftKey`; voce in `#menuVoci`/`renderMenu` `:7815`; selettore, contatore, fonti lette,
  [Consenti]/[Nega], pagina elenco); C `tests/test_chat_rapida_browser.py` (modello `tests/test_guscio_browser.py`).
- **Vincoli:** nessuna libreria; `Esc` chiede conferma se c'è un'azione in attesa; il testo si prende con `GET ?dopo=seq`;
  scorciatoia di riserva `Ctrl+/` se Chrome la occupa (prova a mano).
- **Rossa:** oggi `Ctrl+Maiusc+K` apre `cmdwin`.
- **Dipende:** QC2, QC4b.

### QC6 — «Salva», lista completa, documenti (spec §8; criteri 19, 22)
- **File:** T `quick_chat.py`, `server.py` (`POST .../<id>/salva`), `quick_chat_store.py` (ricerca per titolo e testo),
  `web/index.html`, registro contratti, `docs/roadmap.md`, `docs/architettura.md`, `docs/STATO-SVILUPPO.md`;
  C `tests/test_quick_chat_save.py`.
- **Vincoli:** salvare è un'azione (`Gate.ask`, registro); memoria con `HierarchicalMemory.remember` e livello scelto dal
  capo; `saved_to` aggiornato; nessuna cancellazione automatica (§12 punto 2).
- **Rossa:** `data/quaderno-chat-rapida.md` (cartella dati temporanea) invariato senza ok, con una voce datata e redatta
  dopo l'ok; `docs/idee/quaderno.md` mai toccato.
- **Dipende:** QC5.

## 4. Fine del progetto

CI verde su `main`; prova reale della plancia solo a progetto finito (scorciatoia in Chrome, un modello locale e uno remoto);
retrospettiva in `docs/ottimizzazione/chat-rapida.md`; `python -I scripts/riunisci_errori.py`; nessun branch o worktree
rimasto.

## 5. Registro di avanzamento

| Tappa | PR | Stato | Token | Durata |
|---|---|---|---|---|
| QC0 | | da fare | | |
| QC1a | | da fare | | |
| QC1b | | da fare (attende #75) | | |
| QC2 | | da fare | | |
| QC3 | | da fare | | |
| QC4a | | da fare (attende #75) | | |
| QC4b | | da fare | | |
| QC5 | | da fare | | |
| QC6 | | da fare | | |

## 6. Rischi aperti

| Rischio | Cosa si fa |
|---|---|
| `peek` senza lock non sicuro | ripiego deciso dal capo (§12 punto 3) |
| Togliere `detail`/`why` ai non admin cambia pagine esistenti | test del browser in QC4a |
| La chat legge tutto anche con modello remoto | dichiarato (§6.1, §12 punto 4); redazione e filtro d'uscita |
| `Ctrl+Maiusc+K` presa dal browser | riserva `Ctrl+/` (§9) |

Le decisioni di spec (approvate dal capo l'11/12/2026): `2026-12-11-decisioni-spec-chat-mappa.md`.
