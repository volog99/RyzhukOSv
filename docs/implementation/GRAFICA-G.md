# Nuova grafica di Ryzhuk OS e del pannello Ryzhuk Assistant — blocco G

Versione 1 · 2026-09-29 · sessione G · incarichi `T-100…T-107` · step 460–467 · approvata dal proprietario il 2026-09-28.

## 1. Fonti

- Tavole approvate (sorgente HTML, da leggere per misure, testi e struttura): `/home/claude/grafica-tavole/*.dc.html` nella copia cloud; artefatto «Ryzhuk OS — Grafica applicazione» (https://claude.ai/artifact/WeRSEd6t39ffoDuzoA96JT).
  Le tavole usano sintassi di prototipo (`{{…}}`, `<sc-for>`, `<dc-import>`): **non si copiano**, si traducono nel codice della SPA esistente.
- Design system Ryzhuk AI (token, font, regole): colori già presenti come variabili in `index.html`; font **Space Grotesk** (titoli), **Manrope** (testo), **JetBrains Mono** (dati). Mai Inter, Roboto, Arial.
- Requisiti: `RFC-023` (modello attivo in testata, stati UI, azioni pericolose marcate, pannello errori, Local Workspace Panel), `RFC-008` D11 (17 schede, 9 stati), `RFC-011` (modelli locali), `06_RYZHUK_OS_OPERATING_GUIDE`.
- Decisione del proprietario (2026-09-28): vista essenziale della barra laterale **approvata** come commutatore aggiuntivo (ADR-140).

## 2. Regole non negoziabili (ogni incarico)

1. `ryzhuk_os/web/index.html` resta con fine riga **CRLF** su tutto il file (`TestShellCrlf`). Scrivere con Python in modalità binaria o `newline=''`, mai con strumenti che convertono.
2. **Nessuna funzione esistente sparisce.** Se una tavola non la mostra, resta raggiungibile (vista Completa, schede della testata, Ctrl K, pannello). Gli id usati da test e JS restano: `menu, menuVoci, cmdBtn, spesaTop, permBtn, permConta, alertBtn, frenoBtn, fasciaFreno, fasciaFrenoBtn, pagina, testata, paginaCorpo, app, side, thread, pane, paginaPropria, paginaOspitata, coda, codaConti, codaLista, codaNuovo, codaPulisci, codaRiduci, stato, statoHost, statoSse, statoAgenti, statoMissioni, statoEsec, totals, expertToggle, avvisi, modal, sheet, cmdwin, cmdQ, cmdRis, nuovoBtn, menuVersione`. Testi verificati dai test: «Freno» / «Togli il freno».
3. **Solo dati reali.** Nell'interfaccia vera non esistono numeri dimostrativi: ogni valore viene da un'API; se l'API non risponde o è vuota si mostra lo stato previsto (`loading, empty, error, no-permission, offline, connected, saving, saved, rollback available`) con una frase che dice cosa fare.
4. **Il controllo esiste solo se la funzione esiste.** Un comando appare se il backend lo espone (feature detection sulla risposta dell'API); niente bottoni morti. Una funzione prevista ma non ancora costruita non si disegna.
5. **Azioni pericolose** (commit, merge, deploy, permessi, cancellazione memoria, broker privilegiato, freno, arresto di emergenza): stesso stile (classe `.pericolosa` o `.danger`) e sempre conferma.
6. Accessibilità: `<button>`/`<a href>` veri, `aria-label` sui bottoni a sola icona, `aria-current="page"` sulla voce attiva, anello di focus `--focus`, il colore non porta mai da solo uno stato (simbolo + parola). Niente emoji nell'interfaccia (sostituire con SVG a tratto).
7. Testi dell'interfaccia in italiano; identificatori nel codice secondo la convenzione già in uso nel file.
8. Nessun refactoring fuori dalle parti toccate. Nessuna dipendenza nuova lato browser (niente build).
9. Test: durante il lavoro solo quelli mirati (`python -m unittest tests.test_ryzhuk_os`, la classe del browser pertinente in `tests.test_guscio_browser`, i test nuovi); gate completo una volta a fine blocco (`python -m scripts.quality_gate`).

## 3. Token e componenti (T-100 li crea, gli altri li usano)

Variabili CSS (nomi esistenti mantenuti, valori dal design system; aggiungere): `--border-control:#66738A` (bordo di ogni controllo, ≥3:1), `--focus:#3FE0FF`, `--div-*` non servono. `--display` e `--label` = Space Grotesk, `--body` = Manrope, `--mono` = JetBrains Mono.

Classi base (restano i nomi esistenti, cambia l'aspetto):

| Classe | Aspetto |
|---|---|
| `.primary` | gradiente di marca `#00E5FF → #FFFFFF → #FF9226`, testo `#03060B`, uno per schermata |
| `.ghost` | secondario: bordo `--border-control`, testo `--ink`; hover bordo `--cyan-soft` |
| `.quiet` (nuova) | discreto: solo testo `--ink-2` |
| `.danger` | errore/arresto: bordo e testo `--ko` |
| `.pericolosa` (nuova) | azione pericolosa: bordo `--orange`, fondo arancio 10%, testo `--orange`, prefisso «⚠» |
| `.badge` + `.b-ok .b-warn .b-err .b-info .b-neutro .b-peric` (nuove) | pillola mono 11px, fondo 8% e bordo 35% del colore, simbolo + parola |
| `.card` | `--card`, bordo `--line-soft`, raggio 16 |
| `.seg` (nuova) | controllo a segmenti; `.on` = `--surface-3` + anello ciano |
| `.campo-percorso` (nuova, T-103) | vedi §5 |

Misure: raggio controlli 10, card 16, modali 20; altezza controlli 40 (44 per l'azione primaria); spaziature a base 4.

## 4. Guscio (T-100)

Riferimento: `Sidebar.dc.html`, `Topbar.dc.html`, `Main.dc.html`.

- **Barra laterale 248 px**: logo `/vendor/brand/ryzhukos-logo-scuro.svg` (150×51) che porta a Plancia; commutatore «Essenziale | Completa» (ricordato in `localStorage` chiave `hub.menu.vista`, letture e scritture in try/catch, predefinito Essenziale).
  - *Essenziale*: 7 voci — Plancia (`plancia/oggi`), Uffici (`org/uffici`), Automazioni (`auto/missioni`), Modelli (`org/modellilocali`), Governor (`org/governor`), Ryzhuk Assistant (`assistente/pannello`, solo se la sezione è nel registro per il ruolo), Impostazioni (`impost/generale`); voce attiva se la pagina corrente è in quell'area; sotto, la riga «Le altre N pagine: Ctrl K oppure la vista Completa».
  - *Completa*: le sezioni di `/api/surfaces` (sorgente unica, come oggi) apribili, con le loro pagine; si apre da sola la sezione corrente.
  - In fondo: stato di Ryzhuk OS (connessione SSE esistente) e di Ryzhuk Assistant (`/api/assistant/v1/status`: raggiungibile / offline), `#spesaTop` (spesa oggi / tetto), `#nuovoBtn` e `#menuVersione`.
- **Testata 64 px**: posizione «Sezione › Pagina», `#cmdBtn` (Ctrl K), **chip del modello attivo** (T-102 fornisce `GET /api/models/active`; se non risponde il chip mostra «modello: n/d» e non inventa), `#permBtn` (SVG scudo al posto dell'emoji, con `#permConta`), `#alertBtn` con conteggio e voce «Apri il pannello errori», `#frenoBtn`.
- La testata di pagina `#testata` resta (titolo e schede delle pagine della sezione), ristilizzata.
- `#coda` e `#stato` restano funzionanti; T-101 sposta la coda nella scheda «Task» dello spazio di lavoro.

## 5. Campo percorso (T-102 backend, T-103 interfaccia)

Riferimento: `CampoPercorso.dc.html`, `Percorso.dc.html`.

- Ogni campo che chiede un percorso: etichetta, campo scrivibile/incollabile, bottone «Sfoglia…» (o «Sfoglia file…»), riga di stato sotto (`✓ esiste · scrivibile · git <ramo>` / `○ non esiste ancora` / `⚠ fuori dalle cartelle autorizzate` / `✕ motivo`), aggiornata dal backend con debounce.
- Selettore: modale con posizioni (progetti autorizzati, Desktop, Documenti, Download, recenti), briciole cliccabili, cartella superiore, elenco cartelle (file solo se richiesti, con filtro estensioni), «Mostra nascoste», «Nuova cartella» (solo se il backend lo consente), campo percorso modificabile, verifica, «Usa questa cartella».
- API (contratto `rz.api.fs_browser` 1.0, registrato in `.cline/memory/contract-registry.md`): `GET /api/fs/places`, `GET /api/fs/list?path=&files=0|1&hidden=0|1&ext=.gguf,.json`, `GET /api/fs/check?path=&kind=dir|file`, `POST /api/fs/mkdir {path}`. Solo proprietario; sola lettura salvo `mkdir`; percorsi normalizzati e risolti; errori leggibili; nessun contenuto di file restituito.

## 6. Pagine e tavole

| Tavola | Pagina (`PAGINE`) | Incarico |
|---|---|---|
| `Main.dc.html` | `plancia/oggi` | T-104 |
| `Workspace.dc.html` | pannello agganciato (non una pagina) | T-101 |
| `Errori.dc.html` | `plancia/errori` (superficie nuova in `surfaces.py`) | T-101 |
| `Percorso.dc.html`, `CampoPercorso.dc.html` | modale + `impost/generale` | T-103 |
| `Missione.dc.html` | `auto/missioni` (creazione missione) | T-105 |
| `Flussi.dc.html` | `auto/flussi` | T-105 |
| `ModelliLocali.dc.html` | `org/modellilocali` | T-105 |
| `Assistant.dc.html`, `AssistantBar.dc.html`, `AssistantRail.dc.html` | `assistente/pannello` (panoramica, colonna schede, barra controlli) | T-106 |
| `Memoria.dc.html` | scheda Memory + Neural Core | T-106 |
| `AssistantDev.dc.html` | scheda Developer | T-106 |
| `Ricerca.dc.html` | **non si costruisce qui**: è la vista «Ricerca» di RFC-025 (`T-095`, sessione U), da fare su questa tavola quando esiste il backend | — |

Le pagine non disegnate in una tavola ricevono solo i nuovi componenti (token, bottoni, card, badge, campi): nessuna riprogettazione.

## 7. Incarichi

Numerazione **locale a questo documento**: `T-100…T-107` qui non sono gli incarichi omonimi di `10_NEXT_TASKS_FOR_CLINE.md` del repository del sito (là sono Founder Program e RFC-027). Nei documenti canonici il blocco G è lo Step 465 (ADR-140) e chiude `T-073` e `T-077` (Step 421, 425); residui negli Step 466–468.

| Id | Contenuto | Accettazione osservabile |
|---|---|---|
| T-100 | token, font, componenti §3, guscio §4 | 51 pagine raggiungibili da Essenziale+Ctrl K e da Completa; test del guscio verdi; nessuna emoji nel guscio |
| T-101 | spazio di lavoro agganciato (Terminale su `terminal_sessions`, File su `/api/files/tree` con cartella attiva = `cartella_progetto`, Output, Log, Task = coda) persistente tra le pagine, riducibile; pagina errori su T-102 | cambio pagina senza perdere la sessione; errori con causa/impatto/cosa fare/log/copia |
| T-102 | backend: `/api/fs/*`, `/api/health` (componenti di Ryzhuk OS con `health.summarize`), `/api/errors` (avvisi gravi + componenti non sani + errori dei flussi), `/api/models/active` | test unitari e di rotta; contratti nel registro |
| T-103 | campo percorso + selettore; «Sfoglia…» su **tutti** i campi percorso (agente shell `fShellCwd`, connettori MCP, argomenti di configurazione, cartella del progetto, spazio di lavoro, missione, nodo dei flussi, modelli locali) | ogni campo percorso ha il bottone e la verifica |
| T-104 | Plancia su `Main.dc.html` con dati reali | nessun numero non proveniente da API |
| T-105 | Missione, Flussi, Modelli locali sulle tavole | funzioni esistenti intatte, test verdi |
| T-106 | pannello Assistant: colonna schede raggruppate, barra controlli, Panoramica, Memory (grafo + scheda del ricordo + coda del Curator su `/api/memory/*`), Developer | 17 schede raggiungibili; 9 stati; azioni con conferma |
| T-107 | verifica: ogni superficie aperta a 1366×768 e 1920×1080 senza controlli tagliati o sovrapposti (test e2e permanente, T-073 parte grafica), gate Linux e Windows, porta sul PC | resoconto con righe finali dei gate |

## 8. Stato del blocco (2026-09-29)

| Incarico | Stato | Commit |
|---|---|---|
| T-100 guscio (token, font, barra Essenziale/Completa, testata con modello attivo) | verificato nel cloud | `ede52b5`, `e9f36cd` |
| T-101 spazio di lavoro agganciato + pagina `plancia/errori` | verificato nel cloud | `575e480`, `cbe3249` |
| T-101b terminale agganciato alle sessioni persistenti (`/terminal?session=`) | verificato nel cloud; ConPTY da provare sul PC | `5bc650f`, `1b52e2c` |
| T-102 `/api/fs/*`, `/api/health`, `/api/errors`, `/api/models/active` | verificato nel cloud | `e605c31` |
| T-103 campo percorso e selettore su tutti i campi percorso | verificato nel cloud | `e6deb02`, `95bf527` |
| T-104 Plancia con soli dati reali | verificato nel cloud | `c285b21` |
| T-105 Missione, Flussi, Modelli locali; difetto CodeMirror `.md` | verificato nel cloud | `bc9655c` |
| T-105b retry/timeout/budget eseguiti, preset `GET /api/workflows/presets` | verificato nel cloud | `e09303e`, `6a12b22` |
| T-106a/b/c pannello Assistant: 17 schede raggruppate, barra modalità (contratto `AutonomyMode`), Panoramica, Memoria (grafo, scheda, coda Curator), Neural Core, Approvazioni, Permessi, Snapshot, Strumenti/MCP, Registro modelli | verificato nel cloud (rotte mockate sul contratto) | `9484c6a`, `87550bd`, `3014e1d`, `5056502` |
| T-107a cause dei test instabili del browser (B25/B26/B1_ter) + test di raggiungibilità 52 pagine × 2 risoluzioni × spazio aperto/ridotto | verificato nel cloud | `277270e`, `c06ab0b` |

Non costruito di proposito (nessun backend): scheda «Ricerca» (RFC-025, `T-095`), riquadro VRAM della Plancia (manca una rotta GET dell'uso), presenza work/focus/silent/private (non nel contratto `ConfigPatch`), schede Assistant Osservabilità, Qualità, Skill, Agenti, Voce, Audit, Accesso Ryzhuk OS (restano «in arrivo» con stato vuoto onesto), `repository_id` delle missioni dell'assistente (lavoro di T-061, sessione U), campi della memoria non esposti da `/api/memory/search`.

## 9. Step 466 — stati UI delle pagine non ridisegnate

Le 7 pagine su tavola (§6: `plancia/oggi`, `plancia/errori`, `impost/generale`, `auto/missioni`, `auto/flussi`, `org/modellilocali`, `assistente/pannello`) hanno i propri test di stato. Le altre 45 sono in `STATI_466` (`tests/test_guscio_browser.py`): per ogni pagina e stato una prova nel browser (`T`, rotta simulata con Playwright: caricamento = risposta trattenuta, vuoto = stessa risposta con liste vuote e contatori a zero, errore = 500, offline = richiesta interrotta, permesso = 403 «token mancante o errato») oppure una nota «stato non pertinente» (`N1…`). Ogni prova controlla: nessun errore JS, testo leggibile, motivo mostrato (nella pagina o nell'avviso non bloccante `#avvisi`; per l'offline mai un dialog nativo, con rate-limit di 30 s), nessun controllo tagliato o coperto (stesso controllo di T107). `test_S466_le_45_pagine_…` fallisce se una pagina o uno stato manca. `controllo/bundle` ha in piu' la prova dello stato dichiarato dal suo codice «Nessun permesso» (esportazione rifiutata con 403).

| Pagina | carica | vuoto | errore | offline | permesso |
|---|---|---|---|---|---|
| `conv/chat` | N1 | T | N1 | N1 | N1 |
| `conv/cerca` | N1 | T | N1 | N1 | N1 |
| `squadra/agenti` | N1 | T | N1 | N1 | N1 |
| `squadra/stanze` | N1 | T | N1 | N1 | N1 |
| `squadra/modelli` | T | T | T | T | T |
| `squadra/connettori` | N2 | T | T | T | T |
| `auto/orari` | N2 | T | T | T | T |
| `auto/prompt` | N2 | T | T | T | T |
| `progetto/file` | N2 | T | T | T | T |
| `progetto/terminale` | N1 | N3 | N1 | N1 | N1 |
| `progetto/codice` | N1 | T | N1 | N1 | N1 |
| `progetto/conoscenza` | N2 | T | T | T | T |
| `progetto/proposte` | N2 | T | T | T | T |
| `progetto/materiale` | N2 | T | T | T | T |
| `qualita/valutazione` | N2 | T | T | T | T |
| `qualita/confronto` | N1 | N4 | N1 | N1 | N1 |
| `qualita/arena` | N2 | T | T | T | T |
| `qualita/tracce` | N2 | T | T | T | T |
| `qualita/osservabilita` | T | T | T | T | T |
| `controllo/permessi` | N2 | T | T | T | T |
| `controllo/limiti` | N2 | T | T | T | T |
| `controllo/costi` | T | T | T | T | T |
| `controllo/registro` | N2 | T | T | T | T |
| `controllo/firmato` | N2 | T | T | T | T |
| `controllo/bundle` | N2 | T | T | T | T |
| `org/uffici` | T | T | T | T | T |
| `org/modelliai` | T | T | T | T | T |
| `org/modellab` | T | T | T | T | T |
| `org/governor` | T | T | T | T | T |
| `org/durabile` | T | T | T | T | T |
| `org/grafo` | T | T | T | T | T |
| `org/centro` | T | T | T | T | T |
| `org/calcolo` | T | T | T | T | T |
| `org/projectbrain` | T | T | T | T | T |
| `org/agency` | T | T | T | T | T |
| `org/strumenti` | T | T | T | T | T |
| `org/sicurezza` | T | T | T | T | T |
| `org/dogfooding` | T | T | T | T | T |
| `org/selfmgmt` | N2 | T | T | T | T |
| `org/cognitive` | N2 | T | T | T | T |
| `org/datacenter` | N2 | T | T | T | T |
| `impost/chiavi` | N1 | N5 | N1 | N1 | N1 |
| `impost/api` | N2 | T | T | T | T |
| `impost/utenti` | N2 | T | T | T | T |
| `impost/esporta` | N1 | N6 | N1 | N1 | N1 |

Note «stato non pertinente»:

- N1: nessuna richiesta a /api/* all'apertura: i dati vengono dallo stato gia' caricato dal guscio.
- N2: nessun testo di caricamento dichiarato: il contenitore si disegna alla risposta (il contenuto finale e' verificato negli stati errore/offline/permesso).
- N3: mostra sempre la shell: nessun elenco che possa essere vuoto.
- N4: e' il modulo di invio: la sua lista compare solo dopo aver chiesto qualcosa.
- N5: e' l'elenco fisso dei servizi con il campo chiave: non puo' essere vuoto.
- N6: e' il modulo di esportazione: il file nasce solo dopo il clic.

Difetti reali trovati dai test e corretti in `ryzhuk_os/web/index.html` (senza togliere nulla della grafica):

- `api()`: con Ryzhuk OS non raggiungibile la richiesta lanciava e ogni pagina restava su «caricamento…» o vuota; ora restituisce un errore leggibile (`offline: true`) e avvisa al massimo una volta ogni 30 s.
- `controlPanel()` (10 pagine: proposte, materiale, valutazione, arena, tracce, permessi, limiti, registro, firmato, utenti): con `/api/panel` in errore la pagina era vuota (eccezione JS); ora mostra «Non riesco a leggere il pannello» con il motivo.
- `renderDataCenter()`: con errore mostrava «undefined eventi» e «manomissione!»; ora mostra il motivo.
