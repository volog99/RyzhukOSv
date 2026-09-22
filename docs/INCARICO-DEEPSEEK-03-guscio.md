# [TASK DEEPSEEK: agenthub.struttura.guscio]

## 0. IDENTIFICATIVO E STATO DI PARTENZA

* **Incarico**: 03 — nuova struttura, blocco 1 di 3: il guscio.
* **Base**: cartella `AgentHub` al 21/09/2026, versione **1.13.1**
  (`pyproject.toml`), 563 test verdi e 1 saltato. `agenthub/web/index.html`
  letto dall'architetto su quella base: 3568 righe, fine riga **CRLF**.
* **Riferimento visivo**: prototipo «RyzhukOS — Nuova struttura» approvato
  dall'utente il 21/09/2026, stile **Neon**. Le misure, i colori e le
  animazioni che servono sono riportati qui: il prototipo non va copiato, e
  non serve aprirlo.
* **Blocchi successivi** (NON in questo incarico):
  * 04 — le pagine di Squadra e Automazioni disegnate per esteso;
  * 05 — Progetto, Qualità, Controllo e Impostazioni disegnate per esteso.

## 1. SCOPO

Sostituire la griglia di 19 pulsanti, il pannello a schede e le 25 finestre
sovrapposte con un guscio unico: barra in alto, menu a 8 sezioni, area
pagina, coda dei compiti in basso, barra di stato e ricerca dei comandi.
Ogni funzione esistente deve restare raggiungibile e funzionare come oggi:
in questo blocco le finestre attuali vengono **ospitate come pagine**, non
riscritte.

## 2. MAPPA DI RIFERIMENTO FILE

* **Target Edit** (confermati)
  * `agenthub/web/index.html` — tutto il lavoro di interfaccia.
    **Conservare CRLF** e non riformattare il file: il diff deve contenere
    solo le righe cambiate.
  * `agenthub/server.py` — `snapshot()`: aggiungere
    `"version": agenthub.__version__` (una riga e il relativo import).
  * `tests/test_agenthub.py` — nuove classi, vedi §7.
  * `CHANGELOG.md` — voce `1.14.0`.
  * `pyproject.toml`, `agenthub/__init__.py` — versione `1.14.0` in tutti e due.
* **Da leggere prima** (non modificare)
  * `agenthub/server.py`:
    * `GET /api/panel` → `paused`, `spentToday`, `waiting`, impostazioni con
      `tetto_giorno`;
    * `POST /api/settings` → `{key: "pausa", value}` è il freno;
    * `POST /api/approvals/{id}`;
    * `POST /api/jobs/{id}/stop`;
    * `POST /api/missions/{id}/stop` e `/resume`;
    * `GET /api/alerts`, `POST /api/alerts/clear`.
  * `agenthub/permissions.py` — `SETTINGS`: nessuna impostazione nuova in
    questo blocco.
* **Da NON toccare**: il blocco della schermata di avvio (`#avvio`, lo script
  subito dopo `<body>` e il suo CSS) e tutti i file Python tranne quello
  indicato.

## 3. CONTRATTI DI INTERFACCIA E FLUSSO DATI

### 3.1 La struttura è un dato, in un posto solo

```js
/** Le 8 sezioni e le loro pagine. Nessun altro punto del codice elenca pagine. */
const SEZIONI = [
  { id: 'plancia',   nome: 'Plancia',       descr: 'Tutto quello che chiede attenzione adesso.',
    pagine: [['oggi', 'Oggi']] },
  { id: 'conv',      nome: 'Conversazioni', descr: 'Agenti, stanze e missioni, con la chat al centro.',
    pagine: [['chat', 'Chat'], ['cerca', 'Cerca']] },
  { id: 'squadra',   nome: 'Squadra',       descr: 'Chi lavora per te e con quali strumenti.',
    pagine: [['agenti', 'Agenti'], ['stanze', 'Stanze'], ['modelli', 'Modelli'], ['connettori', 'Connettori']] },
  { id: 'auto',      nome: 'Automazioni',   descr: 'Lavoro che parte da solo.',
    pagine: [['missioni', 'Missioni'], ['flussi', 'Flussi'], ['orari', 'Orari'], ['prompt', 'Prompt']] },
  { id: 'progetto',  nome: 'Progetto',      descr: 'I file, il terminale e ciò che gli agenti sanno.',
    pagine: [['file', 'File'], ['terminale', 'Terminale'], ['codice', 'Cerca nel codice'],
             ['conoscenza', 'Conoscenza'], ['proposte', 'Proposte di modifica'], ['materiale', 'Materiale']] },
  { id: 'qualita',   nome: 'Qualità',       descr: 'Chi lavora meglio: prove, confronti, classifica, tracce.',
    pagine: [['valutazione', 'Valutazione'], ['confronto', 'Confronto'], ['arena', 'Arena e metrica'],
             ['tracce', 'Tracce'], ['osservabilita', 'Osservabilità']] },
  { id: 'controllo', nome: 'Controllo',     descr: 'Freno, permessi, limiti di spesa e registri.',
    pagine: [['permessi', 'Permessi'], ['limiti', 'Limiti'], ['costi', 'Costi'],
             ['registro', 'Registro'], ['firmato', 'Registro firmato']] },
  { id: 'impost',    nome: 'Impostazioni',  descr: 'Il programma: aspetto, chiavi, utenti, esportazioni.',
    pagine: [['generale', 'Generale'], ['chiavi', 'Chiavi dei servizi'], ['api', 'Chiavi API'],
             ['utenti', 'Utenti'], ['esporta', 'Esporta']] },
];
```

La pagina `impost/utenti` compare solo se `/api/panel` dice
`me.role === 'admin'`, come la scheda di oggi.

### 3.2 Come si monta una pagina

```js
/** Tipo di ogni voce: 'app' (la vista a tre colonne di oggi),
 *  'propria' (render nuovo di questo blocco) o 'ospitata' (una funzione
 *  *Panel() di oggi che scrive con openModal). */
const PAGINE = {
  'plancia/oggi':        { tipo: 'propria',  render: renderPlancia },
  'conv/chat':           { tipo: 'app' },
  'conv/cerca':          { tipo: 'ospitata', apri: () => cercaPanel() },
  'squadra/agenti':      { tipo: 'propria',  render: renderElencoAgenti },
  'squadra/stanze':      { tipo: 'propria',  render: renderElencoStanze },
  'squadra/modelli':     { tipo: 'ospitata', apri: () => modelsPanel() },
  'squadra/connettori':  { tipo: 'ospitata', apri: () => serversPanel() },
  'auto/missioni':       { tipo: 'propria',  render: renderElencoMissioni },
  'auto/flussi':         { tipo: 'ospitata', apri: () => workflowsPanel() },
  'auto/orari':          { tipo: 'ospitata', apri: () => orariPanel() },
  'auto/prompt':         { tipo: 'ospitata', apri: () => promptPanel() },
  'progetto/file':       { tipo: 'ospitata', apri: () => filesPanel(false) },
  'progetto/terminale':  { tipo: 'ospitata', apri: () => terminalPanel() },
  'progetto/codice':     { tipo: 'ospitata', apri: () => codeSearchPanel() },
  'progetto/conoscenza': { tipo: 'ospitata', apri: () => knowledgePanel() },
  'progetto/proposte':   { tipo: 'ospitata', apri: () => schedaPannello('codice') },
  'progetto/materiale':  { tipo: 'ospitata', apri: () => schedaPannello('materiale') },
  'qualita/valutazione': { tipo: 'ospitata', apri: () => schedaPannello('valutazione') },
  'qualita/confronto':   { tipo: 'ospitata', apri: () => comparePanel() },
  'qualita/arena':       { tipo: 'ospitata', apri: () => schedaPannello('metrica') },
  'qualita/tracce':      { tipo: 'ospitata', apri: () => schedaPannello('tracce') },
  'qualita/osservabilita': { tipo: 'ospitata', apri: () => observabilityPanel() },
  'controllo/permessi':  { tipo: 'ospitata', apri: () => schedaPannello('agenti'), comune: true },
  'controllo/limiti':    { tipo: 'ospitata', apri: () => schedaPannello('limiti') },
  'controllo/costi':     { tipo: 'ospitata', apri: () => costsPanel() },
  'controllo/registro':  { tipo: 'ospitata', apri: () => schedaPannello('registro') },
  'controllo/firmato':   { tipo: 'ospitata', apri: () => schedaPannello('firmato') },
  'impost/generale':     { tipo: 'ospitata', apri: () => schedaPannello('generale') },
  'impost/chiavi':       { tipo: 'ospitata', apri: () => keyForm() },
  'impost/api':          { tipo: 'ospitata', apri: () => apiKeysPanel() },
  'impost/utenti':       { tipo: 'ospitata', apri: () => schedaPannello('utenti') },
  'impost/esporta':      { tipo: 'ospitata', apri: () => exportPanel() },
};

/** panelTab = scheda; poi controlPanel(false). */
function schedaPannello(scheda) {}

/**
 * Porta l'interfaccia alla pagina chiesta.
 * Pre: `sezione/pagina` è una chiave di PAGINE; se non lo è (anche un hash
 *      scritto a mano), va alla prima pagina della sezione, altrimenti a
 *      'plancia/oggi'.
 * Post:
 *  - location.hash = '#/sezione/pagina' (con history.pushState, non replace,
 *    se opzioni.storia !== false);
 *  - localStorage 'hub.nav' aggiornato (in try/catch);
 *  - voce di menu e scheda attive;
 *  - titolo e descrizione in testata;
 *  - terminale chiuso se si esce da progetto/terminale (disposeTerminal);
 *  - confrontoAperto = null;
 *  - pagina montata.
 */
function vai(sezione, pagina, opzioni = {}) {}

/** Vero quando #sheet è ospitato nell'area pagina invece che nella finestra. */
function modoPagina() {}

/** Torna alla pagina precedente dello storico interno; se non ce n'è, 'conv/chat'. */
function indietro() {}
```

Regole di montaggio:

* **`app`**: la `div.app` di oggi (le tre colonne `#side`, chat e `#pane`,
  con TUTTI gli id attuali) vive dentro l'area pagina e si mostra solo su
  `conv/chat`. Non si ricrea: si nasconde e si mostra.
* **`ospitata`**: l'elemento `#sheet` viene **spostato** (appendChild) dentro
  l'area pagina, riceve la classe `in-pagina`, e poi si chiama `apri()`.
  Ogni `openModal(html)` fatto mentre una pagina ospitata è montata scrive in
  quel `#sheet` senza mostrare `#modal`. Così i gestori `$('...')` e
  `$('sheet').querySelectorAll(...)` di oggi funzionano senza cambiare le
  funzioni *Panel().
* **`propria`**: il render scrive in un contenitore suo (`#paginaPropria`).
  Per i moduli che apre (`agentForm`, `roomForm`, `missionForm`) si passa
  alla modalità ospitata.
* **`openModal` / `closeModal`**:
  * `openModal(html)`: comportamento di oggi quando `!modoPagina()`.
  * `closeModal()` in modo pagina: `disposeTerminal()` se serve,
    `confrontoAperto = null`, poi `indietro()`. Fuori dal modo pagina fa
    quello che fa oggi.
  * Una funzione che oggi fa `closeModal(); select(kind, id)` (per esempio
    dopo aver creato un agente) deve finire su `conv/chat` con quella
    conversazione selezionata: `select()` in modo pagina chiama prima
    `vai('conv', 'chat')`.
* **`controlPanel` ospitato**:
  * la sua barra delle 11 schede non si mostra: dare alla riga delle schede
    la classe `pannelloSchede` e nasconderla con
    `#sheet.in-pagina .pannelloSchede{display:none}`;
  * il blocco freno + «Aspettano il tuo permesso» (classe `pannelloComune`)
    si mostra solo nelle pagine con `comune: true`;
  * l'aggiornamento su evento SSE `panel` / `approvalNeeded` / `approvalDone` /
    `proposal` oggi controlla
    `$('sheet').innerHTML.includes('Pannello di controllo')` con la finestra
    visibile. Deve funzionare anche in modo pagina: ridisegna se la pagina
    montata usa `schedaPannello`.
* I pulsanti «chiudi» e «indietro» dentro le pagine ospitate restano e
  chiamano `closeModal()` / la funzione di oggi: con le regole sopra portano
  alla pagina precedente.

### 3.3 Barra in alto (altezza 56 px)

Da sinistra a destra:

1. **Marchio**: SVG in linea del cubo (vedi §3.8), la parola «RYZHUK» in
   `--ink-2` e, dopo un divisore da 1 px, «OS» col gradiente `--neon-short`.
   Il `<title>` della pagina diventa `RyzhukOS`.
2. **Ricerca**: un `<button>` largo 480 px con il segno `>` in `--cyan-soft`,
   il testo «Cerca o fai qualcosa…» e i tasti `Ctrl` `K` disegnati come
   tasti. Apre la ricerca (§3.6).
3. **Spesa**:
   * `$<spentToday>` / `$<tetto_giorno>` e una barretta di riempimento col
     gradiente;
   * con tetto 0 si mostra solo la spesa;
   * dati da `/api/panel`, riletti a ogni evento SSE `panel` e ogni 60 s.
4. **Permessi**: pulsante scudo con un contatore ambra = `waiting.length`.
   Porta a `controllo/permessi`.
5. **Avvisi**: pulsante campanella; apre un riquadro sotto la barra con
   `GET /api/alerts` (i più recenti in alto) e «svuota»
   (`POST /api/alerts/clear`). Il contenitore dei toast `#avvisi` resta com'è.
6. **Freno**:
   * pulsante «Freno»; quando è tirato diventa rosso pieno «Togli il freno»;
   * `POST /api/settings {key:'pausa', value:!paused}` (la stessa chiamata di
     `#brakeBtn` oggi);
   * col freno tirato, sotto la barra compare una fascia rossa alta 40 px:
     «Freno tirato: nessun agente parte e nessuna missione fa altre mosse. Il
     lavoro fatto resta.» con il pulsante «Togli il freno».
7. **SSO**: `#ssoBtn` si sposta qui con la stessa logica di visibilità di oggi.

### 3.4 Menu a sinistra (larghezza 244 px)

* In alto l'etichetta «esplora».
* Poi 8 pulsanti, uno per sezione. Ognuno ha:
  * icona SVG a tratto, 18 px;
  * indice `01`…`08` in carattere fisso;
  * nome della sezione.
* La voce attiva ha fondo `--surface-2`, testo `--cyan-soft` e una barra
  ciano di 2 px a sinistra.
* Contatori a destra della voce:
  * Plancia → permessi in attesa, in ambra, se > 0;
  * Conversazioni → pallino vivo se c'è un lavoro in corso;
  * Squadra → numero di agenti;
  * Automazioni → «N attive» se ci sono missioni in corso.
* In fondo il pulsante **«Nuovo»** (bordo col gradiente) apre un menu con:

  | Voce | Azione |
  |---|---|
  | Agente | `agentForm` |
  | Stanza | `roomForm` |
  | Missione | `missionForm` |
  | Flusso di lavoro | `vai('auto','flussi')` poi `wfEdit(null)` |
  | Agente su orario | `vai('auto','orari')` |
  | Prompt riusabile | `vai('auto','prompt')` |
  | Confronto | `vai('qualita','confronto')` |

* Sotto il menu, la versione dallo snapshot (`RyzhukOS 1.14.0 · locale`).
* La griglia di 19 pulsanti, il pulsante `#openPanel` e il titolo
  «AgentHub» spariscono. **Tutte** le righe `$('<id>').onclick = …` che
  puntano a elementi tolti vanno rimosse o spostate: all'avvio nessun errore
  in console.

### 3.5 Testata della pagina

* Riga in carattere fisso, 12 px, `--muted`: `~/ryzhukos/<sezione>/<pagina>`,
  con la sezione in `--cyan-soft`.
* Titolo: font **Unbounded** 600, 28 px, con il riflesso (§3.8).
* Sotto il titolo, la barra al neon animata.
* Poi la descrizione della sezione, preceduta da un `#` viola (`#C084FC`).
* Schede delle pagine della sezione (solo se sono più di una), con lo stile
  a linguetta: la scheda attiva ha il bordo superiore ciano.
* Sfondo della testata: due luci che si muovono piano (§3.8).

### 3.6 Ricerca dei comandi

* **Apertura**: pulsante in alto, `Ctrl+K` o `Cmd+K` (listener su
  `document`, non attivo mentre c'è la schermata di avvio). `Esc` chiude.
  Nel campo: frecce su e giù per scegliere, `Invio` per eseguire.
* **Contenuto**: elenco `COMANDI = [{ etichetta, descrizione, dove, azione }]`
  costruito da:
  1. una voce per ogni chiave di `PAGINE` (etichetta = nome della pagina,
     dove = «Sezione › Pagina»);
  2. le voci di «Nuovo»;
  3. queste azioni:

     | Etichetta | Azione |
     |---|---|
     | Tira il freno / Togli il freno | freno |
     | Svuota gli avvisi | `POST /api/alerts/clear` |
     | Espandi o riduci la coda | come `#codaRiduci` |
     | Modalità esperto | commuta `#expertToggle` |
     | Esporta conversazioni | `vai('impost','esporta')` |

  4. **i 19 pulsanti della vecchia griglia e le 11 schede del vecchio
     pannello, con il loro nome di oggi**, così chi cerca «chiavi api» o
     «tracce» trova la pagina nuova.
* **Filtro**: si filtra per tutte le parole scritte, senza distinguere
  maiuscole e minuscole, su etichetta + descrizione + dove. Si mostrano al
  massimo 60 risultati, con il conteggio.
* **Aspetto**: finestra larga 760 px con bordo a gradiente e sfondo scuro al
  72%.

### 3.7 Coda dei compiti e barra di stato

* **Coda**: `#coda` si sposta **in basso**, sopra la barra di stato, con
  gli stessi id (`codaConti`, `codaLista`, `codaNuovo`, `codaPulisci`,
  `codaRiduci`), lo stesso comportamento e lo stesso aggiornamento in tempo
  reale. Resta visibile su ogni pagina: è un requisito esplicito dell'utente.
* **Barra di stato** in fondo, alta 24 px, carattere fisso 11 px, fondo
  `--surface-1`. Contiene, nell'ordine:
  1. un segmento ciano pieno con icona «ramo» e la parola `main`;
  2. un pallino verde con `server localhost:<porta di location>`;
  3. lo stato SSE: `connesso`, oppure `riconnessione…` da `source.onerror`
     fino al prossimo `snapshot`;
  4. `N agenti · M al lavoro`;
  5. `K missione · mossa …` se ce n'è una in corso, altrimenti niente;
  6. `▶ in esecuzione` oppure `■ freno tirato`;
  7. uno spazio che spinge a destra il resto;
  8. `#totals` spostato qui con i suoi chip di oggi;
  9. l'interruttore `#expertToggle` con l'etichetta «esperto»;
  10. `state.protection` (per esempio `Fernet`);
  11. `RyzhukOS <version>`.

### 3.8 Pagine proprie di questo blocco

* **Plancia › Oggi**
  * **Riga di 4 riquadri cliccabili**:
    * Agenti: pronti su totali, più «N sta scrivendo» → `squadra/agenti`;
    * Missioni: in corso, più interrotte → `auto/missioni`;
    * Spesa di oggi con barra → `controllo/costi`;
    * Decisioni in attesa → `controllo/permessi`.
  * **«Serve la tua decisione»**: una riga per ogni `waiting`, con
    «Permetti» e «Nega» (`POST /api/approvals/{id}`). Senza richieste: una
    riga verde «Nessuna decisione in attesa».
  * **«Al lavoro adesso»**:
    * i lavori vivi (`live`), ognuno con «Ferma»
      (`POST /api/jobs/{id}/stop`);
    * le missioni in corso, ognuna con «Ferma»
      (`POST /api/missions/{id}/stop`, con conferma).
  * **«Azioni rapide»**: 5 voci — affida una missione, confronto, file del
    progetto, costi, chiavi.
  * **«Avvisi recenti»**: gli ultimi 3 da `/api/alerts`.
  * Si aggiorna sugli eventi SSE: `approvalNeeded`, `approvalDone`,
    `jobStart`, `jobEnd`, `missions`, `missionEnd`, `agents`, `panel`,
    `avviso`.
* **Squadra › Agenti**:
  * griglia di schede da `state.agents`: iniziali, nome, ruolo,
    provider/modello, stato (pronto / non pronto / spento) e costo;
  * un clic apre `conv/chat` con quell'agente selezionato, così a destra c'è
    la scheda completa di oggi;
  * pulsante «+ Nuovo agente» (`agentForm`).
* **Squadra › Stanze**: come Agenti, da `state.rooms`, con «+ Nuova stanza»
  (`roomForm`).
* **Automazioni › Missioni**:
  * elenco da `state.missions` con stato, capo e passaggi;
  * pulsante «Ferma» se la missione è in corso, «Riprendi» se è interrotta;
  * un clic apre `conv/chat` con quella missione selezionata;
  * pulsante «+ Affida una missione» (`missionForm`).

### 3.9 Stile Neon: i valori esatti

* **Font**: aggiungere alla `<link>` di Google Fonts
  `Unbounded:wght@500;600;700` e
  `Plus+Jakarta+Sans:wght@400;500;600;700;800`. Le variabili diventano:
  * `--display: 'Unbounded', sans-serif` (solo titoli);
  * `--body: 'Plus Jakarta Sans', sans-serif`;
  * `--label: 'Space Grotesk', sans-serif` (nuova, per le etichette
    maiuscole);
  * `--mono` resta com'è.
  * **Attenzione**: oggi `h1`, `h3` e `.marca h1` usano `--display`.
    Controllare che i titoli delle pagine ospitate non vadano a capo male:
    sopra i 24 px usare 600, non 800.
* **Etichette di sezione**: `--label` 600, 11 px, maiuscolo, letter-spacing
  .16em, colore `#8FE3FF`, precedute da un trattino 14×2 px col gradiente.
* **Riquadri**: raggio 6 px, bordo `--line`, sfondo
  `linear-gradient(180deg,rgba(255,255,255,.028),transparent 120px), var(--card)`
  e ombra `inset 0 1px 0 rgba(255,255,255,.04), 0 10px 28px -14px rgba(0,0,0,.7)`.
  Angoli da HUD: due `::before` / `::after` di 9×9 px con bordo 1 px
  `--cyan-soft` in alto a sinistra e in basso a destra. I riquadri
  cliccabili, al passaggio del mouse, salgono di 3 px e prendono un bagliore
  ciano.
* **Animazioni** (tutte spente con `prefers-reduced-motion: reduce`):

```css
.ttl{background:linear-gradient(100deg,var(--ink) 0%,var(--ink) 42%,var(--cyan-soft) 50%,#fff 53%,var(--ink) 62%,var(--ink) 100%);
  background-size:260% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;
  animation:shine 6s cubic-bezier(.6,0,.2,1) infinite}
@keyframes shine{0%,15%{background-position:100% 0}75%,100%{background-position:0 0}}
.ttl-bar{display:block;height:3px;border-radius:2px;background:var(--neon);background-size:200% 100%;
  animation:bar 3.6s ease-in-out infinite alternate}
@keyframes bar{from{width:36px;background-position:0 0}to{width:96px;background-position:100% 0}}
.hdr{position:relative;overflow:hidden}.hdr>*{position:relative;z-index:1}
.hdr::before{content:"";position:absolute;z-index:0;left:-20%;top:-160%;width:70%;height:420%;
  background:radial-gradient(closest-side,rgba(0,229,255,.13),transparent);
  animation:drift 14s ease-in-out infinite alternate;pointer-events:none}
.hdr::after{content:"";position:absolute;z-index:0;right:-15%;top:-120%;width:55%;height:360%;
  background:radial-gradient(closest-side,rgba(255,146,38,.08),transparent);
  animation:drift 18s ease-in-out infinite alternate-reverse;pointer-events:none}
@keyframes drift{from{transform:translateX(0)}to{transform:translateX(35%)}}
.entra>*{animation:rise .6s cubic-bezier(.2,.8,.2,1) both}
.entra>*:nth-child(2){animation-delay:.07s}.entra>*:nth-child(3){animation-delay:.14s}
.entra>*:nth-child(4){animation-delay:.21s}.entra>*:nth-child(5){animation-delay:.28s}
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
.vivo{position:relative}
.vivo::after{content:"";position:absolute;inset:0;border-radius:50%;background:inherit;
  animation:ripple 1.8s ease-out infinite}
@keyframes ripple{from{transform:scale(1);opacity:.75}to{transform:scale(3.2);opacity:0}}
```

  `.entra` va sul contenitore di ogni pagina **a ogni cambio pagina**:
  togliere e rimettere la classe, oppure ricreare il contenitore.
  `.vivo` va sui pallini dei lavori in corso: nel menu, nella Plancia, nella
  coda e nella barra di stato.

* **Marchio SVG** (28×28 px, da mettere in linea):

```html
<svg viewBox="0 0 64 64" aria-hidden="true"><defs><linearGradient id="gnTop" x1="0" y1="0" x2="1" y2="1">
<stop offset="0" stop-color="#00E5FF"/><stop offset=".5" stop-color="#FFFFFF"/><stop offset="1" stop-color="#FF9226"/></linearGradient></defs>
<path d="M32 8 53 20v24L32 56 11 44V20Z" fill="#0d1626" stroke="url(#gnTop)" stroke-width="2.6" stroke-linejoin="round"/>
<path d="M32 32 11 20M32 32l21-12M32 32v24" stroke="url(#gnTop)" stroke-width="2.6" stroke-linecap="round"/>
<circle cx="32" cy="32" r="4.6" fill="#fff"/></svg>
```

## 4. PERIMETRO

* **Dentro**: tutto il §3.
* **Fuori**:
  * ridisegnare l'interno delle finestre ospitate (i loro stili in linea
    restano);
  * le pagine disegnate per esteso dei blocchi 04 e 05;
  * gli stili Tech ed Editoriale del prototipo;
  * il tema chiaro;
  * qualunque rotta nuova del server (esclusa la riga `version` nello
    snapshot);
  * la licenza (incarico 02, in attesa).

## 5. REQUISITI

1. **Nessuna funzione tolta.** I 251 comandi della mappa del 21/09 restano
   raggiungibili: le funzioni dove sono, le aperture tramite menu, schede o
   ricerca.
2. **Nessuna finestra sopra un'altra finestra.** La finestra vera `#modal`
   resta solo per ciò che oggi apre un'altra cosa mentre si è fuori dal modo
   pagina. Nel flusso normale non deve comparire.
3. **Deep link**: aprire `http://localhost:8801/#/controllo/limiti`
   porta lì. Indietro e avanti del browser funzionano (`popstate`).
   All'avvio l'ordine è: hash → `hub.nav` → `plancia/oggi`.
4. **Nessuna rottura del tempo reale**: coda, chat, bolle in diretta,
   permessi, missioni e confronti si aggiornano come oggi, anche su pagine
   diverse da quella dove sono visibili.
5. **Accessibilità**:
   * solo `<button>` veri per le azioni;
   * `aria-label` sui pulsanti fatti solo di icona;
   * `aria-current="page"` sulla voce di menu attiva;
   * `role="tablist"` / `role="tab"` sulle schede;
   * contrasto del testo ≥ 4,5:1.
6. **Spazio**: finestra minima 1280×720 senza scorrimento orizzontale. Sotto
   i 1100 px il menu si riduce alle icone (etichette nascoste, `title` sui
   pulsanti).
7. **CRLF** in `index.html`; nessun carattere di fine riga misto.

## 6. ORDINE DI LAVORO

1. Strutture e regole di montaggio: `SEZIONI`, `PAGINE`, `vai`, `indietro`,
   `modoPagina`, `openModal` / `closeModal`.
2. Pagine ospitate e `schedaPannello`, con le condizioni SSE del pannello
   aggiornate.
3. Barra in alto, menu, testata, coda in basso, barra di stato.
4. Pagine proprie: Plancia, Agenti, Stanze, Missioni.
5. Ricerca dei comandi.
6. Stile Neon e animazioni.
7. Test, versione, CHANGELOG.

## 7. TEST E CONTROLLI RICHIESTI

Nuove classi in `tests/test_agenthub.py`, sul modello di `TestMapFixesPage`
(leggono `index.html`) e di `ServerCase` (server vero).

* **`TestShellStructure`**
  * `SEZIONI` ha 8 sezioni.
  * Ogni `'sezione/pagina'` di `SEZIONI` ha una voce in `PAGINE`, e
    viceversa (confronto estratto con regex dal sorgente).
* **`TestShellCoversOldButtons`**: per ognuno degli id della vecchia griglia
  (`newAgent`, `newRoom`, `newMission`, `newKey`, `showApiKeys`,
  `showExport`, `showServers`, `showFiles`, `showTerminal`, `showSearch`,
  `showCodeSearch`, `showCompare`, `showOrari`, `showModels`, `showCosts`,
  `showObs`, `showKnowledge`, `showFlows`, `openPanel`), la funzione che
  apriva compare in `PAGINE`, nelle voci di «Nuovo» o in `COMANDI`.
  Lo stesso per le 11 schede del pannello.
* **`TestShellNoDanglingBindings`**: nessuna riga `$('X').onclick` (e simili)
  con un id `X` che non esiste nel markup.
* **`TestShellKeepsIds`**: nel markup esistono ancora
  * `side`, `thread`, `msg`, `pane`, `chatHead`;
  * `codaConti`, `codaLista`, `codaNuovo`, `codaPulisci`, `codaRiduci`;
  * `modal`, `sheet`, `avvisi`, `totals`, `expertToggle`, `ssoBtn`,
    `stopBtn`, `sendBtn`.
* **`TestShellCrlf`**: `index.html` non contiene `\n` senza `\r` davanti.
* **`TestSnapshotVersion(ServerCase)`**: `GET /api/state` contiene `version`
  uguale a `agenthub.__version__`.
* Tutti i 563 test di oggi restano verdi. Anche `tests/test_avvio.py`:
  l'avvio non va toccato.

**Controllo manuale obbligatorio** (Chrome o Edge, 1440×900 e 1280×720):

1. Avvio: la schermata animata compare una volta, poi si arriva sulla
   Plancia.
2. Visita delle 31 pagine dal menu: nessun errore in console, nessuna
   finestra sopra un'altra.
3. Creare un agente da «Nuovo»: si finisce su Conversazioni con l'agente
   selezionato.
4. Tirare e togliere il freno dalla barra in alto: fascia rossa e barra di
   stato cambiano.
5. `Ctrl+K`, scrivere «tracce», `Invio`: si arriva su Qualità › Tracce.
6. Aggiungere un compito in coda da una pagina diversa da Conversazioni: la
   coda si aggiorna.
7. Aprire il terminale, poi cambiare pagina: il terminale si chiude senza
   errori.
8. Indietro del browser dopo tre cambi di pagina: si torna nell'ordine.

## 8. CRITERI DI ACCETTAZIONE

* Ogni punto dei §3 e §5 è verificabile a mano come descritto nel §7.
* 563 + i nuovi test verdi, `ruff` e `mypy` puliti come oggi (pre-commit).
* Diff di `index.html` limitato a righe cambiate, niente riformattazione
  globale.
* Versione `1.14.0` in `pyproject.toml` e `agenthub/__init__.py`, voce nel
  CHANGELOG che elenca cosa si è spostato e dove.

## 9. MATERIALE DA RESTITUIRE PER LA REVISIONE

1. Elenco dei file cambiati con il numero di righe aggiunte e tolte.
2. Uscita completa di `python -m pytest -q`.
3. Il blocco `SEZIONI` + `PAGINE` + `COMANDI` così come è stato scritto.
4. Due catture di schermo, Plancia e Conversazioni, a 1440×900.
5. Elenco delle righe `$('...').onclick` tolte o spostate, con la
   destinazione.
6. Ogni scostamento da questo incarico, con il motivo. Nessuno scostamento
   silenzioso.
