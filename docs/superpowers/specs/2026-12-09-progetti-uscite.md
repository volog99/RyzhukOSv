# Uscite verso modelli e servizi esterni (`ryzhuk_os/`, `main` = `a50fb18`, S08 #27; i giri 1-5 erano a `71f2a20`)

## Metodo (dal giro 5): l'inventario e' l'uscita di una scansione, non un elenco scritto a mano

`tests/scansione_uscite.py` (stdlib, `ast`) gira su tutto `ryzhuk_os/` (306 file `.py` a `a50fb18`) con `python -I tests/scansione_uscite.py ryzhuk_os --web`;
l'uscita grezza e' in l'uscita dello scanner (si rigenera con `python -I tests/scansione_uscite.py ryzhuk_os --web`) (una riga `file:riga`, primitiva, funzione, tipo; in coda le righe `WEB`). Risolve gli
import con alias (`import x as y`, `from x import y as z`, anche dentro le funzioni, anche relativi), le assegnazioni
semplici (`u = ctypes.windll.user32`, `self.proc = PtyProcess.spawn(...)`, `with ... as x`) e i nomi di primo livello
che contengono una primitiva (quattro tipi di riga: `import`, `chiamata`, `riferimento` senza parentesi, `indiretta` =
chiamata a una funzione o classe pubblica di `ryzhuk_os` che contiene una primitiva, anche per via di un'altra funzione
dello stesso modulo).

Risultato a `a50fb18`: **282 righe in 60 file** (120 chiamate, 60 import, 17 riferimenti, 85 indirette), raggruppate in 195 voci
(file, funzione). Ogni riga e' in una delle tre colonne della tabella in fondo: coperta da una voce (231 righe), nuova
voce (4 righe: B12 e B13), solo locale con il motivo (47 righe). Rispetto a `71f2a20` (261 righe, 57 file): +2 di S08
(`weave_live_verify.py:15` import e `:62` `subprocess.run` in `subprocess_runner`, gate di verifica del Workspace: E) e +19
di `win32com`/`pythoncom` (`tts.py` 7 righe, `stt.py` 11 righe, `server.py:1352` indiretta: E, SAPI). I numeri di riga di
`permissions.py` (+10 da `:229`) non sono nella tabella: stanno nella spec 7.4.
**Il test AST di PG0 non usa questa tabella com'e': si rigenera sul commit della tappa** (scansione + classificazione delle
righe nuove), perche' ogni PR che aggiunge una riga la fa fallire finche' non e' classificata. Nessuna riga senza colonna: il generatore
(il generatore della tabella di confronto) si ferma se una riga non ha regola.

### Elenco delle primitive (costante `PRIMITIVE`; il test AST di PG0 usa la stessa)
```
PRIMITIVE = (
    "subprocess", "os.system", "os.startfile", "os.popen", "os.exec*", "os.spawn*",
    "os.posix_spawn", "asyncio.create_subprocess_*", "pty", "winpty", "pexpect",
    "urllib", "http.client", "socket", "ssl", "smtplib", "imaplib", "poplib",
    "ftplib", "telnetlib", "xmlrpc", "webbrowser", "requests", "httpx", "aiohttp",
    "urllib3", "websockets", "websocket", "paramiko", "grpc",
    "ctypes", "windll", "win32api", "win32gui", "win32clipboard", "win32con",
    "pyautogui", "pyperclip", "pynput", "keyboard", "mouse",
    "win32com", "pythoncom", "comtypes",
    "openai", "anthropic", "litellm", "ollama", "google.generativeai", "google.genai",
    "mistralai", "cohere", "groq", "together", "boto3", "playwright",
    "importlib.import_module", "__import__",
)
ESCLUSE (solo stringhe o tipi, nessuna rete): urllib.parse, urllib.error, ctypes.wintypes
ctypes conta solo se si arriva a una libreria nativa: windll, oledll, WinDLL, OleDLL, CDLL, PyDLL, cdll, pydll, LoadLibrary
metodi di invio su oggetti nati da subprocess/httpx/requests/urllib/socket/ssl/smtplib/playwright/pty/winpty/asyncio:
write writelines send sendall sendto send_message sendmail post put patch request stream communicate exec_command
fill type press click goto evaluate spawn run start   (e .stdin.write, .stdin.writelines, .communicate)
(* = prefisso: os.exec* copre os.execv, os.execve, ...)
```

### Limiti dichiarati della scansione (12)
1. Oggetti che passano tra funzioni o moduli (valore di ritorno, argomento): non seguiti. Ripiego: le righe `indiretta` danno i chiamanti diretti di ogni funzione o classe pubblica con primitiva.
2. Nomi costruiti a runtime: `getattr(mod, nome)`, `importlib.import_module(variabile)`, `eval`/`exec`. `__import__` e `import_module` sono nell'elenco e finiscono in tabella; i nomi in variabile no.
3. Programmi lanciati da programmi (git, gh, le CLI degli agenti, i server MCP, `powershell`): la scansione vede il punto di lancio, non cio' che il programma poi manda.
4. Librerie con nome non in elenco: la scansione non le vede. Ripiego nel test di PG0: ogni import di primo livello che non e' stdlib, non e' del progetto e non sta in `pyproject.toml` fa fallire il test.
5. Server in ingresso (`http.server`, `mcp_server.dispatch`): non sono primitive di uscita; la risposta a una chiamata in ingresso e' la voce B3, dichiarata a mano.
6. Metodi su oggetti non tracciati (un `Client` ricevuto come argomento): la riga c'e' alla creazione (`httpx.Client(...)`), non a ogni `.post`.
7. Righe `riferimento`: costanti ed eccezioni (`PIPE`, `TimeoutExpired`, `HTTPError`, `user32`, ...) sono tolte (`PASSIVI`); un riferimento a una funzione passata come valore (`run = subprocess.run`, `ollama_export.py:71`) resta.
8. `web/` (navigatore): scansionato solo con `--web`, per espressione regolare su `href`/`src`/`action`, `url()`, `@import`, `fetch(`, `EventSource(`, `WebSocket(` e `.open(` con URL assoluto non locale. Non vede attributi senza virgolette (`src=https://…`), `sendBeacon`, `window.open`, `<a ping=`, `import()` dinamico e `new Worker(` (oggi zero istanze). Non vede URL costruiti a runtime (le `fetch(percorso)` e il `WebSocket(url)` di `index.html:5493` sono relativi o `location.host`, verificati a mano). Risultato: 3 righe, tutte Google Fonts (`index.html:7-9`: `fonts.googleapis.com`, `fonts.gstatic.com`). **Non c'e' nessuna `Content-Security-Policy`** (grep su `server.py`: zero): mitigazione proposta in PG7 (font in `web/vendor/`, intestazione CSP con `script-src 'self' 'nonce-{N}'` senza `'unsafe-inline'`, `connect-src 'self'` e `img-src 'self' data:`, più `nosniff` e `no-store`, i 76 `onclick` riscritti con valori da `dataset` (spec 7.4), test con PR finta), limite dichiarato fino ad allora.
9. `scripts/` (fuori da `ryzhuk_os/`): non e' nella scansione di base. Prova con la stessa scansione: 23 righe in 9 file, quasi tutte `subprocess.run`/`Popen` dei gate locali (`quality_gate.py`, `test_baseline.py`, `mypy_baseline.py`, ...) e `verify_compute_control.py:38`/`:43` (`urllib` verso `127.0.0.1`). Non inventariati, due casi con uscita vera: `weave_real_provider_smoke.py` manda a provider veri solo con `--confirm-api-spend` (testo sintetico); `backup_locale.py:78-103` copia `data/` (`fernet.key`, `hub.sqlite3`) in `--dove`, una cartella qualunque (anche di rete o sincronizzata): la sceglie il capo.
10. `cli.py:41`: `--url` (`cli.py:262`) accetta qualunque host e `call` gli manda `X-Hub-Token` letto da `data/token.txt` (`cli.py:33`, `:45`); `DEFAULT_URL` (`cli.py:27`) e' `127.0.0.1`. Esente, ma con questo motivo.
11. SAPI/COM (`tts.py:47`, `stt.py:54`): `win32com.client.Dispatch` accetta qualunque server COM (per esempio `Outlook.Application`); oggi sono `SAPI.SpVoice` e `SAPI.SpInProcRecognizer`, locali. Il test AST li vede (`win32com`, `pythoncom`, `comtypes` in `PRIMITIVE`) e la riga approvata e' legata a quella funzione: un `Dispatch` in un'altra funzione fa fallire il test. L'argomento di `Dispatch` non e' controllato. `pywin32` non e' in `pyproject.toml`: l'import e' dentro funzione (`tts.py:22`/`:43`, `stt.py:20`/`:40`), quindi il controllo (3) vale per ogni import, anche dentro una funzione.
12. Metodi e primitive invisibili (zero istanze oggi, grep su `ryzhuk_os/` e `scripts/`): (a) metodi di un oggetto nato da una primitiva filtrata non in `INVIO`: `get`, `head`, `delete`, `options`, `open` (`c = httpx.Client(); c.get(url+s)`, `urllib.request.build_opener().open(...)`): una riga alla creazione, nessuna all'invio; (b) primitive della stdlib fuori elenco, e quindi fuori anche dal controllo (3): `asyncio.subprocess.create_subprocess_exec`, `loop.subprocess_exec`/`subprocess_shell`, `asyncio.open_connection`, `os.posix_spawnp`, `logging.handlers` (`SMTPHandler`, `HTTPHandler`, `SocketHandler`, `SysLogHandler`), `multiprocessing.connection`. Si aggiungono a `PRIMITIVE` e a `tests/fakes/egress_bypass.py` quando compare la prima istanza, o in PG0 se costa poco.

Esame prima/dopo: la scansione ha trovato da sola `desktop.py:300` (`SendInput`, B12), `hub.py:1084` (`run_desktop`),
`action_executor.py:79`, `terminal.py:86`/`:94`/`:96` (`_WinPty`), `sso.py:74`, `safe_http.py:76`, `connectors.py:109`,
`lsp.py:100`, e i riferimenti senza parentesi `model_lab/ollama_export.py:71`/`:117` (`run = subprocess.run`).

## Voci dell'inventario (A = verso un modello, B = verso agenti e servizi): riletta con grep al giro 5
## A. Testo verso un modello (prompt o embedding)

| # | file:riga | funzione | cosa manda | chi la chiama |
|---|---|---|---|---|
| A1 | `providers.py:1148` (invio: `_open` `:298` per Anthropic, compatibili OpenAI e Ollama; `litellm.completion` `:859`) | `run` | `system` + `messages`: chat, schermate (`hub.py:1819`) e immagini allegate (`hub.py:539`) come blocchi `image` (`providers.py:407`), `@file` (`mentions.py:66` → `files.py:82`), indice (`hub.py:1577`), regole (`hub.py:1594`), uscite degli strumenti (`run_commands` `hub.py:856`, connettori `hub.py:1065`, `selfedit.Editor.read` `selfedit.py:137` via `hub.py:943`), `leggi_file` delle missioni (`mission.py:535`) | `hub.py:773` (`compact`), `hub.py:1150` (`_provider_call`, da `hub.py:1654`: `Hub.ask` `hub.py:1215`, a sua volta da `mission.py:792`, `router.py:335`/`:357`/`:401`, `evaluate.py:158`/`:199`, `organization.py:137`, Telegram via `say_to_agent`), `mission.py:694` (`_summarize_log`), `server.py:4421` (`_playground` `:4397`), `server.py:6306` (`_offices_generate` `:6281`), `assistant_adapter.py:1204` (`chat_via_models` `:1142`, da `server.py:2114`) |
| A2 | `providers.py:954` (cwd `:962`; A2a `ExternalAgentRun`, A2b agenti `terminal` di chat e missione) | `_terminal` (dentro `run`) | prompt appiattito (`_flatten` `:934`) sullo stdin della CLI; la CLI legge **da sola** i file del suo cwd | come A1 |
| A3 | `providers.py:1060` (`_flatten` `:1089`) | `_browser` (dentro `run`) | prompt appiattito in una pagina web via Playwright | come A1 |
| A4 | `providers.py:1233` | `ollama_quick_test` (`:1199`) | prompt di prova del capo, Ollama locale | `server.py:3920` |
| A5 | `completion.py:132` | `fim_suggestions` (`:108`) | testo dell'editor attorno al cursore (file aperto da `server.py:1714`, anche `.env`) al provider FIM (DeepSeek) | `complete` `completion.py:159` ← `server.py:5478` (`/api/complete`) |
| A6 | `embeddings.py:147` | `openai_embedder.embed` (`:126`, `:142`) | testo da vettorizzare a un servizio remoto compatibile OpenAI (scelto con `embedding_provider`, `embeddings.py:178`) | `embeddings.embed` (`:70`) ← `code_index.py:150` (pezzo di ogni simbolo dei file indicizzati, da `_index_sync` `server.py:216`/`:226`), `code_index.py:272` (domanda), `knowledge.py:71` (documenti, anche pagine web `knowledge.py:127`), `code_memory.py:403` |
| A7 | `embeddings.py:170` | `ollama_embedder.embed` (`:163`) | come A6, Ollama locale (`local_team.configure_embedder` `local_team.py:548`) | come A6 |
| A8 | `role_eval.py:349` | `default_ask` | prompt fissi di valutazione, Ollama locale | `role_eval.py:390` ← `server.py:3952` |
| A9 | `model_lab/eval_golden.py:55` | `ask_ollama` | prompt fissi del banco «golden», Ollama locale | `model_lab/service.py`, `role_eval.py`, `team_dev.py`, `division_bundle.py` |

## B. Contenuto verso agenti, processi o servizi esterni

| # | file:riga | funzione | cosa manda | chi la chiama |
|---|---|---|---|---|
| B1 | `connectors.py:162` (processo `:109`) | `Connector._send` | argomenti degli strumenti MCP scelti dal modello, sullo stdin del server MCP | `call` ← `hub.py:1065` (`use_tools` `:1037`, dopo `gate.check` «connettori»), `hub.py:849` (`connectors_of`) |
| B2 | `connectors.py:313` | `HttpConnector._request` | come B1, via HTTP | come B1 |
| B3 | `mcp_server.py:219` (`call_tool` `:164`) | `dispatch` | a chi chiama da fuori: agenti, stanze, testo delle conversazioni (`cerca_conversazioni`) | `server.py:4650` |
| B4 | `assistant_proxy.py:286`, `:337` | `forward`, `open_event_stream` | richieste al processo dell'assistente, solo `127.0.0.1` (`:261`) | `server.py:1835`, `:5944`, `:5982` |
| B5 | `channels.py:62` | `Telegram._call` | risposte degli agenti al capo (`channels.py:88`) | `server.py:1697` |
| B6 | `alerts.py:46`, `:56`, `:71`, `:102` (SMTP) | `send`, `_email` | testo degli avvisi (webhook, ntfy, Pushover, posta) | `alerts.notify` ← `gate.py:151`, `hub.py:1191`, `mission.py:818`/`:838`, `schedule.py:252` |
| B7 | `events.py:47` (`safe_http`) | `_send` | **TOLTA (G1, 10/12/2026: ganci in uscita eliminati).** Era: eventi ai webhook, anche `text[:200]` dei messaggi del capo (`hub.py:440`, `:1290`) | `events.dispatch` ← `hub.py:440`/`:1204`/`:1290`, `mission.py:848`, `schedule.py:363` |
| B8 | `telemetry.py:139` | `export` | span OTLP (nomi e tempi) | `server.py:3312` |
| B9 | `a2a.py:69` | `send_message` | messaggio a un agente A2A | solo `cli.py:1106` |
| B10 | `tools.py:283` | `run` | comandi di shell degli agenti: possono uscire in rete se non girano nel recinto | `hub.py:856` (`run_commands`) |
| B11 | `hub.py:891` (`run_terminal`) → `terminal.py:86`/`:94`/`:96` (Windows, `_WinPty`, scelto da `:248-250`), `:134` (POSIX), `:195`/`:209` (riserva a pipe) | `Terminal` | comandi del modello in un PTY persistente, cwd `tools.workdir(agent)` o radice della plancia (`hub.py:925`), rete libera; gate «terminale» `hub.py:904` | `hub.py:1801`, `hub.py:927` (`_terminal_for`) |
| B12 | `hub.py:1084` (`run_desktop`) → `desktop.py:932` (`execute`) → `:456` (`act`) → `:300` (`_send`, `SendInput`) | `desktop.execute` | testo e tasti scelti dal modello verso l'applicazione in primo piano (un browser, una shell), nessun filtro; permessi «mouse» e «tastiera» OFF, pericolo 2 (`permissions.py:249-262`); `gate.check` per ogni azione col dettaglio (`desktop.py:950`); secondo percorso `compute/control.py:548` → `action_executor.py:79`, senza chiamanti (`execute_action`) | `hub.py:1084` |
| B13 | `sso.py:74` | `exchange` | `client_secret` e `code` OAuth in POST al `token_endpoint`, che viene dal documento di discovery scaricato (`sso.py:45`); avviato dal capo | `server.py:1250` (`_sso_callback`) |

## C. Solo letture (nessun contenuto nostro esce; `sso.py:74` e' uscito da qui: e' B13)
`openapi.py:54`, `parsers.py:120` (`fetch_text`, da `knowledge.py:127`), `sso.py:45`/`:93`, `openrouter_sync.py:42`,
`pricing.py:323`, `providers.py:1193`, `grafica_api.py:57`, `shell.py:30`, `local_team.py:39`/`:425`/`:436`,
`marketplace_discovery.py:59`, `marketplace_installer.py:54`.

## D. Senza chiamanti in produzione (grep del nome del modulo: zero import)
`cloud_bridge.py:152`/`:192`, `provider_executor.py:212`, `remote_adapters.py:124`, `mirofish_tool.py:163` (lo importa solo
`mirofish_workflow.py`, che nessuno importa).

## E. Processi locali senza rete propria (fuori inventario)
`lsp.py:100`, `bridge_process.py:123`, `sandbox.py:42`, `selfedit.py:255`/`:573`/`:595`, `desktop.py:601`, `server.py:2828`,
`cli.py:174`, `shell.py:50`, `terminal_sessions.py:104` e `server.py:6086` (terminale del capo), `providers.py:902` (taskkill), `model_lab/local_executor.py:87`, `model_lab/ollama_export.py:71`/`:117` (convert e `ollama create`, locali), `weave_live_verify.py:62` (`subprocess_runner`: gate di verifica del Workspace di S08, locale, `shell=False`), `tts.py:47` e `stt.py:54` (SAPI locale: voce dagli altoparlanti e microfono; `Dispatch` accetta qualunque server COM, limite 11). Il `Terminal` degli agenti (`terminal.py:86`/`:134`/`:195`) non è qui: è B11. Esenti da filtro ma con corpo: `cli.call` (`cli.py:41`), `local_team._unload_now` (`local_team.py:436`), `lsp.py:157`, `terminal.py:209`.

## Punto unico
Non esiste. `providers.run` copre A1-A3 ma non A4-A9 né B. Il Governor non lo è: `Metered` (`cost_governor.py:597`)
vede la stima e non il testo, e `chat_via_models` usa solo `estimate` (`assistant_adapter.py:1182`). Scelta in
spec §7.4: PG0 lo crea (`egress.outbound`) e un test AST lo rende obbligatorio.

Totale: 22 uscite con contenuto (A1-A9, B1-B13), 14 sole letture, 5 senza chiamanti.

## Confronto: ogni riga della scansione in una colonna

Colonne: **coperta** da una voce di questo inventario, **nuova voce**, **solo locale** con il motivo. Il test AST di PG0
ricava da questa tabella `tests/uscite_approvate.json` (chiave: file, funzione, primitiva; non la riga, che si sposta).

| file:riga | primitiva | funzione | tipo | coperta da / nuova / solo locale |
|---|---|---|---|---|
| `a2a.py:69` | `ryzhuk_os.safe_http.post` | `send_message` | indiretta | coperta: B9 |
| `action_executor.py:79` | `ryzhuk_os.desktop.act` | `DesktopActionExecutor.execute` | indiretta | coperta: B12 (secondo percorso: `compute/control.py:548`, `execute_action` senza chiamanti) |
| `alerts.py:24` | `httpx` | `<modulo>` | import | coperta: B6 |
| `alerts.py:46` | `httpx.post` | `_webhook.send` | chiamata | coperta: B6 |
| `alerts.py:56` | `httpx.post` | `_ntfy.send` | chiamata | coperta: B6 |
| `alerts.py:71` | `httpx.post` | `_pushover.send` | chiamata | coperta: B6 |
| `alerts.py:94, :102, :108` | `smtplib, smtplib.SMTP, smtplib.SMTP().send_message` | `_email.send` | chiamata/import | coperta: B6 |
| `assistant_adapter.py:1204` | `ryzhuk_os.providers.run` | `chat_via_models` | indiretta | coperta: A1 |
| `assistant_proxy.py:20` | `httpx` | `<modulo>` | import | coperta: B4 |
| `assistant_proxy.py:108, :109, :110, :118` | `ctypes.windll.crypt32, ctypes.windll.crypt32.CryptUnprotectData, ctypes.windll.kernel32...` | `_decrypt_dpapi` | chiamata/riferimento | solo locale: DPAPI: cifra e decifra il token locale, nulla esce |
| `assistant_proxy.py:130, :131, :132, :140` | `ctypes.windll.crypt32, ctypes.windll.crypt32.CryptProtectData, ctypes.windll.kernel32, ...` | `_encrypt_dpapi` | chiamata/riferimento | solo locale: DPAPI: cifra e decifra il token locale, nulla esce |
| `assistant_proxy.py:286` | `httpx.request` | `forward` | chiamata | coperta: B4 |
| `assistant_proxy.py:302` | `httpx.Client` | `EventStream.__init__` | riferimento | coperta: B4 |
| `assistant_proxy.py:337, :340` | `httpx.Client, httpx.Client().send, httpx.Timeout` | `open_event_stream` | chiamata | coperta: B4 |
| `bridge_process.py:23` | `subprocess` | `<modulo>` | import | coperta: E (`bridge_process.py:123`, programma locale, argomenti nostri) |
| `bridge_process.py:123` | `subprocess.Popen` | `_spawn` | chiamata | coperta: E (`bridge_process.py:123`, programma locale, argomenti nostri) |
| `channels.py:18` | `httpx` | `<modulo>` | import | coperta: B5 |
| `channels.py:62` | `httpx.post` | `Telegram._call` | chiamata | coperta: B5 |
| `cli.py:23` | `httpx` | `<modulo>` | import | solo locale: `cli.call` (`cli.py:41`): CLI del capo verso la plancia (`127.0.0.1` di base, `cli.py:27`); con `--url` (`cli.py:262`) manda il token di `token.txt` (`cli.py:33`, `:45`) all'host scelto dal capo (limite 10) |
| `cli.py:41` | `httpx.request` | `call` | chiamata | solo locale: `cli.call` (`cli.py:41`): CLI del capo verso la plancia (`127.0.0.1` di base, `cli.py:27`); con `--url` (`cli.py:262`) manda il token di `token.txt` (`cli.py:33`, `:45`) all'host scelto dal capo (limite 10) |
| `cli.py:129, :174` | `subprocess, subprocess.run` | `_bundle_command` | chiamata/import | coperta: E (`cli.py:174`, `shell.run`) |
| `cli.py:1283` | `ryzhuk_os.shell.run` | `main` | indiretta | coperta: E (`cli.py:174`, `shell.run`) |
| `cloud_bridge.py:8, :10` | `ssl, urllib.request` | `<modulo>` | import | coperta: D (senza chiamanti) |
| `cloud_bridge.py:145, :152, :153` | `ssl.create_default_context, urllib.request.Request, urllib.request.urlopen` | `VaultCloudStore._request` | chiamata | coperta: D (senza chiamanti) |
| `cloud_bridge.py:182, :192, :193` | `ssl.create_default_context, urllib.request.Request, urllib.request.urlopen` | `LiteLLMCloudGateway.chat` | chiamata | coperta: D (senza chiamanti) |
| `completion.py:117, :132` | `httpx, httpx.post` | `fim_suggestions` | chiamata/import | coperta: A5 |
| `compute/api.py:40` | `ryzhuk_os.performance.inventory.collect_inventory` | `inventory_state` | indiretta | solo locale: legge l'inventario hardware, nulla esce |
| `connectors.py:26, :30` | `httpx, subprocess` | `<modulo>` | import | coperta: B1 (`:109` avvio, `:166` invio; l'invio ha il filtro, l'avvio no) |
| `connectors.py:89` | `subprocess.Popen` | `Connector.__init__` | riferimento | coperta: B1 (`:109` avvio, `:166` invio; l'invio ha il filtro, l'avvio no) |
| `connectors.py:109` | `subprocess.Popen` | `Connector.start` | chiamata | coperta: B1 (`:109` avvio, `:166` invio; l'invio ha il filtro, l'avvio no) |
| `connectors.py:166` | `subprocess.Popen().stdin.write` | `Connector._send` | chiamata | coperta: B1 (`:109` avvio, `:166` invio; l'invio ha il filtro, l'avvio no) |
| `connectors.py:313` | `httpx.post` | `HttpConnector._request` | chiamata | coperta: B2 |
| `dashboard.py:75` | `ryzhuk_os.providers.installed_models_detailed` | `model_roster` | indiretta | solo locale: elenco dei modelli installati: lettura |
| `desktop.py:220, :223` | `ctypes.windll.shcore.SetProcessDpiAwareness, ctypes.windll.user32.SetProcessDPIAware` | `_ensure_windows` | chiamata | solo locale: legge dimensioni e posizione dello schermo |
| `desktop.py:236, :237, :238, :239, :240` | `ctypes.windll.user32, ctypes.windll.user32.GetSystemMetrics` | `_virtual_bounds` | chiamata/riferimento | solo locale: legge dimensioni e posizione dello schermo |
| `desktop.py:300` | `ctypes.windll.user32.SendInput` | `_send` | chiamata | **nuova voce:** B12 |
| `desktop.py:449` | `ctypes.windll.user32.GetCursorPos` | `_cursor_position` | chiamata | solo locale: legge dimensioni e posizione dello schermo |
| `desktop.py:529, :530, :542, :543, :544, :546, :547, :548, :558, :562, :563, :564` | `ctypes.windll.gdi32, ctypes.windll.gdi32.CreateCompatibleBitmap, ctypes.windll.gdi32.Cr...` | `_capture_win` | chiamata/riferimento | coperta: A1 (immagini, `hub.py:1819`; powershell e' anche E `desktop.py:601`) |
| `desktop.py:578, :601` | `subprocess, subprocess.run` | `_capture_powershell` | chiamata/import | coperta: A1 (immagini, `hub.py:1819`; powershell e' anche E `desktop.py:601`) |
| `division_bundle.py:410` | `ryzhuk_os.store.unseal` | `_read_vault_pem` | indiretta | solo locale: `store.unseal` della chiave del vault, locale |
| `embeddings.py:21` | `httpx` | `<modulo>` | import | coperta: A6 |
| `embeddings.py:147` | `httpx.post` | `openai_embedder.embed` | chiamata | coperta: A6 |
| `embeddings.py:170` | `httpx.post` | `ollama_embedder.embed` | chiamata | coperta: A7 |
| `events.py:47` | `ryzhuk_os.safe_http.post` | `_send` | indiretta | tolta (G1): i ganci in uscita non esistono più |
| `gate.py:66` | `ryzhuk_os.alerts.Budget` | `Gate.__init__` | indiretta | coperta: B6 |
| `gate.py:151` | `ryzhuk_os.alerts.notify` | `Gate.ask` | indiretta | coperta: B6 |
| `grafica_api.py:17` | `urllib.request` | `<modulo>` | import | coperta: C (sola lettura, `probe_ollama`) |
| `grafica_api.py:57` | `urllib.request.urlopen` | `probe_ollama` | riferimento | coperta: C (sola lettura, `probe_ollama`) |
| `hub.py:292, :293` | `ryzhuk_os.alerts.ErrorRateGuard, ryzhuk_os.alerts.LatencyGuard` | `Hub.__init__` | indiretta | coperta: B6 |
| `hub.py:773` | `ryzhuk_os.providers.run` | `Hub.compact` | indiretta | coperta: A1 |
| `hub.py:849` | `ryzhuk_os.connectors.get` | `Hub.connectors_of` | indiretta | coperta: B1 |
| `hub.py:885` | `ryzhuk_os.tools.execute` | `Hub.run_commands` | indiretta | coperta: B10 |
| `hub.py:927` | `ryzhuk_os.terminal.Terminal` | `Hub._terminal_for` | indiretta | coperta: B11 |
| `hub.py:943` | `ryzhuk_os.selfedit.Editor` | `Hub.edit_code` | indiretta | coperta: E (`selfedit`) |
| `hub.py:1065` | `ryzhuk_os.connectors.get` | `Hub.use_tools` | indiretta | coperta: B1 |
| `hub.py:1084` | `ryzhuk_os.desktop.execute` | `Hub.run_desktop` | indiretta | **nuova voce:** B12 |
| `hub.py:1150` | `ryzhuk_os.providers.run` | `Hub._provider_call.run` | indiretta | coperta: A1 |
| `hub.py:1191` | `ryzhuk_os.alerts.notify` | `Hub._provider_call` | indiretta | coperta: B6 |
| `ledger.py:100, :102` | `ryzhuk_os.store.seal, ryzhuk_os.store.unseal` | `Ledger._load_key` | indiretta | solo locale: chiave del registro (`seal`/`unseal`), locale; il valore va nell'elenco da togliere (M2) |
| `local_team.py:25` | `httpx` | `<modulo>` | import | coperta: C (sola lettura, Ollama locale) |
| `local_team.py:39` | `httpx.stream` | `_preview_inventory` | chiamata | coperta: C (sola lettura, Ollama locale) |
| `local_team.py:425` | `httpx.get` | `_ollama_ps` | chiamata | coperta: C (sola lettura, Ollama locale) |
| `local_team.py:436` | `httpx.post` | `_unload_now` | chiamata | coperta: esente (`local_team.py:436`, solo il nome del modello) |
| `local_team.py:551` | `ryzhuk_os.embeddings.ollama_embedder` | `configure_embedder` | indiretta | coperta: A7 |
| `lsp.py:17` | `subprocess` | `<modulo>` | import | coperta: E (`lsp.py:100`/`:157`, language server locale) |
| `lsp.py:77` | `subprocess.Popen` | `LspClient.__init__` | riferimento | coperta: E (`lsp.py:100`/`:157`, language server locale) |
| `lsp.py:100` | `subprocess.Popen` | `LspClient.start` | chiamata | coperta: E (`lsp.py:100`/`:157`, language server locale) |
| `lsp.py:157` | `subprocess.Popen().stdin.write` | `LspClient._send` | chiamata | coperta: E (`lsp.py:100`/`:157`, language server locale) |
| `marketplace_discovery.py:11, :13` | `socket, urllib.request` | `<modulo>` | import | coperta: C (sola lettura, `getaddrinfo` solo DNS) |
| `marketplace_discovery.py:50, :59` | `urllib.request.Request, urllib.request.urlopen` | `SafeJsonFetcher.get` | chiamata | coperta: C (sola lettura, `getaddrinfo` solo DNS) |
| `marketplace_discovery.py:86` | `socket.getaddrinfo` | `SafeJsonFetcher._reject_private_host` | chiamata | coperta: C (sola lettura, `getaddrinfo` solo DNS) |
| `marketplace_installer.py:12, :14` | `socket, urllib.request` | `<modulo>` | import | coperta: C (sola lettura, `getaddrinfo` solo DNS) |
| `marketplace_installer.py:48, :54` | `urllib.request.Request, urllib.request.urlopen` | `HttpPackageFetcher.fetch` | chiamata | coperta: C (sola lettura, `getaddrinfo` solo DNS) |
| `marketplace_installer.py:86` | `socket.getaddrinfo` | `HttpPackageFetcher._reject_private_host` | chiamata | coperta: C (sola lettura, `getaddrinfo` solo DNS) |
| `mirofish_tool.py:15` | `urllib.request` | `<modulo>` | import | coperta: D (senza chiamanti) |
| `mirofish_tool.py:156, :163` | `urllib.request.Request, urllib.request.urlopen` | `MiroFishTool._request` | chiamata | coperta: D (senza chiamanti) |
| `mission.py:253` | `ryzhuk_os.providers.models_menu` | `compose_brief` | indiretta | solo locale: elenco dei modelli, lettura |
| `mission.py:694` | `ryzhuk_os.providers.run` | `Mission._summarize_log` | indiretta | coperta: A1 |
| `mission.py:818, :838` | `ryzhuk_os.alerts.notify` | `Mission._run` | indiretta | coperta: B6 |
| `model_lab/eval_golden.py:19` | `httpx` | `<modulo>` | import | coperta: A9 |
| `model_lab/eval_golden.py:55` | `httpx.post` | `ask_ollama` | chiamata | coperta: A9 |
| `model_lab/local_executor.py:15` | `subprocess` | `<modulo>` | import | coperta: E (processo locale) |
| `model_lab/local_executor.py:87` | `subprocess.Popen` | `LocalGpuExecutor.run` | chiamata | coperta: E (processo locale) |
| `model_lab/local_executor.py:201` | `subprocess.Popen` | `LocalGpuExecutor._terminate` | riferimento | coperta: E (processo locale) |
| `model_lab/ollama_export.py:14` | `subprocess` | `<modulo>` | import | coperta: E (processo locale) |
| `model_lab/ollama_export.py:71` | `subprocess.run` | `convert_to_gguf` | riferimento | coperta: E (processo locale) |
| `model_lab/ollama_export.py:117` | `subprocess.run` | `ollama_create` | riferimento | coperta: E (processo locale) |
| `model_lab/service.py:172` | `ryzhuk_os.model_lab.local_executor.LocalGpuExecutor` | `ModelLabService._run_local_gpu` | indiretta | coperta: E (processo locale) |
| `openapi.py:54` | `ryzhuk_os.safe_http.get` | `fetch` | indiretta | coperta: C (sola lettura, `safe_http.get`) |
| `openrouter_sync.py:15` | `httpx` | `<modulo>` | import | coperta: C (sola lettura) |
| `openrouter_sync.py:42` | `httpx.get` | `fetch_models` | chiamata | coperta: C (sola lettura) |
| `parsers.py:120` | `ryzhuk_os.safe_http.get` | `fetch_text` | indiretta | coperta: C (sola lettura, `safe_http.get`) |
| `performance/inventory.py:69` | `ctypes.windll.kernel32.GlobalMemoryStatusEx` | `_total_ram_gb` | chiamata | solo locale: legge la RAM, nulla esce |
| `pricing.py:27` | `httpx` | `<modulo>` | import | coperta: C (sola lettura) |
| `pricing.py:323` | `httpx.get` | `refresh` | chiamata | coperta: C (sola lettura) |
| `provider_executor.py:15` | `urllib.request` | `<modulo>` | import | coperta: D (senza chiamanti) |
| `provider_executor.py:141` | `ryzhuk_os.terminal.Terminal` | `ProviderExecutor._run_terminal` | indiretta | coperta: D (senza chiamanti) |
| `provider_executor.py:205, :212` | `urllib.request.Request, urllib.request.urlopen` | `ProviderExecutor._post` | chiamata | coperta: D (senza chiamanti) |
| `providers.py:32, :39` | `httpx, subprocess` | `<modulo>` | import | coperta: A1 |
| `providers.py:302, :304, :305` | `httpx.Client, httpx.Client().send, httpx.Request` | `_open` | chiamata | coperta: A1 |
| `providers.py:838, :859` | `litellm, litellm.completion` | `_litellm` | chiamata/import | coperta: A1 |
| `providers.py:902` | `subprocess.run` | `_kill_tree` | chiamata | coperta: E (`providers.py:902`, taskkill) |
| `providers.py:954, :979` | `subprocess.Popen, subprocess.Popen().stdin.write` | `_terminal` | chiamata | coperta: A2 |
| `providers.py:1070, :1090` | `playwright.sync_api.sync_playwright` | `_browser` | chiamata/import | coperta: A3 |
| `providers.py:1193` | `httpx.get` | `installed_models_detailed` | chiamata | coperta: C (sola lettura, `providers.py:1193`) |
| `providers.py:1324, :1340` | `litellm, playwright` | `probe` | import | solo locale: prova se il modulo si importa, nessuna chiamata |
| `remote_adapters.py:12, :13` | `ssl, urllib.request` | `<modulo>` | import | coperta: D (senza chiamanti) |
| `remote_adapters.py:49` | `paramiko` | `SSHRemoteAdapter.__init__` | import | coperta: D (senza chiamanti) |
| `remote_adapters.py:117, :124, :125` | `ssl.create_default_context, urllib.request.Request, urllib.request.urlopen` | `RunPodAdapter.graphql` | chiamata | coperta: D (senza chiamanti) |
| `role_eval.py:32` | `httpx` | `<modulo>` | import | coperta: A8 |
| `role_eval.py:349` | `httpx.post` | `default_ask` | chiamata | coperta: A8 |
| `role_eval.py:359` | `ryzhuk_os.embeddings.ollama_embedder` | `default_embedder` | indiretta | coperta: A7 |
| `router.py:89` | `ryzhuk_os.providers.installed_models` | `_free_menu` | indiretta | solo locale: elenco dei modelli installati, lettura |
| `router.py:103` | `ryzhuk_os.providers.models_menu` | `compose_router_prompt` | indiretta | solo locale: elenco dei modelli installati, lettura |
| `router.py:203` | `ryzhuk_os.providers.installed_models` | `resolve_model._ollama_ready` | indiretta | solo locale: elenco dei modelli installati, lettura |
| `router.py:369` | `ryzhuk_os.providers.installed_models` | `route` | indiretta | solo locale: elenco dei modelli installati, lettura |
| `safe_http.py:11, :14` | `httpx, socket` | `<modulo>` | import | coperta: B7 / C |
| `safe_http.py:38` | `socket.getaddrinfo` | `_resolve_public` | chiamata | solo locale: solo DNS |
| `safe_http.py:75, :76` | `httpx.Client, httpx.Client().post` | `post` | chiamata | coperta: B7 (i ganci, `events._send`, sono stati tolti in G1; resta l'unico chiamante `a2a`, esente B9) |
| `safe_http.py:91` | `httpx.Client` | `get` | chiamata | coperta: C (sola lettura) |
| `sandbox.py:14` | `subprocess` | `<modulo>` | import | coperta: E (`sandbox.py:42`) |
| `sandbox.py:42` | `subprocess.run` | `available` | chiamata | coperta: E (`sandbox.py:42`) |
| `schedule.py:252` | `ryzhuk_os.alerts.notify` | `Scheduler._alert` | indiretta | coperta: B6 |
| `schedule.py:447` | `ryzhuk_os.alerts.notify` | `Scheduler.fire` | indiretta | coperta: B6 |
| `secure_tool_runtime.py:152` | `ryzhuk_os.sandbox.available` | `SecureToolRuntime.prepare_execution` | indiretta | coperta: E (`sandbox.available`) |
| `selfedit.py:29` | `subprocess` | `<modulo>` | import | coperta: E (`selfedit.py:255`/`:573`/`:595`) |
| `selfedit.py:255` | `subprocess.run` | `Editor._checkpoint` | chiamata | coperta: E (`selfedit.py:255`/`:573`/`:595`) |
| `selfedit.py:573` | `subprocess.run` | `Editor.run_tests` | chiamata | coperta: E (`selfedit.py:255`/`:573`/`:595`) |
| `selfedit.py:595` | `subprocess.run` | `Editor.diagnostics` | chiamata | coperta: E (`selfedit.py:255`/`:573`/`:595`) |
| `server.py:32` | `httpx` | `<modulo>` | import | solo locale: import usato solo per `httpx.HTTPError` nelle eccezioni, nessuna chiamata |
| `server.py:158` | `ryzhuk_os.store.Store` | `<modulo>` | indiretta | solo locale: apre il database locale |
| `server.py:159` | `ryzhuk_os.embeddings.configure` | `<modulo>` | indiretta | coperta: A6/A7 (configurazione) |
| `server.py:175, :183` | `ryzhuk_os.local_team.install_vram_guard, ryzhuk_os.providers.installed_models_detailed` | `_start_local_team` | indiretta | coperta: C (sola lettura, Ollama locale) |
| `server.py:288` | `ryzhuk_os.lsp.LspClient` | `<modulo>` | indiretta | coperta: E (`lsp.py`) |
| `server.py:306, :310, :311` | `ryzhuk_os.marketplace_discovery.GitHubRepositoryDiscovery, ryzhuk_os.marketplace_discov...` | `<modulo>` | indiretta | coperta: C (sola lettura) |
| `server.py:479` | `ryzhuk_os.store.secret_protection` | `snapshot` | indiretta | solo locale: stato locale (`store.secret_protection`, inventario) |
| `server.py:774` | `ryzhuk_os.performance.inventory.collect_inventory` | `_compute_inventory` | indiretta | solo locale: stato locale (`store.secret_protection`, inventario) |
| `server.py:1226` | `ryzhuk_os.sso.discover` | `_sso_authorize` | indiretta | coperta: C (sola lettura, `sso.py:45`/`:93`) |
| `server.py:1249, :1260` | `ryzhuk_os.sso.discover, ryzhuk_os.sso.fetch_jwks` | `_sso_callback` | indiretta | coperta: C (sola lettura, `sso.py:45`/`:93`) |
| `server.py:1250` | `ryzhuk_os.sso.exchange` | `_sso_callback` | indiretta | **nuova voce:** B13 |
| `server.py:1352` | `ryzhuk_os.stt.listen` | `_stt` | indiretta | coperta: E (`stt.py:54`, SAPI locale) |
| `server.py:1636` | `ryzhuk_os.connectors.get` | `_probe_server` | indiretta | coperta: B1 |
| `server.py:1697` | `ryzhuk_os.channels.Telegram` | `<modulo>` | indiretta | coperta: B5 |
| `server.py:1835` | `ryzhuk_os.assistant_proxy.forward` | `_assistant_forward` | indiretta | coperta: B4 |
| `server.py:2012` | `ryzhuk_os.selfedit.Editor` | `_adapter_create_proposal` | indiretta | coperta: E (`selfedit`, `server.py:2828`) |
| `server.py:2825, :2828` | `subprocess, subprocess.run` | `_division_bundle_parse_body` | chiamata/import | coperta: E (`selfedit`, `server.py:2828`) |
| `server.py:3067` | `ryzhuk_os.embeddings.configure` | `_set_setting` | indiretta | coperta: A6/A7 (configurazione) |
| `server.py:3312` | `ryzhuk_os.telemetry.export` | `_otel_export` | indiretta | coperta: B8 |
| `server.py:3546` | `ryzhuk_os.selfedit.Editor` | `_apply_hunks` | indiretta | coperta: E (`selfedit`, `server.py:2828`) |
| `server.py:3565` | `ryzhuk_os.selfedit.Editor` | `_apply_proposal` | indiretta | coperta: E (`selfedit`, `server.py:2828`) |
| `server.py:3583` | `ryzhuk_os.selfedit.Editor` | `_rollback_proposal` | indiretta | coperta: E (`selfedit`, `server.py:2828`) |
| `server.py:3618` | `ryzhuk_os.pricing.refresh` | `_refresh_pricing` | indiretta | coperta: C (sola lettura) |
| `server.py:3689` | `ryzhuk_os.providers.installed_models` | `_models` | indiretta | coperta: C (sola lettura, Ollama locale) |
| `server.py:3749` | `ryzhuk_os.providers.installed_models_detailed` | `_local_model_installed_by_tag` | indiretta | coperta: C (sola lettura, Ollama locale) |
| `server.py:3920` | `ryzhuk_os.providers.ollama_quick_test` | `_local_model_profile_quick_test` | indiretta | coperta: A4 |
| `server.py:3952` | `ryzhuk_os.role_eval.run_role_eval` | `_local_model_profile_role_eval_run` | indiretta | coperta: A8 |
| `server.py:4421` | `ryzhuk_os.providers.run` | `_playground` | indiretta | coperta: A1 |
| `server.py:5478` | `ryzhuk_os.completion.complete` | `_complete` | indiretta | coperta: A5 |
| `server.py:5944` | `ryzhuk_os.assistant_proxy.open_event_stream` | `Handler._assistant_events` | indiretta | coperta: B4 |
| `server.py:5982` | `ryzhuk_os.assistant_proxy.open_event_stream` | `Handler._assistant_graph_events` | indiretta | coperta: B4 |
| `server.py:6086` | `ryzhuk_os.terminal.Terminal` | `Handler._terminal_ws` | indiretta | solo locale: terminale del capo: scrive il capo, non il modello (E, `server.py:6086`) |
| `server.py:6306` | `ryzhuk_os.providers.run` | `_offices_generate` | indiretta | coperta: A1 |
| `server.py:6341` | `ryzhuk_os.performance.inventory.collect_inventory` | `_models_local_refresh` | indiretta | coperta: C (sola lettura, Ollama locale) |
| `server.py:6456` | `ryzhuk_os.local_team.ensure_vram_budget` | `_models_team_ensure_vram` | indiretta | coperta: C (sola lettura, Ollama locale) |
| `server.py:7280` | `ryzhuk_os.store.secret_protection` | `main` | indiretta | solo locale: stato locale (`store.secret_protection`, inventario) |
| `shell.py:16, :19` | `subprocess, urllib.request` | `<modulo>` | import | coperta: E (`shell.py:50`) |
| `shell.py:30` | `urllib.request.urlopen` | `is_up` | chiamata | solo locale: sonda `127.0.0.1` della plancia, nulla esce |
| `shell.py:50` | `subprocess.Popen` | `ensure_server` | chiamata | coperta: E (`shell.py:50`) |
| `sso.py:25` | `httpx` | `<modulo>` | import | coperta: C (sola lettura, `sso.py:45`/`:93`) |
| `sso.py:45` | `httpx.get` | `discover` | chiamata | coperta: C (sola lettura, `sso.py:45`/`:93`) |
| `sso.py:74` | `httpx.post` | `exchange` | chiamata | **nuova voce:** B13 |
| `sso.py:93` | `httpx.get` | `fetch_jwks` | chiamata | coperta: C (sola lettura, `sso.py:45`/`:93`) |
| `store.py:508, :509, :515` | `ctypes.windll.crypt32, ctypes.windll.crypt32.CryptProtectData, ctypes.windll.crypt32.Cr...` | `_dpapi` | chiamata/riferimento | solo locale: DPAPI: protegge il segreto in locale |
| `stt.py:20` | `win32com.client` | `available` | import | coperta: E (`stt.py:54`, SAPI locale: microfono in ingresso; limite 11) |
| `stt.py:39, :40, :52, :54, :55, :57, :58, :59, :62, :65` | `pythoncom, pythoncom.CoInitialize, pythoncom.CoUninitialize, pythoncom.PumpWaitingMessa...` | `_listen_sapi` | chiamata/import | coperta: E (`stt.py:54`, SAPI locale: microfono in ingresso; limite 11) |
| `team_dev.py:43` | `httpx` | `<modulo>` | import | coperta: A8 (`role_eval`) |
| `team_dev.py:849` | `ryzhuk_os.role_eval.default_ask` | `execute_experiment.bounded` | indiretta | coperta: A8 (`role_eval`) |
| `team_dev.py:867, :868` | `ryzhuk_os.role_eval.run_role_eval` | `execute_experiment` | indiretta | coperta: A8 (`role_eval`) |
| `telemetry.py:17` | `httpx` | `<modulo>` | import | coperta: B8 |
| `telemetry.py:139` | `httpx.post` | `export` | chiamata | coperta: B8 |
| `terminal.py:24` | `subprocess` | `<modulo>` | import | coperta: B11 |
| `terminal.py:84, :86` | `winpty.PtyProcess, winpty.PtyProcess.spawn` | `_WinPty.__init__` | chiamata/import | coperta: B11 |
| `terminal.py:94, :96` | `winpty.PtyProcess.spawn().write` | `_WinPty.write` | chiamata | coperta: B11 |
| `terminal.py:130, :132, :134` | `pty, pty.openpty, subprocess.Popen` | `_PosixPty.__init__` | chiamata/import | coperta: B11 |
| `terminal.py:195` | `subprocess.Popen` | `_Pipe.__init__` | chiamata | coperta: B11 |
| `terminal_sessions.py:104` | `ryzhuk_os.terminal.Terminal` | `TerminalSession.start` | indiretta | solo locale: terminale del capo: scrive il capo (E, `terminal_sessions.py:104`) |
| `tools.py:33` | `subprocess` | `<modulo>` | import | coperta: B10 |
| `tools.py:281, :283` | `ryzhuk_os.sandbox.wrap, subprocess.run` | `run` | chiamata/indiretta | coperta: B10 |
| `tts.py:22` | `win32com.client` | `available` | import | coperta: E (`tts.py:47`, SAPI locale: voce dagli altoparlanti; `Dispatch` puo' pilotare qualunque server COM, limite 11) |
| `tts.py:42, :43, :45, :47, :48, :52` | `pythoncom, pythoncom.CoInitialize, pythoncom.CoUninitialize, win32com.client, win32com....` | `_speak_sync` | chiamata/import | coperta: E (`tts.py:47`, SAPI locale: voce dagli altoparlanti; `Dispatch` puo' pilotare qualunque server COM, limite 11) |
| `vault_key.py:115, :136, :160` | `ctypes.WinDLL, ctypes.WinDLL().LocalFree` | `dpapi` | chiamata | solo locale: DPAPI: protegge la chiave del vault in locale |
| `weave_bridge.py:261` | `ryzhuk_os.bridge_process.run_program` | `WeaveBridge.run.call` | indiretta | coperta: E (`bridge_process.run_program`) |
| `weave_bridge.py:288` | `ryzhuk_os.bridge_process.program_version` | `WeaveBridge._version_problem` | indiretta | coperta: E (`bridge_process.run_program`) |
| `weave_live_verify.py:15` | `subprocess` | `<modulo>` | import | coperta: E (`weave_live_verify.py:62`, `subprocess_runner`: gate di verifica del Workspace, programma locale, `shell=False`) |
| `weave_live_verify.py:62` | `subprocess.run` | `subprocess_runner` | chiamata | coperta: E (`weave_live_verify.py:62`, `subprocess_runner`: gate di verifica del Workspace, programma locale, `shell=False`) |
