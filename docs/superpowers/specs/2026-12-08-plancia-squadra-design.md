# Spec — Plancia della squadra

Data: 2026-12-08. Stato: bozza per l'ok del capo. Repo verificato a `main` @ `cb71afd`.
Fonti di partenza: `tmp/piano/decisioni-capo.md` (visione e scelte), `tmp/piano/critica.md`, `tmp/piano/uffici.md`,
`tmp/piano/modelli.md`, `tmp/piano/piano.md`, `tmp/riuso/A..G-*.md`.
Regola di lettura: ogni riferimento `file:riga` è verificato su `cb71afd`; ogni fatto esterno ha un link.

## 1. Obiettivo e cosa cambia per il capo

**Obiettivo.** Il capo parla con UN solo capo-squadra. La squadra lavora, si vede lavorare in tempo reale, e non
spende un centesimo fuori dal tetto di 10 €/mese. Gli uffici spariscono: restano squadre con ruoli e modelli.

**Scoperta importante (onestà, riuso).** Metà della visione esiste già nel codice, ma è scollegata o nascosta:
- la gerarchia Direttore → Capo Reparto → specialisti è in `ryzhuk_os/organization.py:29-229`
  (`OrganizationCoordinator`), già collegata al server (`ryzhuk_os/server.py:263`);
- la chat con un solo interlocutore c'è: `POST /api/director/say` (`server.py:948`) e
  `POST /api/rooms/(id)/say` (`server.py:1100`, usa `room_chat` se la stanza ha un capo, `server.py:1110-1111`);
- gli specialisti già non vedono il lavoro degli altri: ognuno riceve solo il suo incarico su un thread privato
  `organization.internal.work:<stanza>:<agente>` (`organization.py:157`);
- bus messaggi tra agenti con conferma (`agent_message_bus.py`, 332 righe), casella per agente (`agent_inbox.py`),
  casella del capo con approvazioni legate all'hash (`owner_inbox.py:44-72`) e `LeadAgent` (`lead_agent.py:50-160`)
  esistono. Stato del collegamento a `server.py`, verificato su `cb71afd`:
  - `AgentMessageBus` **è già istanziato**: `GovernedAgentRuntime` lo crea (`governed_runtime.py:16,75`,
    `self.bus`) e il server crea il runtime (`server.py:109,493`, `GOVERNED_RUNTIME`);
  - `OwnerInbox` **è già istanziato**: vive in `cognitive_service.py:15,27` (`SERVICE.inbox`), importato dal server
    (`server.py:100`) e già usato da `hub` per le richieste `ask` (`hub.py:51,556`);
  - `AgentInbox` e `LeadAgent` non sono collegati a `server.py` (compaiono in `agent_orchestrator.py`,
    `execution_engine.py`).
  Regola: si **collegano le istanze esistenti** (`GOVERNED_RUNTIME.bus`, `cognitive_service.SERVICE.inbox`), non se
  ne creano di seconde: una seconda istanza aggirerebbe conferme e richieste già in uso.
Quindi il lavoro è soprattutto **collegare, mostrare e blindare il tetto**, non riscrivere.

| Oggi (prima) | Dopo |
|---|---|
| 5 uffici fissi (`contracts/work_order.py:12-17`) e pannello Uffici (`ryzhuk_os/web/index.html:2668-2752`) | Squadre = stanze (`rooms`) con un capo-squadra; uffici tolti, ruoli e assegnazione modelli tenuti |
| Chat col Direttore o con una stanza; i passaggi interni (`organization.internal.*`) non si vedono | Una chat col capo-squadra; sotto, le conversazioni tra agenti visibili in sola lettura |
| Nessuna bacheca | Due bacheche private (agente→capo umano, agente→capo-squadra) e una bacheca comune dove gli agenti scrivono |
| Modifiche ai file: diff a fine lavoro | Editor live: guardi mentre scrive; ogni modifica è una proposta che approvi (`native_edit.py:41-62`) |
| Tetto aggirabile da 5 punti + riserva e ritentativi (sez. 5) | Ogni chiamata a pagamento passa da un'unica porta del governor; test di architettura lo garantisce |
| Agenti esterni (Claude Code, Codex…) fuori da `gate` e dal tetto (`external_engines.py:15-21`) | Agenti esterni pilotati, con permessi via `gate.py` e budget per esecuzione |
| Abbonamenti non usati | Abbonamenti usati solo nei modi consentiti dai termini (sez. 5) |
| Un messaggio alla volta, nessuna nozione di progetto | Un progetto dall'inizio alla fine: richiesta, idea, spec, piano a tappe, esecuzione, verifica, consegna (sez. 6bis) |
| Ambienti cloud scollegati dalla plancia | Il cloud è un esecutore dietro lo stesso contratto dei locali, dentro permessi, tetto e gate (sez. 7) |

## 2. Schermata principale

Una pagina, tre colonne. Larghezza stretta: le colonne diventano schede.

```
+------------------------------------------------------------------------------------------+
| Squadra: [Sito di prova v]  Capo-squadra: [Sonnet 5.5 v]  Spesa mese: 3,12 / 10,00 EUR [||]|
+------------------------------+-------------------------------+---------------------------+
| CHAT CON IL CAPO-SQUADRA     | EDITOR LIVE                   | BACHECHE                  |
|                              | file: web/index.html  (live)  |                           |
| Tu: rifai la pagina prezzi   |  12  <section id="prezzi">    | [Comune] [Al capo-squadra]|
| Capo: ok, 3 passi:           |  13 -  <h2>Prezzi</h2>        | [Al capo (umano)]         |
|   1. Ana scrive i testi      |  13 +  <h2>Listino</h2>  <-   |  Comune (tutta squadra):  |
|   2. Bo fa il layout         |  ...                          |  - Stato: Ana 60%         |
|   3. io rivedo               | Proposta #42 di Bo (2 file)   |  - Risultato: testi pronti|
| [Approva piano] [Modifica]   | [Accetta] [Rifiuta] [Commenta]|  Privata Bo -> Capo:      |
|                              |                               |  - "dubbio sui colori"    |
| > scrivi al capo-squadra...  |                               |  (gli altri non la vedono)|
+------------------------------+-------------------------------+---------------------------+
| CONVERSAZIONI TRA AGENTI (sola lettura, filtrabili)                                       |
| 10:02 Capo -> Ana  incarico: testi pagina prezzi                         [apri thread]    |
| 10:03 Capo -> Bo   incarico: layout                                      [apri thread]    |
| 10:05 Bo   -> Capo umano (privata) dubbio sui colori                     [apri thread]    |
| 10:06 Ana  stato: in corso 60%   costo 0,02 EUR   modello: Haiku 5.5                      |
+------------------------------------------------------------------------------------------+
```

Regole della schermata:
- **Chat:** il capo scrive solo al capo-squadra. Riuso: `POST /api/rooms/(id)/say` (`server.py:1100`) e il
  `room_chat` di `organization.py:105`. Le richieste di approvazione arrivano qui come schede con
  Accetta / Modifica / Rispondi / Ignora (modello di langchain-ai/agent-inbox, sez. 10).
- **Bacheche private: due canali distinti** (scelta del capo, 08/12). La visione dice «privata
  agente→capo (gli altri agenti non la vedono)»; il capo-squadra è a sua volta un agente, quindi:
  - `private_to_owner`: agente→capo umano. Il capo-squadra **non** la vede;
  - `private_to_lead`: agente→capo-squadra. Il capo umano la vede sempre; gli altri agenti no.
  Garanzia nel contesto del prompt, sez. 4.
- **Bacheca comune (collaborazione orizzontale):** obiettivo, decisioni, stato. Tutti gli agenti della squadra la
  leggono **e ci scrivono** post tipizzati (`stato`, `domanda`, `risultato`, `decisione`). Il capo-squadra modera
  (può fissare, archiviare o rispondere); il capo umano scrive quando vuole.
- **Scelta del modello:** il selettore accanto al capo-squadra (e uno per ogni membro, nella scheda dell'agente)
  elenca i modelli di `CATALOG` (`providers.py:59`) e salva con `POST /api/offices/staff` (`server.py:6598`),
  letto con `GET /api/offices/staffing` (`server.py:6584`). Resta valido dopo la rimozione del pannello Uffici
  (sez. 3). Prima, `CATALOG` va aggiornato con i modelli attuali (`tmp/piano/modelli.md`): da lì dipende il test
  «modello fuori `CATALOG`».
- **Editor live:** CodeMirror già presente in `ryzhuk_os/web/vendor/codemirror`. Si guarda in diretta; il capo modifica solo
  creando una proposta (`EditProposal`, `native_edit.py:41`) che l'agente o il capo applica dopo approvazione.
  **Prerequisito, prima tappa dell'editor:** rendere verde `native_edit` su Windows. Oggi 10 righe `windows` di
  `scripts/tests_baseline.txt` (righe 20-29: `TestSelfEdit` x4, `test_selfedit_native_collision` x5,
  `test_native_edit_routes.test_unchanged_operator_save_preserves_revision`) sono rosse sul PC del capo
  («il file e' cambiato da quando lo hai aperto»; sha256 diverso dopo un salvataggio non modificato). La
  riparazione parte dagli editblock di Aider (`editblock_coder.py`, riga della sez. 10.2: blocchi SEARCH/REPLACE
  con aggancio tollerante, test copiati) dentro `NativeEditor`, e prima trova la causa (a oggi «non indagata»).
  Senza questa tappa l'editor live non è provabile sul PC del capo (criterio 12).
- **Conversazioni tra agenti:** mostra i thread `organization.internal.*` (`organization.py:139,157,164,190,217`)
  oggi invisibili. Sola lettura. Filtro per agente, costo e modello di ogni turno.
- **Cambio di comportamento di `room_chat`:** oggi `room_chat` esegue il piano senza chiedere (`organization.py:105-164`).
  Dopo: il capo-squadra riformula, mostra il piano e **non assegna nessun incarico finché il capo non preme
  «Approva piano»**. Test: con `room_chat` e un modello finto, senza ok nessun incarico parte (nessuna chiamata a
  `gate.may_start`, nessun thread `work:<stanza>:<agente>`); con ok parte un incarico per agente.
- **Pulsante pausa [||]:** ferma la squadra; riuso del nucleo ferma/riprendi della PR #5 (commit `cb71afd`).

## 3. Squadre e ruoli (Uffici → Squadre)

**Scelta del capo** (`decisioni-capo.md`): siti e sportello tolti; ruoli e assegnazione modelli tenuti e
rinominati; `division_bundle` tenuto; la scelta del modello dalla plancia resta garantita.

**Squadra = stanza esistente.** Le stanze hanno già capo (`ROOM_LEAD_PREFIX`, `organization.py:8`), membri e chat.
Non serve una tabella nuova: si rinomina in interfaccia «Reparto/Stanza» → «Squadra».

| Si tiene (rinominato) | Si toglie |
|---|---|
| Ruoli e profili (`offices.py:410-425`, `OFFICE_PROFILES`) → «ruoli di squadra» | Pannello Uffici `ufficiPanel` (`ryzhuk_os/web/index.html:2668-2752`) |
| Assegnazione modelli ai ruoli: `GET /api/offices/staffing` (`server.py:6584`), `POST /api/offices/staff` (`server.py:6598`) | Siti e sportello degli uffici (elenco n. 1–29 di `tmp/piano/uffici.md`) |
| `division_bundle` (contratto) | `POST /api/offices/generate` (`server.py:6259`, chiamata a pagamento a `:6280`), buco del tetto |
| `GET /api/offices` (`server.py:6253`) come sola lettura, poi alias `/api/squads/roles` | Valori `WEB`, `DESIGN`, `STRATEGY`, `CONTENT` come uffici scrivibili |

**Migrazione di enum e contratti (senza migrare i dati).**
- `Office` (`contracts/work_order.py:12-17`): per i nuovi oggetti si usa solo `DIRECTION`. I valori vecchi restano
  nell'enum come **legacy di sola lettura**: le righe già salvate si leggono senza errori.
- `profile_for` (`offices.py:420-425`) oggi dà errore se l'ufficio non è nel catalogo; con i valori legacy deve
  ricondurli al profilo `DIRECTION` (test: riga legacy `web` letta senza `KeyError`; chiamata in `governor.py:215`).
- `Handoff` (`contracts/handoff.py:53-54`): oggi rifiuta un passaggio tra lo stesso ufficio
  («a handoff must cross two different offices»). Con un solo ufficio ogni passaggio fallirebbe
  (`collaboration.py:113-114` ha lo stesso controllo). Diventa: **un passaggio deve cambiare ruolo o agente**
  (`from_role != to_role or from_agent != to_agent`), non ufficio. Campi `from_office`/`to_office` restano per
  compatibilità.
- `governor.py:199`: `plan(..., owning_office=Office.WEB)` → predefinito `Office.DIRECTION`.
- `schemas/action_plan.schema.json:11-12` e `assistant_adapter.py:527` (`create_task`, tag `[office]`): accettano ancora i valori
  vecchi in lettura, scrivono solo `direction` (da `tmp/piano/uffici.md`).
- Fixture e test da aggiornare: `invalid-missing-actor.json` e `invalid-uppercase-extension.json` (non i `valid-*.json`),
  `MANIFEST.sha256` (da rigenerare), `tests/contracts/test_cloudevent_parity.py:34-37` e
  `tests/contracts/test_assistant_contracts.py`.
- **Scelta del modello senza il pannello Uffici:** vedi sez. 2 (selettore nella plancia) e criterio 14 della sez. 13.

## 4. Capo-squadra e collaborazione

**Deleghe.** Il capo-squadra riceve il messaggio del capo, fa un piano (`LEAD_SYSTEM`, `organization.py:12`),
lo mostra in chat, e con l'ok del capo assegna un incarico per agente (`organization.py:157`). Riuso:
`room_chat` (`organization.py:105`). Ogni avvio passa da `hub.gate.may_start(agent)` (`organization.py:95-104`,
`gate.py:94`).

**Passaggi di consegne.** Un agente passa lavoro a un altro con un `Handoff` (contratto esistente,
regola nuova della sez. 3). Il passaggio va sempre in copia al capo-squadra e compare nelle conversazioni.

**Messaggi tra agenti.** Si usa l'`AgentMessageBus` già istanziato (`GOVERNED_RUNTIME.bus`, sez. 1;
`agent_message_bus.py:148` `subscribe`, `:160` `publish`, `:190` `pending`, `:228` `ack`) e lo si espone alla
plancia: ogni messaggio è un `EventEnvelope` con conferma. Ogni messaggio ha un campo `channel` (sez. 9) che decide
chi lo riceve nel prompt. Le richieste al capo usano `cognitive_service.SERVICE.inbox` (`OwnerInbox`).

**Chi vede cosa (tabella privacy per canale).** «Vede» = il contenuto entra nel contesto (prompt) di
quell'agente. Il capo vede tutto nella plancia: `publish` (`server.py:236`) manda ogni evento solo al suo browser.

| Canale | Chi scrive | Capo (umano) | Capo-squadra | Agente autore | Altri agenti della squadra | Agenti di altre squadre |
|---|---|---|---|---|---|---|
| Chat capo ↔ capo-squadra | capo, capo-squadra | sì | sì | — | no (solo l'incarico derivato) | no |
| Bacheca privata agente→capo umano (`private_to_owner`) | agente, capo | sì | **no** | sì | **no** | no |
| Bacheca privata agente→capo-squadra (`private_to_lead`) | agente, capo-squadra, capo | sì | sì | sì | **no** | no |
| Bacheca comune della squadra (post `stato`, `domanda`, `risultato`, `decisione`) | agenti della squadra, capo-squadra (modera), capo | sì | sì | sì | sì | no |
| Incarico (thread `work:<stanza>:<agente>`) | capo-squadra | sì | sì | sì | no | no |
| Passaggio di consegne (Handoff) | agente | sì | sì (copia) | sì | solo il destinatario | no |
| Proposta di modifica (editor) | agente o capo | sì | sì | sì | solo se tocca un file condiviso (lease) | no |
| Segreti (`vault.py`) | capo | solo nome, mai valore | no | no | no | no |

**Come si garantisce.** Un'unica funzione costruisce il contesto di ogni agente da un filtro per canale
(estende `context_builder.build_context`, `context_builder.py:94`). Test di contratto: un messaggio nella bacheca
privata di A non compare mai nel prompt di B (stesso filtro anche per `organization.py:157`). Il test è a tabella, una riga per canale e ruolo, compresi i due canali privati.

**Privacy dei dati: dato → percorsi nel codice → controllo → test.** Riferimenti verificati su `cb71afd`. «Esiste»
= già nel codice; «da fare» = lo spec lo introduce e il test lo impone.

| Dato | Percorsi nel codice (file:riga) | Controllo che lo impedisce | Test |
|---|---|---|---|
| Chiave API del vault | Letta da `store.credential_secret` (`store.py:791`) e usata in `assistant_adapter.py:1074,1077,1187`, `completion.py:104,120`, `embeddings.py:119`, `hub.py:614,977`, `mission.py:389,682`, `router.py:181,242`; a valle, in chiamata a `providers.run` (`providers.py:1159`) | Esiste: i segreti vanno solo nell'intestazione della chiamata. Da fare: la chiave non entra mai nei log, nei messaggi né negli eventi SSE (`publish`, `server.py:236`); tutte le chiamate passano dalla porta unica `guard` (sez. 5), che non registra la chiave | Nuovo: scansione di log, ledger ed eventi emessi durante una chiamata finta con chiave sentinella; la sentinella non compare |
| Chiavi passate a claude, codex, gemini, copilot | Oggi `subprocess.Popen` in `providers.py:954` eredita l'intero ambiente del processo; il comando è costruito a `providers.py:941` e sostituisce `{prompt}` **nella riga di comando** | Da fare: il driver (sez. 5, 7) passa le chiavi **solo come variabili d'ambiente del sottoprocesso** con un `env` esplicito e minimo, e il prompt solo su stdin; mai `{prompt}` né chiavi negli argomenti | Nuovo: CLI finta che stampa i propri `argv` e il proprio `environ`; il test verifica argv senza chiavi né prompt e `environ` con la sola variabile attesa |
| Codice del repo mandato a una CLI di terzi | La CLI parte con `cwd` del worktree (`providers.py:962`, `params["cwd"]`); `worktree.py:1-8` è il recinto dei percorsi | Da fare: la CLI vede **solo il worktree dell'agente**, senza `.env`, `data/` e `vault`; elenco di esclusione nel contratto `ExternalAgentRun` | Nuovo: worktree creato da un repo con `.env`, `data/x.db`, `vault/k`; nessuno di questi esiste nel worktree della CLI finta |
| Bacheca privata di un agente nel prompt di un altro | Unico punto che costruisce il contesto: `context_builder.build_context` (`context_builder.py:94`); incarichi: `organization.py:157` | Da fare: un solo filtro per canale (`visible_to`, sez. 9); nessun altro percorso concatena testi di bacheca nel prompt | `tests/contracts/test_channel.py::test_visibility_table` e test di architettura: nessun altro modulo costruisce prompt da `BoardPost` |
| `data/` reale | I test del server non scrivono più nei `data/` veri (commit `bb15bb5`) | Esiste per i test del server; da fare per i test nuovi: ogni test usa una cartella temporanea | Nuovo: test di architettura che fallisce se un test apre un percorso sotto `data/` del repo; i test nuovi della plancia lo rispettano |

**Conflitti sui file.** Due agenti non modificano lo stesso file insieme: lease del file (idea di mcp_agent_mail,
sez. 10) sopra il lock di `native_edit.py:184` (`_lock`).

## 5. Provider: API, abbonamenti, locali

**Tre strade, una sola porta dei costi.**

| Strada | Come si chiama | Costo sul tetto | Già nel codice |
|---|---|---|---|
| API a consumo (Anthropic, OpenAI, Gemini, DeepSeek, OpenRouter) | `providers.run` → `_anthropic`, `_ollama`, compatibili OpenAI | sì, stimato prima e registrato dopo | `providers.py:1159-1176`; `CATALOG` `providers.py:59` |
| Abbonamento tramite CLI ufficiale pilotata | agente `kind="terminal"`: prompt su stdin, risposta su stdout | 0 € marginali, ma quota del piano; si registra il consumo | `providers.py:915` (`_terminal`), `providers.py:1019` (`_absorb_stream_json`, formato stream-json di Claude Code) |
| Locale (Ollama) | `_ollama` | 0 € | `providers.py:1174-1175` |
| Sessione web nel browser (Playwright) | `kind="browser"` | — | `providers.py:1060-1068`: il codice stesso dice che «diversi servizi vietano l'uso automatico nei termini» |

**Abbonamenti: il token diretto è consentito?** Verificato sul web oggi (2026-12-08).

| Abbonamento | Token diretto in Ryzhuk | Strada consentita | Fonte |
|---|---|---|---|
| Claude Free/Pro/Max/Ultra | **No.** L'OAuth è «exclusively» per Claude Code e app native; vietato «route requests through Free, Pro, Max, or Ultra plan credentials» e «collect, store, or intermediate Claude.ai credentials or session tokens» | **Solo Claude Code, binario non modificato, con il login del capo**, pilotato da Ryzhuk (`claude -p`, stream-json). Il testo dice che non è vietato a un utente usare «the unmodified Claude Code binary with their own Claude subscription». Agent SDK: per chi sviluppa prodotti serve la chiave API | [code.claude.com/docs/en/legal-and-compliance](https://code.claude.com/docs/en/legal-and-compliance), sezione «Authentication and credential use» |
| ChatGPT (Plus/Pro…) con Codex | **Sì, tramite Codex con token di accesso, solo in script fidati.** Fuori da Codex no: i termini vietano di «Automatically or programmatically extract data or Output» (scraping) e di condividere le credenziali. La guida dice che i token di accesso Codex sono «intended for trusted scripts, schedulers, and private CI runners»: è un uso diretto consentito | **Codex CLI** con login ChatGPT, oppure il token di accesso Codex in uno script fidato (il driver di Ryzhuk, sul PC del capo). Per l'automazione la guida consiglia anche la chiave API | [openai.com/policies/row-terms-of-use](https://openai.com/policies/row-terms-of-use/); [learn.chatgpt.com/docs/auth](https://learn.chatgpt.com/docs/auth) |
| Google AI Pro/Ultra, Code Assist individuale | **No.** Accedere ai servizi di Gemini CLI con software di terzi «is a violation of applicable terms», con rischio di sospensione dell'account | **Gemini CLI** con l'account Google, usata dal capo a mano. **Non verificato:** nessuna fonte consultata dice che un altro programma può pilotarla in modo headless; finché non c'è la fonte, il pilotaggio da Ryzhuk è solo con la chiave API Gemini (termini API, livello gratuito) | [geminicli.com/docs/resources/tos-privacy](https://geminicli.com/docs/resources/tos-privacy) |
| GitHub Copilot (Pro/Pro+) | **Non documentato, non vietato:** il token diretto non è né previsto né vietato nelle fonti consultate → solo CLI `-p` (decisione sez. 14); nel frattempo non si usa | **Copilot CLI** in modo programmatico (`-p`), documentato per script e CI. Il consumo delle «premium requests» non è nella pagina citata: da verificare sulla pagina delle richieste premium prima di contarlo | [docs.github.com … run-cli-programmatically](https://docs.github.com/en/copilot/how-tos/copilot-cli/automate-copilot-cli/run-cli-programmatically) |
| DeepSeek | non c'è abbonamento per l'API | API a consumo | fonte in `tmp/piano/modelli.md` (api-docs.deepseek.com); non riverificata oggi |

Conseguenze per il codice:
- La scelta del capo «diretto dove consentito» si applica così, provider per provider (decisione sez. 14):
  - **Claude:** token diretto vietato (fonte sopra); solo Claude Code ufficiale;
  - **ChatGPT/Codex:** **non** è vero che tutti vietano il token diretto: per Codex la guida citata ammette i token
    di accesso negli script fidati; il divieto di scraping riguarda l'estrazione automatica dal sito, non Codex;
  - **Gemini:** token diretto vietato (software di terzi); CLI da verificare; chiave API ammessa;
  - **Copilot:** non documentato e non vietato; CLI `-p` documentata; token diretto non usato (decisione sez. 14); si rivaluta solo se GitHub lo documenta.
- `kind="browser"` resta disattivato per Claude.ai, ChatGPT e Gemini: è uso automatico vietato. Si tiene solo per
  siti che lo permettono.
- Claude in abbonamento: **mai** un client che si presenta come Claude Code. Ryzhuk avvia il binario ufficiale e
  legge il suo stream-json; i permessi degli strumenti passano da `gate.py` (sez. 7).

**Tetto 10 €/mese: un'unica porta.**
Oggi il governor dei costi è `cost_governor.estimate(store, GovernorRequest)` (`cost_governor.py:19,63`); il tetto
mensile non esiste. Buchi verificati, tutti chiamate a pagamento senza governor:

| # | Dove | Cosa fa |
|---|---|---|
| 1 | `server.py:4402` | playground: `providers.run(` diretto |
| 2 | `server.py:6280` | `POST /api/offices/generate` (`:6259`): `providers.run(` diretto (sparisce con la sez. 3) |
| 3 | `mission.py:688` | `_summarize_log`: `providers.run(` col modello del capo |
| 4 | `completion.py:104` | completamento FIM: `httpx.post(base + "/beta/completions"` |
| 5 | `embeddings.py:119` | embedding OpenAI: `httpx.post(url` |
| + | `hub.py:1049` | riserva: `providers.run(backup,` senza controllo |
| + | `hub.py:955-958` | fino a 5 ritentativi; il governor è consultato una volta per job (`hub.py:1493`) |
| + | `store.py:1047-1051` | spesa calcolata solo sui messaggi `role = 'agent'`: sottostima |
| + | `external_engines.py:107-108` | budget controllato solo dopo l'esecuzione (`cost_eur > max_cost_eur`) |
| + | `provider_executor.py:176,225` | `urllib.request.urlopen` verso `api.anthropic.com`: oggi codice morto (nessuno lo importa), ma il test AST lo segnala; si cancella o passa da `guard` |

Progetto:
- Nuova funzione `cost_governor.guard(store, request) -> Reservation` e `settle(reservation, usage)`. `guard` nega
  se la spesa del mese più la stima pessimistica supera `governor.monthly_cap_eur` (predefinito 10). La stima si fa
  in USD con i prezzi esistenti e si converte con un cambio impostato a mano (`governor.usd_per_eur`).
- **Aggancio alla porta esistente.** `guard` viene chiamata **dentro** `hub._governor_check` (`hub.py:533-560`),
  non accanto: così restano l'override dei profili di comportamento e l'invio degli `ask` alla Owner Inbox
  (`hub.py:556`). La porta ha due chiamanti, entrambi da tenere: la compattazione (`hub.py:618`) e il job
  (`hub.py:1493`). Test: un profilo con override `ask` dà ancora `ask` passando da `guard`.
- Ogni ritentativo e ogni riserva chiamano di nuovo `guard`. **Riserva a pagamento di un agente locale:** se il
  titolare è un agente Ollama (0 €) e la riserva è a pagamento (`hub.py:1049`), il risultato è `ask`, non un
  passaggio silenzioso.
- **Registro costi unico: `ledger.py`** (voce di tipo costo, scritta da `settle`). `Store.spent_today`
  (`store.py:1047`) e la spesa del mese leggono da lì tutte le chiamate, non solo `role='agent'`; ci entrano
  anche playground, `_summarize_log` e FIM, e il `acknowledge_unconfirmed` della PR #5. `CostLedgerEntry`
  (`contracts/costs.py:72`) è il formato della voce. Sez. 13 usa lo stesso nome.
- **Agenti esterni a pagamento: regola del contatore.** Un agente esterno con chiave API parte solo se esiste un
  contatore di costo in tempo reale; altrimenti la modalità `api_key` è **bloccata** e resta `subscription` o `ask`.

  | CLI | Modo `api_key`: contatore e limite | Modo `subscription` |
  |---|---|---|
  | Claude Code | `--max-budget-usd` («Stop the run once estimated spend on API calls reaches this amount», [cli-reference](https://code.claude.com/docs/en/cli-reference)) più lettura del JSONL di sessione | 0 €, consumo registrato |
  | Codex | Contatore in tempo reale con ccusage o analogo, se supporta il formato dei log di Codex: **da verificare nella tappa della CLI**. Senza contatore verificato: bloccato | 0 € marginali, consumo registrato |
  | Gemini CLI | Idem: contatore verificato, oppure bloccato | non pilotabile finché manca la fonte (tabella sopra) |
  | Copilot CLI | Idem: contatore verificato, oppure bloccato | 0 € marginali, quota in premium requests da verificare |

  Dove il contatore c'è, il driver lo legge ogni pochi secondi e **ferma l'agente** (stessa uccisione del processo
  del watchdog di `providers.py`) quando la spesa raggiunge la riserva presa da `guard`. Dove manca, l'avvio passa
  solo con `ask` più timeout, e `guard` addebita **tutto il costo pessimistico** in anticipo; `settle` rimborsa la
  parte non usata solo se il contatore la prova.
- **Nessun file del progetto cambia prima dell'approvazione.** Le CLI scrivono solo nel worktree dell'agente; il
  checkout del progetto cambia solo quando la proposta è approvata (`EditProposal` → `apply`, `native_edit.py:238`).
  Prova: criterio 15 della sez. 13 (CLI finta che scrive nel worktree).
- **Test di architettura:** un test AST scorre `ryzhuk_os/` e fallisce se `providers.run(`, `httpx.post(`,
  `httpx.Client`, `urllib.request.urlopen` verso un provider, **o `subprocess.Popen`/`subprocess.run` che avviano
  `claude`, `codex`, `gemini` o `copilot`**, compaiono fuori da un elenco chiuso di moduli che chiamano `guard`.
  L'avvio delle CLI a pagamento è ammesso solo nel modulo del driver, che chiama `guard`.
- Un `acknowledge_unconfirmed` della PR #5 oggi non scrive nel ledger (`decisioni-capo.md`, punto basso): si
  corregge nella stessa tappa, con `ledger.py`.

## 6. Tempo reale

**Base esistente (si estende, non si cambia).** SSE scritto a mano con la stdlib:
- `publish(message)` (`server.py:236`) mette ogni messaggio JSON nella coda di ogni browser collegato; una coda
  piena viene svuotata e il browser riparte da uno snapshot completo (`server.py:244-250`, `RESYNC` a `:232`);
- `GET` dello stream: `_events()` (`server.py:5885`) con snapshot iniziale, keepalive e `queue maxsize=256`;
- `event_buffer.py` (49 righe): backpressure, dead-letter, ripresa idempotente per `event_id`.
Niente WebSocket nuovo per la plancia: SSE basta (un solo osservatore, il capo). `ws.py` (137 righe) resta per il
terminale.

**Eventi nuovi** (campo `kind`, payload piccolo; il testo lungo si legge via API con l'id):

| `kind` | Quando | Cosa mostra la plancia |
|---|---|---|
| `squad.chat` | messaggio capo ↔ capo-squadra | colonna chat |
| `squad.board` | post su bacheca comune o privata (campo `channel`) | colonna bacheche |
| `squad.agentMessage` | messaggio tra agenti (bus) o turno su thread `organization.internal.*` | striscia conversazioni |
| `squad.agentStatus` | agente: in coda, al lavoro, in attesa di ok, fermo, errore | stato e percentuale |
| `squad.turnCost` | dopo `settle` (sez. 5) | costo del turno, modello, spesa del mese in alto |
| `edit.live` | l'agente scrive su un file (diff a blocchi, al massimo ogni 300 ms); sorgente: vedi sotto | editor live |
| `edit.proposal` | nuova proposta o cambio stato (aperta, accettata, rifiutata, applicata) | scheda Accetta/Rifiuta |
| `gate.ask` | `gate.ask` (`gate.py:145`) attende una risposta | scheda di approvazione in chat |
| `squad.checkpoint` | checkpoint salvato (sez. 8) | segno sulla linea del tempo |

**Flusso di un messaggio del capo.**
1. `POST /api/rooms/(id)/say` (`server.py:1100`) → `squad.chat`.
2. Il capo-squadra pianifica (thread `lead-plan`, `organization.py:139`) → `squad.agentMessage` e scheda «Approva piano».
3. Per ogni incarico (`organization.py:157`) → `squad.agentStatus` e, a ogni turno, `squad.turnCost`.
4. Scritture su file → `edit.live`; modifica finale → `edit.proposal`.
5. Sintesi (`organization.py:164`) → `squad.chat`.

**Da dove nasce `edit.live`.** Due sorgenti, un solo evento:
- agenti interni: un hook in `NativeEditor` (`native_edit.py:62`) emette l'evento a ogni scrittura;
- CLI esterne (Claude Code scrive da sé, fuori da `NativeEditor`): un **osservatore del worktree a polling**
  (solo stdlib, ogni 300 ms, confronto di hash e mtime dei file del worktree dell'agente) calcola il diff ed emette
  `edit.live`. Il polling non scrive mai: guarda soltanto.
Criterio: sez. 13, criterio 16 (agente finto che scrive un file; l'evento arriva entro 1 s per entrambe le sorgenti).

**Regole.** Ogni evento porta `event_id` (idempotenza via `event_buffer.py`), `squad_id`, `agent_id`, `channel`.
Il browser non ricostruisce lo stato dagli eventi: alla riconnessione rilegge lo snapshot (comportamento già
esistente). Un test controlla che ogni `kind` nuovo abbia lo schema in `schemas/contracts/` (sez. 9).

## 6bis. Un progetto dall'inizio alla fine

Finora un messaggio = un giro. Il capo vuole un progetto intero: **richiesta → idea → spec → piano a tappe →
esecuzione per squadre → verifica → consegna**. Il capo-squadra tiene il filo; la plancia mostra la fase.

**Dove vive lo stato (simboli verificati su `cb71afd`).** Il progetto è un work order «radice» nel
`WorkflowStore` (`durable.py:307`); ogni incarico a una squadra è un work order figlio (collegato da
`payload["project_id"]`, campo nuovo nel payload, non una tabella nuova). Gli stati sono quelli di `TRANSITIONS`
(`durable.py:92`), che il `WorkflowEngine` applica con controllo di policy (`apply`, `durable.py:1004`;
`_check_policy`, `:1061`) e il `WorkflowStore` salva come `WorkflowCheckpoint` (`checkpoint`, `:366`;
`latest_checkpoint`, `:546`; `transitions`, `:655`). Gli stati non distinguono idea, spec e piano: lo fa
`payload["phase"]` del checkpoint (schema `project-phase.schema.json`, sez. 9). L'elenco dei progetti e le spese
si leggono dallo `Store` (`missions`, `store.py:3215`; `mission_spent`, `:1069`); le fasi nuove non toccano la
missione esistente (`mission.start`, `mission.py:926`).

| Fase | Stato in `WorkflowStore` (`TRANSITIONS`) | `payload["phase"]` | Cosa vede il capo | Serve il suo ok? |
|---|---|---|---|---|
| 1. Richiesta | `draft` → `clarified` (`waiting_input` se il capo-squadra ha domande) | `request` | La richiesta riformulata in chat; domande a scelta con opzione consigliata | No: risponde alle domande |
| 2. Idea | `scoped` → `risk_assessed` | `idea` | Scheda «Idea»: obiettivo, vincoli, rischi, costo stimato rispetto al tetto | **Sì, «Approva idea»** (come da quaderno: il capo approva idea, spec e prodotto) |
| 3. Spec | `planned` | `spec` | Il documento di spec in bacheca comune, con le differenze rispetto alla versione precedente | **Sì, «Approva spec»** |
| 4. Piano a tappe | `planned` → `approved` → `queued` | `plan` | Elenco di tappe con squadra, modello, costo stimato e ore; linea del tempo | Il piano di esecuzione lo approva Carlo (quaderno, 08/12); il capo lo vede e può fermarlo con la pausa |
| 5. Esecuzione per squadre | `running` → `self_checked` (`retry_scheduled` se ritenta) | `execute` | Chat, conversazioni tra agenti, editor live, costi per turno | Sì, solo per ogni proposta di modifica e per ogni `gate.ask` (sez. 2, 7) |
| 6. Verifica | `independent_review` → `integration_review` | `verify` | Esito di test e controlli, con le prove allegate | No, salvo esito negativo (torna a 5 o `failed`) |
| 7. Consegna | `release_candidate` → `human_approval` → `released` → `verified` → `closed` | `deliver` | Proposta finale con riepilogo di file, costi e prove | **Sì, «Approva prodotto»** (`human_approval`); senza ok non si arriva a `released` |

Regole:
- Ogni ok del capo è legato all'hash di ciò che approva (`OwnerInbox.act(item_id, action, current_hash)`,
  `owner_inbox.py:48`): se la spec cambia dopo l'ok, l'ok non vale più.
- La pausa e la ripresa (sez. 8) valgono per ogni fase. Il progetto riparte dall'ultimo checkpoint, senza rifare
  chiamate a pagamento già fatte.
- Un progetto fallito si chiude con `failed` o `rolled_back` (stati già previsti), mai in silenzio.
- Il costo del progetto si somma dal registro unico (sez. 5) e compare in alto; a fine progetto la consegna
  riporta il totale.
- Test (criterio 17, sez. 13): modelli finti portano un progetto da `draft` a `closed`; ognuno dei tre ok manca a
  turno e il progetto resta fermo nello stato precedente.

## 7. Ambienti di lavoro, strumenti, plugin e permessi

**Ambienti.**
- **Locale:** ogni agente lavora in un worktree suo. Base: `worktree.py` (98 righe, recinto dei percorsi: niente
  `..` né percorsi assoluti fuori dalla radice, `worktree.py:1-8`) e `agent_workspace.py` (196 righe).
- **Cloud (acceso su richiesta, dentro lo spec).** Il capo ha scelto «tutto in un piano unico» e la visione
  comprende gli ambienti cloud: quindi il cloud è un **esecutore** come gli altri, dietro lo **stesso contratto**
  `ExternalAgentRun` (sez. 9) con `environment: "local" | "cloud"`. La plancia lancia un agente nel cloud con lo
  stesso comando con cui lo lancia in locale.
  - *Collegamenti che esistono già* (`docs/STATO-SVILUPPO.md`, riga 32: «collegamenti software a servizi remoti e
    controlli su permesso, durata e costo»; manca la prova su un server configurato): `cloud_bridge.py` con
    attivazione fail-closed (`:1`), `CloudBridgeConfig` (`:31`, `enabled=False` di default), coda `RedisCloudQueue`
    (`:110`), archivio segreti `VaultCloudStore` (`:135`), `LiteLLMCloudGateway` (`:172`, `chat`, `:178`) e salute
    `PostgresHealth` (`:93`).
  - *Acceso su richiesta:* resta spento finché il capo non lo accende per una squadra o per un progetto
    (`CloudBridgeConfig.enabled`); lo stato acceso/spento compare nella barra in alto.
  - *Gli stessi permessi, tetto e gate dei locali:* ogni avvio passa da `gate.may_start` e ogni permesso da
    `Gate.check`/`Gate.ask`; ogni chiamata a pagamento e ogni ora di calcolo remoto passano da `guard`/`settle`
    (sez. 5), con riserva pessimistica prima dell'avvio e stop dell'esecuzione a riserva esaurita; il costo del
    cloud entra nel `ledger` e nel totale dei 10 €. Il lavoro cloud **non ha accesso diretto al checkout**: scrive
    solo proposte (sez. 2), quindi vale anche per lui «nessun file cambia prima dell'approvazione». I segreti
    viaggiano solo da `VaultCloudStore`, mai nei log.
  - *Test di architettura:* il test AST di sez. 5 copre anche `cloud_bridge.py` (`urllib.request`, riga `:178`
    in poi): fuori dal modulo del driver cloud, che chiama `guard`, non si chiama il gateway.
  - *Criterio di accettazione:* sez. 13, criterio 18 (prova con un esecutore cloud finto; prova reale su un server
    configurato: collegamento, esecuzione, interruzione e conteggio del costo, come chiede `STATO-SVILUPPO`).

**Strumenti e plugin (MCP).**
- Ryzhuk come **client** MCP: `connectors.py`, `Connector` stdio (`:81`) e `HttpConnector` (`:275`), con
  `call(tool, arguments)` (`:263`, `:386`).
- Ryzhuk come **server** MCP: `mcp_server.py` (`tools_list` `:92`, `call_tool` `:164`, `dispatch` `:219`).
- Catalogo e interruttore automatico sugli errori: `ToolCatalog` (`tool_catalog.py:214`, `call` `:298`,
  `reset_breaker` `:403`). Ogni plugin nuovo si registra lì (`register`, `:348`), mai a parte.

**Permessi (un solo percorso).**
- Stati `OFF / ASK / ON` per capacità (`permissions.py:30-33`, `BY_KEY` `:268`, `state` `:653`).
- Applicazione: `Gate.check(agent, key, detail, subkey)` (`gate.py:110`); con stato ASK, `Gate.ask` (`gate.py:145`)
  crea una richiesta che il capo risolve con `answer` (`gate.py:173`); `waiting` (`gate.py:182`) le elenca.
- **Agenti esterni sotto `gate`.** Claude Code pilotato si avvia con:
  - `--permission-prompt-tool mcp__ryzhuk__approve`: per ogni permesso Claude Code chiama uno strumento MCP di
    Ryzhuk, che risponde passando da `Gate.check`/`Gate.ask`. Il flag esiste: «Specify an MCP tool to handle
    permission prompts in non-interactive mode» ([cli-reference](https://code.claude.com/docs/en/cli-reference));
  - `--mcp-config` con il solo server `ryzhuk` (`mcp_server.py`) più i plugin autorizzati;
  - `--output-format stream-json` (letto da `providers.py:1019`);
  - `--max-budget-usd` quando usa la chiave API: «Stop the run once estimated spend on API calls reaches this
    amount» (stessa pagina). Con abbonamento non serve, ma il consumo si registra.
  - Codex, Gemini CLI e Copilot CLI: stesso schema dove la CLI lo permette (tetto: regola del contatore, sez. 5); altrimenti si avviano in un worktree
    in sola lettura per il resto del repo e con gli strumenti limitati dalla loro configurazione, e ogni modifica
    diventa una proposta (sez. 2). Il dettaglio per CLI è una tappa del piano (T16–T19 di `tmp/piano/piano.md`).
- `EngineKind` (`external_engines.py:15-20`) oggi elenca solo motori Python (OpenHands, CrewAI…): si aggiungono
  `claude-code`, `codex`, `gemini-cli`, `copilot-cli` col contratto della sez. 9.

## 8. Prevenzione: contesto perso, lucidità, stop, incomprensioni

| Rischio | Difesa | Base esistente |
|---|---|---|
| Contesto perso (sessione chiusa, PC spento, modello cambiato) | Checkpoint a ogni passo chiave (piano approvato, incarico finito, proposta applicata) e ripresa con un pacchetto breve | `long_running_runtime.py`: `CheckpointKind` (`:21`), `Checkpoint` (`:43`, `compact` `:67`), `ResumePacket` (`:97`), `resume_prompt` (`:218`); nucleo ferma/riprendi della PR #5 (`cb71afd`: presa atomica dei work order, ripresa senza rifare il lavoro) |
| Agente esterno interrotto | Ripresa della stessa sessione: Claude Code `--resume` accetta l'id o il percorso del `.jsonl` della sessione ([cli-reference](https://code.claude.com/docs/en/cli-reference)) | `session_log_reader.py` (105 righe) legge i metadati JSONL |
| Lucidità (giri a vuoto, ripetizioni) | Stop dopo N stati uguali; il capo-squadra riceve l'avviso in bacheca privata | `no_progress_guard.py` (`ProgressDecision` `:17`, `state_digest` `:24`) |
| Contesto troppo lungo | Budget di contesto per agente; si taglia con priorità (incarico > bacheca comune > storia) | `context_builder.build_context` (`context_builder.py:94`, `_fit` `:64`) |
| Cambio di modello a metà | Brief di continuità al modello nuovo | `transition_awareness.py` (68 righe, `ModelTransitionEvent`, `ContinuityBrief`) |
| Errore o crash | Ripresa controllata | `recovery_controller.py` (`RecoveryController.recover` `:42`), `durable_execution.py` (318 righe) |
| Stop di un agente o della squadra | Pulsante pausa (globale e per agente). Pausa = nessun nuovo turno; il turno in corso finisce o viene annullato | `Gate.paused` (`gate.py:76`), `may_start` (`gate.py:94`); `LeadAgent.pause_agent` (`lead_agent.py:154`) |
| Incomprensioni capo ↔ capo-squadra | Il capo-squadra **riformula** obiettivo, vincoli e criterio di fine, e aspetta «Approva piano» prima di delegare. Domande al capo solo a scelta (opzioni + consigliata) | prompt `LEAD_SYSTEM` (`organization.py:12`) da estendere con `restatement` e `questions` |
| Approvazione vecchia applicata a un piano cambiato | Ogni approvazione è legata all'hash di ciò che si approva e scade | `OwnerInbox.act(item_id, action, current_hash)` (`owner_inbox.py:48`) |

Regola: la ripresa non rilancia mai una chiamata a pagamento già fatta. Prima legge il checkpoint e il registro
costi (sez. 5).

## 9. Contratti e schemi nuovi

Stile esistente: dataclass in `ryzhuk_os/contracts/` con `ContractValidationError`, schema JSON in
`schemas/contracts/` (oggi 7 schemi + README), test in `tests/contracts/` (oggi 25 voci). Nomi file col trattino
negli schemi (decisione del 2026-11-08, memoria «Ryzhuk OS su main»).

| Contratto (Python) | Schema JSON | Contenuto | Test di contratto |
|---|---|---|---|
| `contracts/squad.py`: `Squad`, `SquadMember` | `squad.schema.json` | id = id della stanza, `lead_agent_id`, membri con ruolo e modello | squadra senza capo rifiutata; membro con modello fuori `CATALOG` rifiutato |
| `contracts/channel.py`: `Channel` (enum: `chat`, `private_to_owner`, `private_to_lead`, `common`, `assignment`, `handoff`), `BoardPost` (tipo `stato`, `domanda`, `risultato`, `decisione`), `visible_to(post, agent_id, lead_id)` | `board-post.schema.json` | canale, autore, squadra, agente destinatario, tipo del post, testo, `event_id` | la tabella privacy della sez. 4 riga per riga (test a tabella); un agente scrive nella bacheca comune, il capo-squadra la modera |
| `contracts/handoff.py` (modifica) | `handoff.schema.json` | regola nuova «cambia ruolo o agente» | stesso ufficio ma ruolo diverso → valido; stesso agente e ruolo → rifiutato; riga vecchia `web→design` → ancora leggibile |
| `contracts/costs.py` (estende `CostLedgerEntry`, `:72`) | `cost-reservation.schema.json` | `Reservation` (stima pessimistica, scadenza) e `Settlement` (costo reale) | riserva oltre il tetto → negata; `settle` senza riserva → rifiutato |
| `contracts/external_agent.py` | `external-agent-run.schema.json` | CLI (`claude-code`, `codex`, `gemini-cli`, `copilot-cli`), ambiente (`local` o `cloud`), modo di accesso (`subscription` o `api_key`), contatore di costo (`max-budget-usd`, `ccusage`, `none`), worktree, budget, strumento di permesso | `subscription` con `provider=anthropic` e CLI diversa da `claude-code` → rifiutato; `api_key` con contatore `none` per codex, gemini-cli, copilot-cli → rifiutato; `environment=cloud` senza riserva di `guard` → rifiutato |
| `contracts/project.py`: `ProjectPhase` (enum), `project_phase` nel payload del checkpoint | `project-phase.schema.json` | fase (`request`, `idea`, `spec`, `plan`, `execute`, `verify`, `deliver`), `project_id`, hash del documento approvato | fase che salta una precedente → rifiutata; ok con hash vecchio → rifiutato |
| `contracts/bridge.py`: `BridgeRequest`, `BridgeResponse` | `bridge-message.schema.json` | contratto comune dei ponti P (sez. 10): versione, comando, argomenti JSON, esito, errore | per ogni ponte: un **programma finto** (script Python in `tests/fakes/`) che risponde in JSON su stdout; il test verifica richiesta, risposta, timeout ed errore |
| eventi della sez. 6 | `squad-event.schema.json` (uno con `oneOf` per `kind`) | campi comuni `event_id`, `kind`, `squad_id`, `agent_id`, `channel` | ogni `kind` pubblicato da `server.py` è valido per lo schema |

Test di architettura (non di contratto, ma obbligatori):
- porta unica dei costi (sez. 5);
- il contesto di un agente non contiene mai post privati di altri (sez. 4);
- nessun nuovo `Office` scritto fuori da `DIRECTION` (sez. 3).

## 10. Mappa di riuso per sezione

### 10.1 Regola dei modi d'uso
- **C = copia e adatta.** Pezzo piccolo, già in Python, licenza permissiva. In cima al file va
  `# Adattato da <progetto>/<percorso>`, e c'è una riga in `THIRD_PARTY_NOTICES.md` con licenza e commit.
- **R = riscrivi l'idea.** Si usa quando la licenza non è chiara o manca, quando il codice è in Rust o TSX e serve
  in Python, o quando il pezzo è legato a un framework. Non si copia codice.
- **P = ponte.** Pezzo grande o ancora sviluppato a monte. Il programma resta in Rust o TypeScript, e Python ci
  parla in JSON via subprocess/stdio, come con MCP e ACP. Ogni ponte ha:
  - un contratto JSON (`BridgeRequest`/`BridgeResponse`, sez. 9);
  - un test di contratto con un programma finto in `tests/fakes/`.
  Senza il programma installato, la plancia mostra un messaggio chiaro e il resto funziona.
- **V = vendor.** JS o CSS per la plancia: va in `ryzhuk_os/web/vendor/<nome>/` così com'è, con `LICENSE` e
  `PROVENANCE.txt`, e una riga in `THIRD_PARTY_NOTICES.md`. Niente ponte. Il modello è `cytoscape`
  (`THIRD_PARTY_NOTICES.md:57`).
- **E = programma esterno** che si usa senza ponte proprio. Esempio: Claude Code, pilotato dal driver (sez. 5 e 7).
- Regola di scelta:
  - pezzo grande o vivo a monte → P;
  - pezzo piccolo o già in Python → C oppure R;
  - JavaScript per la plancia → V.
- **Binari verificati oggi.** Rust NON serve:
  - Weave v0.7.1 pubblica `weave-cli-x86_64-pc-windows-msvc.zip`, `weave-driver-…` e `weave-mcp-…`
    (https://github.com/Ataraxy-Labs/weave/releases);
  - ccusage 20.1.2 su npm ha la dipendenza opzionale `@ccusage/ccusage-win32-x64` (`npm view ccusage
    optionalDependencies`), quindi basta Node, che è già sul PC.

**Decisione del quaderno «Riuso tutte e 4»** (`docs/idee/quaderno.md:19-22`: copiare da Goose, Cline, OpenHands,
Mission Control, SearchJob e Weave invece di usarli solo come programmi esterni). Come la applica questo spec:
- **Weave:** il capo ha poi preferito il **ponte JSON** (modo P). Il ponte sostituisce la copia: non si riscrive
  Rust in Python. Resta valida la riserva `merge_disjoint`.
- **Goose, Cline, OpenHands:** nessun adattatore (sez. 12); si usa il contratto `ExternalAgentRun`, e dai loro
  sorgenti si prendono eventuali idee in modo R se emergono nella lettura.
- **Mission Control e SearchJob:** **non sono stati analizzati** nelle schede di riuso (`tmp/riuso/A..G`), quindi
  oggi non c'è nessun pezzo C/R a loro nome. Tappa nuova prima della sez. 4 e 6: leggerli e dichiarare almeno un
  pezzo C/R ciascuno, oppure «nessun pezzo utile» con il motivo. Decisione: restano (sez. 14).

### 10.2 Tabella
- Righe sorgente: misurate oggi con `gh api -H "Accept: application/vnd.github.raw" … | wc -l`, al commit indicato.
  I file minificati si danno in byte, più le righe del sorgente `src/`. Per i pezzi P si contano le righe `.rs`
  non di test (clone `--depth 1`).
- Test copiabili: misurati contando le righe `def test_` nel file di test indicato.
- Righe nostre: stima.

| Sez. | Pezzo | Progetto, file, link (commit) | Licenza | Modo | Righe sorgente (misurate) | Test copiabili | Righe nostre (stima) | Beneficio |
|---|---|---|---|---|---|---|---|---|
| 2 | Proposta con diff affiancato nell'editor | codemirror/merge `src/*.ts` (7 file), https://github.com/codemirror/merge, npm `@codemirror/merge` 6.13.0 | MIT | V (si rigenera `cm6.bundle.js` con Node) | 1758 | no (test JS) | 120 | Il capo accetta o rifiuta la proposta riga per riga nello stesso editor live. Oggi il bundle non ha il merge view (grep: 0 occorrenze). |
| 2 | Bacheca a schede trascinabili | SortableJS `Sortable.min.js`, https://github.com/SortableJS/Sortable (48b626b) | MIT | V | 4042 in `src/`; 45478 byte min. | no | 80 | Bacheca comune e incarichi da riordinare a mano, senza scrivere il drag&drop. |
| 2, 5 | Grafici di costo e consumo | uPlot `dist/uPlot.iife.min.js` + `uPlot.min.css`, https://github.com/leeoniya/uPlot (16c5066) | MIT | V | 9039 in `src/`; 80211 + 3159 byte | no | 100 | Spesa del mese verso i 10 € e consumo per agente; oggi la plancia non ha grafici. |
| 2, 6 | Corsie per agente e linea degli eventi | disler/claude-code-hooks-multi-agent-observability `apps/client/src/components/AgentSwimLane.vue`, https://github.com/disler/claude-code-hooks-multi-agent-observability (8a6e5cf) | nessuna | R (solo idea) | 575 | no | 200 | Mostra le conversazioni tra agenti, una corsia per agente. Senza licenza non si copia. |
| 2, 7 | Quattro risposte a una richiesta: accetta, modifica, rispondi, ignora | langchain-ai/agent-inbox `src/components/agent-inbox/components/interrupted-inbox-item.tsx`, https://github.com/langchain-ai/agent-inbox (f1616f3) | MIT | R | 117 | no | 60 | «Modifica prima di approvare» per `gate.ask`. |
| 2, 7 | Blocchi SEARCH/REPLACE con aggancio tollerante | Aider-AI/aider `aider/coders/editblock_coder.py`, https://github.com/Aider-AI/aider (5dc9490); da leggere anche `search_replace.py` (757) | Apache-2.0 | C | 657 | sì, 29 (`tests/basic/test_editblock.py`, 618 righe) | 150 | Le proposte degli agenti si applicano anche con spazi diversi, dentro `NativeEditor` (`native_edit.py:62`). |
| 4 | Bacheca compiti con stati, assegnatario e ritorno | camel-ai/camel `camel/societies/workforce/task_channel.py`, https://github.com/camel-ai/camel (c52c11c) | Apache-2.0 | R | 326 | no (test non trovato) | 150 | Modello di stati per la bacheca comune, sopra il bus messaggi che c'è già. |
| 4, 7 | Prenotazione (lease) dei file tra agenti | Dicklesworthstone/mcp_agent_mail, https://github.com/Dicklesworthstone/mcp_agent_mail (564ec94) | NOASSERTION | R (solo idea) | non misurato: licenza non chiara | no | 80 | Due agenti non toccano lo stesso file. Si costruisce sopra `native_edit._lock` (`native_edit.py:184`). |
| 5 | Previsione di esaurimento e soglia p90 | Maciek-roboblog/Claude-Code-Usage-Monitor `src/claude_monitor/core/calculations.py` (203) + `p90_calculator.py` (97), https://github.com/Maciek-roboblog/Claude-Code-Usage-Monitor (c59a83b) | MIT | C | 300 | sì, 34 (`src/tests/test_calculations.py`, 634 righe) | 120 | Avviso «al ritmo di oggi superi i 10 € il giorno X» prima di sforare. |
| 5 | Listino prezzi aggiornato | pydantic/genai-prices `prices/data.json`, https://github.com/pydantic/genai-prices (843c444) | MIT | C (dati) | 348471 byte (JSON su 1 riga) | no | 60 | Prezzi per modello da caricare in `pricing.py`. Si aggiorna a mano, senza rete a runtime. |
| 5 | Costo «sconosciuto» diverso da zero; limiti di richieste e token | pydantic/pydantic-ai `pydantic_ai_slim/pydantic_ai/usage.py`, https://github.com/pydantic/pydantic-ai (3fe2194) | MIT | R | 753 | in parte: 62 in `tests/test_usage_limits.py`, legati all'API di pydantic-ai, solo come casi | 60 | Una chiamata senza costo noto si ferma alla porta e non conta come gratis. |
| 5 | Tetto per singolo modello | BerriAI/litellm `litellm/proxy/hooks/model_max_budget_limiter.py`, https://github.com/BerriAI/litellm (670d582) | NOASSERTION | R (solo idea) | 1696 | no | 80 | Tetto separato per i modelli cari, dentro `cost_governor`. |
| 5, 8 | Consumo e finestre di 5 h degli agenti CLI | ccusage/ccusage (binario npm `ccusage` 20.1.2, `--json` in `rust/crates/ccusage-cli/src/options.rs:26`), https://github.com/ccusage/ccusage | MIT | P | 74119 `.rs` (422 file) + 5741 `.ts` | no: test nostri con programma finto | 150 (ponte) | Consumo reale di Claude Code e di altre CLI, senza scrivere i parser dei loro log. |
| 7 | Fusione semantica, spazio di lavoro vivo, MCP | Ataraxy-Labs/weave v0.7.1 (`weave-cli`, `weave-driver`, `weave-mcp`; `--json` in `crates/weave-cli/src/commands/summary.rs:4`), https://github.com/Ataraxy-Labs/weave | Apache-2.0 (gh; il README dice MIT OR Apache-2.0) | P | 60128 `.rs` (128 file) | no: test nostri con programma finto | 200 (ponte) | Fusione per funzione e simbolo invece che per riga. `merge_disjoint` (`weave_gateway.py:77`) resta come riserva. |
| 7 | Driver di Claude Code: avvio, parser dei messaggi, permessi | anthropics/claude-agent-sdk-python, https://github.com/anthropics/claude-agent-sdk-python (57b4e4b): `_internal/message_parser.py` (401) C; `_internal/transport/subprocess_cli.py` (1312) C in parte; `_internal/query.py` (1307) e `examples/tool_permission_callback.py` (158) R | MIT | C + R | 3178 | sì, 74 (`tests/test_message_parser.py`, 1437 righe) e parte dei 153 di `tests/test_transport.py` | 250 | Parser stream-json già rodato sui casi limite. Si estende `_absorb_stream_json` (`providers.py:1019`). |
| 7 | Sì legato al digest dell'azione | microsoft/agent-governance-toolkit `agent-governance-python/agent-mesh/src/agentmesh/governance/approval_protocol/`, https://github.com/microsoft/agent-governance-toolkit (2a3d252): `digest.py` (133) + `binding.py` (77) C; `coordinator.py` (389), `store.py` (100), `models.py` (207) R | MIT | C + R | 906 | sì, 33 (`agent-mesh/tests/test_approval_protocol.py`, 688 righe) | 150 | Un sì vale solo per quell'azione con quegli argomenti, ed è con scadenza. Si estende `gate.py`. |
| 6, 7 | Diff in streaming e ciclo delle approvazioni | BloopAI/vibe-kanban `crates/services/src/services/diff_stream.rs` (840) + `approvals.rs` (291), https://github.com/BloopAI/vibe-kanban (09576b3) | Apache-2.0 | R | 1131 | no (Rust) | 150 | Base per `edit.live`: diff a pezzi mentre l'agente scrive. |
| 8 | Ripresa all'avvio dei lavori incompleti | dbos-inc/dbos-transact-py `dbos/_recovery.py`, https://github.com/dbos-inc/dbos-transact-py (060bc7c) | MIT | R | 72 | casi da `tests/test_failures.py` (38, legati a DBOS) | 80 | Dopo un crash, la squadra riparte dall'ultimo checkpoint. |
| 8 | Interruzione e ripresa con l'attesa del capo | langchain-ai/langgraph `libs/prebuilt/langgraph/prebuilt/interrupt.py` (105) + `libs/langgraph/tests/test_interruption.py` (309), https://github.com/langchain-ai/langgraph (92eb24c) | MIT | R | 414 | 7 casi (solo come idea) | 100 | Casi di test per «ferma, chiedi, riprendi» già pensati. |
| 5, 8 | Ciclo del nucleo con limiti di passi e di costo | SWE-agent/mini-swe-agent `src/minisweagent/agents/default.py`, https://github.com/SWE-agent/mini-swe-agent (04d809c) | MIT | C | 190 | sì, 18 (`tests/agents/test_default.py`, 544 righe) | 100 | Ciclo modello → azione → osservazione, con `step_limit` e `cost_limit` che passano dal governor. |

### 10.3 Risparmio

**Metodo.**
- *Misurato:* le righe sorgente e il numero di test della tabella (comandi in 10.2).
- *Stimato:* le righe nostre e le ore delle tappe.
- Le righe riusate contano così:
  - C: le righe copiate, più i test copiati;
  - V: le righe di `src/` della libreria;
  - P: le righe a monte; come righe nostre conta solo il ponte;
  - R: nessuna riga riusata, perché si prende solo l'idea; il beneficio sta in meno errori di progetto.
- Percentuale = riusate / (riusate + nostre).

| Gruppo | Righe riusate (misurate) | Righe nostre (stima) | Risparmio |
|---|---|---|---|
| C: codice Python | 1758 (657 + 300 + 401 + 210 + 190) | 830 | — |
| C: test copiati | 3921 (188 test: 29 + 34 + 74 + 33 + 18) | compresi sopra | — |
| **C + test: cifra principale** | **5679** | **830** | **87 %** |
| V: vendor della plancia (**evitato, non risparmiato**) | 14839 (1758 + 4042 + 9039) | 300 | 98 % |
| P: ponti (**evitato, non risparmiato**) | 139988 (74119 + 5741 ccusage; 60128 Weave) | 350 | 99,8 % |
| R: solo idee | 0 (lette 5084 righe a monte, più parti delle righe miste) | 960 | — |
| Totale con V e P (non è un risparmio) | 160506 | 2440 | 98,5 % |

- **La cifra da citare è 87 %, «C + test»**: righe che copiamo davvero e adattiamo. V e P stanno in righe a parte
  perché sono codice evitato, non risparmiato: V conta tutto `src/` delle librerie (uPlot 9039 righe, che non
  scriveremmo mai), P conta Weave e ccusage, che da soli non scriveremmo. Senza ponte resteremmo con
  `merge_disjoint` (`weave_gateway.py:77`) e con `session_log_reader.py`.
- Limiti del 87 %: i test copiati contano come riusati anche se vanno adattati; `genai-prices` pesa 60 righe
  nostre e 0 riusate (dati, non codice) e va letto come tale.
- Senza riuso, le 2440 righe nostre (stima) sarebbero circa 8000 righe di Python (stima) e niente fusione semantica.

**Tappe del piano (`../piano/piano.md`) che si accorciano: stima.**
- **T10–T13 Weave, 28 h:** T11–T13 non scrivono la SPEC in Python. Diventano un ponte (`weave-cli --json`,
  `weave-mcp`) più l'aggancio al percorso missione. Stima: 28 h → 12 h. Il banco T10 resta e decide dove Weave
  batte worktree + git. Che Weave copra la SPEC 003 (spazio vivo, crate `weave-crdt`) va verificato proprio sul
  banco.
- **T3 approvazione delle modifiche, 6 h → 4 h:** merge view di CodeMirror, blocchi di aider, digest del sì.
- **T4 ripresa, 5 h → 4 h:** schema e casi di ripresa da dbos e langgraph.
- **T16 adattatore Claude Code, 4 h → 3 h:** parser e avvio dal SDK ufficiale.
- **Si aggiungono:**
  - ponte ccusage, circa 3 h;
  - rigenerazione di `cm6.bundle.js` con il merge view, circa 1 h.
  - **Tappe nuove da stimare** (non incluse nel saldo): riparazione di `native_edit` su Windows (prima dell'editor),
    osservatore del worktree, ciclo di vita del progetto (sez. 6bis), esecutore cloud (sez. 7), contatori di costo
    per Codex, Gemini CLI e Copilot CLI, lettura di Mission Control e SearchJob.
- **Saldo stimato:** circa −16 h su 121 h (−13 %), **escluse le tappe nuove elencate sopra**: il saldo non le comprende e il saldo netto, con le loro ore, va dato a parte (stima nella tappa 0 del piano). Nessuna tappa sparisce del tutto.

**Bug già risolti a monte che evitiamo** (verificati oggi nel file e al commit della tabella):
- Iniezione via metacaratteri di `cmd.exe` negli argomenti su Windows: `subprocess_cli.py:60-66` (claude-agent-sdk-python).
- Processi `claude` orfani quando Python cade: `subprocess_cli.py:68-72`.
- Righe stream-json oltre 1 MB: `subprocess_cli.py:42`.
- Tipi di messaggio nuovi di Claude Code che fanno crollare il parser: vengono saltati in `message_parser.py:400`.
- Proposte che non si agganciano per gli spazi iniziali o per i `...`, e messaggio «righe simili» quando falliscono:
  `editblock_coder.py:134`, `:243`, `:190`, `:602` (aider).
- Costo sconosciuto trattato come zero, quindi un tetto aggirabile: `usage.py:194-198` (pydantic-ai) tiene `None`
  distinto da zero.
- Un sì riusato per un'azione diversa: digest legato agli argomenti, `approval_protocol/digest.py` e `binding.py`.

## 11. Cosa esiste già e cosa manca

Righe verificate oggi in `ryzhuk_os/` (`grep -n`, `wc -l`).

| Area | Esiste (file:riga) | Manca |
|---|---|---|
| Squadre | `OrganizationCoordinator` (`organization.py:29`); fili privati `organization.internal.work:<stanza>:<agente>` (`organization.py:157`) | contratto `Squad` (sez. 9); vista per squadra nella plancia |
| Capo-squadra | `LeadAgent` in due copie (`lead_agent.py:30`, `agent_orchestrator.py:351`) | una sola classe autorevole; aggancio al server (oggi `server.py` non la usa) |
| Bacheche | `AgentMessageBus` (`agent_message_bus.py:130`), già istanziato in `GovernedAgentRuntime` (`governed_runtime.py:75`, server `server.py:493`); `OwnerInbox` (`owner_inbox.py:39`), già istanziata in `cognitive_service.py:27` e usata da `hub.py:556`; `AgentInbox` (`agent_inbox.py:18`) non collegata | esporre alla plancia le istanze esistenti (`GOVERNED_RUNTIME.bus`, `SERVICE.inbox`), senza crearne di nuove; collegare `AgentInbox`; canali e `visible_to` (sez. 4, 9) |
| Passaggi | `contracts/handoff.py:53` (regola «uffici diversi») | regola «ruolo o agente diverso» (sez. 3) |
| Editor live | `native_edit.py` (352 righe): `EditProposal` :41, `EditReceipt` :52, `NativeEditor` :62, `apply` :238, `rollback` :290; CodeMirror in `web/vendor/codemirror/` | merge view (non nel bundle); **10 test rossi su Windows** (`scripts/tests_baseline.txt:20-29`: causa non indagata): prima tappa dell'editor = renderli verdi (sez. 2); osservatore del worktree per `edit.live` delle CLI (sez. 6) |
| Fusione | `merge_disjoint` (`weave_gateway.py:77`), `WeaveGateway` (`:147`), 222 righe | ponte verso `weave-cli`/`weave-mcp` (sez. 7, 10) |
| Tempo reale | `publish` (`server.py:236`), stream `_events` (`server.py:5885`); `EventBuffer` (`event_buffer.py:17`, 49 righe); `ExperienceEvent` (`contracts/event_envelope.py:31`) | schema `squad-event` (sez. 9); eventi di bacheca, diff e costo |
| Costi | `cost_governor.estimate` (`cost_governor.py:63`, file di 144 righe); `Governor` (`governor.py:133`); `Store.spent_today` (`store.py:1047`) | porta unica con riserva e saldo; chiusura dei buchi `server.py:4402`, `:6280`, `mission.py:688`, `completion.py:104`, `embeddings.py:119`, `hub.py:1049`, `hub.py:955-958`, `store.py:1047-1051`, `external_engines.py:107-108`, `provider_executor.py:176,225` (sez. 5); `guard` dentro `hub._governor_check` (`hub.py:533`) |
| Permessi | `Gate` (`gate.py:58`, file di 194 righe); `permissions.py` (780 righe) | strumento MCP di approvazione per Claude Code (sez. 7) |
| MCP | `mcp_server.py` con 5 strumenti (`elenca_agenti` :41 … `cerca_conversazioni` :75) | strumento `approve` collegato a `Gate` |
| Agenti esterni | `providers._terminal` (`providers.py:915`), `_absorb_stream_json` (`:1019`); `EngineKind` (`external_engines.py:15-20`) | contratto `ExternalAgentRun` (sez. 9); Codex, Gemini CLI, Copilot CLI come agenti pilotati |
| Strumenti | `ToolCatalog` (`tool_catalog.py:214`) | voci per Weave e ccusage, con permesso |
| Ripresa | `WorkflowStore` (`durable.py:307`, `TRANSITIONS` `:92`, `WorkflowEngine.apply` `:1004`); `Store` (`store.py:641`, `missions` `:3215`) | checkpoint per agente e casi di ripresa (sez. 8); fasi del progetto in `payload["phase"]` (sez. 6bis) |
| Consumo abbonamenti | `read_session_metadata` (`session_log_reader.py:61`) | ponte ccusage e previsione di esaurimento (sez. 5) |
| Ambienti | `local_team.py` (597 righe), `cloud_bridge.py` (216 righe) | il cloud come esecutore dietro `ExternalAgentRun` (`environment=cloud`), acceso su richiesta, con `gate` e `guard` (sez. 7); prova reale su un server configurato (`STATO-SVILUPPO`, riga 32) |
| Vendor plancia | `web/vendor/`: `brand`, `codemirror`, `cytoscape`, `xterm` | merge view, SortableJS, uPlot (decisione del capo 08/12: sì a tutti) |

## 12. Fuori dallo spec

- **Cloud:** non è più fuori dallo spec (sez. 7). Resta fuori solo un cloud sempre acceso e senza passare da
  `gate`/`guard`: non esiste.
- **Modifica a più mani in tempo reale (CRDT):** il capo guarda live e propone; non scrivono due persone insieme.
- **Servizi in abbonamento usati dal browser** (`kind=browser`): vietati dai termini. **Token diretto:** vietato per
  Claude e Gemini; ammesso per ChatGPT/Codex negli script fidati; solo CLI `-p` per Copilot (decisione sez. 14).
- **Auto-miglioramento** (OpenEvolve, DGM e simili): resta nel `Governor` di oggi, senza estensioni.
- **Compilare Rust:** si usano solo i binari ufficiali per Windows (sez. 10.1).
- **Adattatori per Goose, Cline e OpenHands:** oltre al contratto `ExternalAgentRun` (sez. 9) non si scrive nulla
  (vedi la decisione «Riuso tutte e 4» in sez. 10.1).
- **Più utenti o accesso da rete:** la plancia resta locale, con un solo capo.

## 13. Criteri di accettazione

Ogni criterio ha un comando o una prova. I test non usano rete né token (modelli e programmi finti).

| # | Criterio | Prova |
|---|---|---|
| 1 | I contratti nuovi rifiutano i casi della sez. 9 | `python -m pytest tests/contracts/test_squad.py tests/contracts/test_channel.py tests/contracts/test_costs.py tests/contracts/test_external_agent.py tests/contracts/test_bridge.py tests/contracts/test_project.py -q` |
| 2 | Privacy: il contesto di un agente non contiene post privati di altri agenti; la tabella «dato → percorsi» della sez. 4 è rispettata | `python -m pytest tests/contracts/test_channel.py::test_visibility_table -q` (una riga per canale e ruolo, compresi `private_to_owner` e `private_to_lead`); più i test della colonna «Test» della tabella dei dati (sentinella chiave, argv/environ della CLI finta, worktree senza `.env`/`data/`/`vault`) |
| 3 | Porta unica dei costi: nessun `providers.run(`, `httpx.post(`, `urlopen` verso un provider né `subprocess` con `claude`/`codex`/`gemini`/`copilot` fuori dal modulo del driver | test AST su `ryzhuk_os/`; i 10 punti della sez. 5 (compreso `provider_executor.py:176,225`) risultano chiusi o rimossi |
| 4 | Tetto 10 €/mese: una richiesta che lo supera viene negata prima della chiamata; l'agente esterno che lo supera si ferma | test con provider finto: riserva negata, nessuna chiamata, voce nel registro costi unico `ledger.py`; test con CLI finta e contatore finto: a riserva esaurita il processo viene ucciso; CLI senza contatore in modo `api_key` → bloccata |
| 4b | Riserva a pagamento di un agente locale → `ask`; spese ritrovate; override dei profili | test su `hub.py:1049` (agente Ollama con riserva a pagamento → `ask`); test: playground + `_summarize_log` + FIM finti → la somma compare nella spesa del mese; test: un profilo con override `ask` dà ancora `ask` passando da `guard` in `_governor_check` |
| 5 | Claude in abbonamento passa solo da Claude Code | contratto `ExternalAgentRun`: `subscription` + `anthropic` + CLI diversa → rifiutato |
| 6 | Le approvazioni di Claude Code passano da `Gate` | test con un `claude` finto che chiama lo strumento MCP `approve`: decisione registrata nel `ledger` |
| 7 | Ogni ponte P regge richiesta, risposta, timeout ed errore | test con programma finto in `tests/fakes/` per Weave e ccusage |
| 8 | Ogni evento pubblicato è valido per `squad-event.schema.json` | test sugli eventi emessi da `publish` (`server.py:236`) |
| 9 | La ripresa dopo uno stop torna all'ultimo checkpoint senza rifare passi a pagamento | test con `WorkflowStore` e provider finto che conta le chiamate |
| 10 | Nessun `Office` nuovo scritto fuori da `DIRECTION` | test di architettura (sez. 3) |
| 11 | Python 3.10 e suite completa | CI: tutti i job `quality` (matrice Python 3.10–3.13, solo Ubuntu, `.github/workflows/tests.yml:11-16`) verdi sulla PR; la prova su Windows è nel criterio 12 |
| 12 | Prova reale sul **PC Windows del capo** | prima: le 10 righe `windows` di `test_native_edit_routes`, `test_selfedit_native_collision` e `TestSelfEdit` tolte da `scripts/tests_baseline.txt` (`native_edit` verde su Windows, riparazione dagli editblock di Aider); poi `python -m ryzhuk_os.server` su quel PC: chat col capo-squadra, bacheca privata, proposta nell'editor accettata e annullata, barra dei costi aggiornata |
| 13 | Riuso annotato | ogni file copiato porta `# Adattato da …`; ogni pezzo C, V e P ha la riga in `THIRD_PARTY_NOTICES.md` |
| 14 | Scelta del modello dalla plancia senza il pannello Uffici | dalla plancia cambio il modello del capo-squadra con il selettore (`POST /api/offices/staff`); il turno successivo usa il nuovo modello (modello finto che riporta il proprio nome); `CATALOG` (`providers.py:59`) aggiornato |
| 15 | Nessun file del progetto cambia prima dell'approvazione | test con una CLI finta che scrive nel worktree: l'hash del checkout del progetto resta identico finché la proposta non è approvata; dopo `apply` cambia; dopo `rollback` torna uguale (vale anche per l'esecutore cloud finto) |
| 16 | `edit.live` nasce da entrambe le sorgenti | agente interno finto (hook di `NativeEditor`) e CLI finta (osservatore a polling a 300 ms): l'evento arriva entro 1 s in entrambi i casi |
| 17 | Progetto dall'inizio alla fine | modelli finti portano un progetto da `draft` a `closed` (sez. 6bis); a turno manca ognuno dei tre ok (idea, spec, prodotto) e il progetto resta fermo nello stato precedente; ok con hash vecchio → rifiutato |
| 18 | Ambiente cloud dietro lo stesso contratto | con esecutore cloud finto: spento di default; acceso, passa da `gate.may_start` e da `guard` (riserva negata oltre il tetto), costo nel `ledger`; **prova reale** su un server configurato: collegamento, esecuzione, interruzione e conteggio del costo. Il capo ha scelto (08/12) niente server per ora: il criterio si chiude con l'esecutore cloud finto più la voce «cloud-2 rimandata» nel registro; la prova reale va alla tappa «cloud-2» |
| 20 | Mission Control e SearchJob mappati | esistono `tmp/riuso/H-mission-control.md` e `tmp/riuso/I-searchjob.md` con una mappa C/R/P/E per modulo, ognuno con file:riga del repo sorgente; nessun modulo marcato C senza licenza annotata; i file esistono prima dell'inizio delle sez. 4 e 6 |
| 19 | `room_chat` aspetta l'ok | con modello finto, senza «Approva piano» nessun incarico parte; con ok parte un incarico per agente |

## 14. Decisioni (nessuna domanda aperta)

### Decisioni del capo (08/12/2026)
- **Spec approvato** (08/12, ~18:35).
- **Dipendenze: sì a tutti**, con licenza e provenienza annotate. Programmi esterni: binari Windows di Weave v0.7.1,
  ccusage via npm, Codex CLI, Gemini CLI e Copilot CLI (oltre a Claude Code). Vendor: `@codemirror/merge`,
  SortableJS e uPlot.
- **Bacheca privata a due canali:** `private_to_owner` (il capo-squadra non vede né il contenuto né il conteggio dei
  messaggi) e `private_to_lead`.
- **Cloud: niente server per ora (costo 0 €).** Il criterio 18 si chiude con l'esecutore cloud finto; la prova reale
  va alla tappa «cloud-2».

### Decisioni di Carlo
- **Cambio EUR/USD: di Carlo** (decisione tecnica, 08/12, `decisioni-capo.md:9`). Si imposta a mano in `governor.usd_per_eur`,
  arrotondato a sfavore, con avviso nella plancia se è più vecchio di 30 giorni. Niente rete.
- **Abbonamenti: di Carlo**, in applicazione della scelta del capo «token diretto dove il
  provider lo consente», sulle fonti della sez. 5:
  - ChatGPT/Codex: token di accesso Codex negli script fidati (più la CLI); mai scraping del sito;
  - Claude: solo Claude Code non modificato, col login del capo (token diretto vietato);
  - Gemini e DeepSeek: chiave API a consumo, dentro il tetto (Gemini: token diretto vietato, pilotaggio headless non verificato);
  - Copilot: per prudenza solo la CLI `-p`, finché il token diretto non è documentato.
- **Codex, Gemini CLI e Copilot CLI: B, tutti e quattro subito**, nello stesso piano, per coerenza
  con «tutto in un piano unico». Dove la regola del contatore (sez. 5) o i termini bloccano una CLI, quella resta
  in modo `ask` o bloccata, ma il codice c'è.
- **Mission Control e SearchJob: restano**, perché il capo ha scelto il riuso «tutte e 4». Una tappa
  di lettura, prima delle sez. 4 e 6, produce la mappa C/R/P/E di entrambi (sez. 10.1). Il ponte JSON sostituisce
  la copia solo per Weave.

**Limite noto (revisione 10/12/2026), token del pannello S14b:** il cookie del pannello si dà a chi manda `Sec-Fetch-Dest: document`, intestazione falsificabile; i cookie non distinguono le porte. Protegge da client MCP che non imitano un browser, non da un processo locale ostile con shell sull'host. Correzione proposta (decide il capo): abbinamento una tantum con un codice mostrato in console o nella tray.
