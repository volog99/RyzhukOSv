# [TASK DEEPSEEK: agenthub.struttura.guscio.correzioni]

## 0. IDENTIFICATIVO E STATO DI PARTENZA

* **Incarico**: 03b — correzioni al guscio (incarico 03).
* **Base revisionata**:
  * `agenthub/web/index.html` (237 935 byte, 4168 righe CRLF);
  * `server.py` 1.14.0;
  * `tests/test_agenthub.py` (327 431 byte).
* **Esito della revisione**: **non approvato**.
* **Cosa è stato verificato dall'architetto**, sul server vero con
  Chromium 1440×900 e 1280×720, visitando le 32 pagine, il freno, la
  ricerca, la coda, «Nuovo», l'indietro del browser e il terminale:
  * test automatici: **635 superati, 1 saltato**;
  * `ruff`: pulito;
  * CRLF: intatto.
* **Già corretto e da NON rifare**:
  * `SEZIONI` e `PAGINE`;
  * testata, menu, coda in basso, barra di stato;
  * `version` nello snapshot;
  * `select()` che porta su `conv/chat`;
  * classi `pannelloSchede` / `pannelloComune`;
  * nessuno scorrimento orizzontale a 1280×720.

## 1. SCOPO

Rendere vere le promesse dell'incarico 03: oggi 26 pagine su 32 sono vuote,
il freno dalla barra non si toglie e l'editor dei file non si apre. Questo
incarico corregge quei difetti e aggiunge un test nel browser, perché i test
che leggono il sorgente non li hanno visti.

## 2. MAPPA FILE

* **Target Edit**: `agenthub/web/index.html`, `tests/test_agenthub.py`,
  `CHANGELOG.md` (voce 1.14.0, sezione «Correzioni»).
* **Target Create**: `tests/test_guscio_browser.py`.
* Nessun file Python del programma cambia.

## 3. DIFETTI BLOCCANTI

Per ciascuno: posizione, conseguenza, correzione, verifica.

### B1. Le pagine ospitate sono invisibili

* **Posizione**: `montaPagina()` (≈ riga 3847) aggiunge la classe
  `in-pagina` a `#sheet`, ma **non lo sposta**: `#sheet` resta dentro
  `#modal`, che è nascosto.
* **Conseguenza**: le 26 pagine di tipo `ospitata` sono vuote. Dal
  programma non si raggiungono più:
  * Modelli, Connettori;
  * Flussi, Orari, Prompt;
  * File, Terminale, Cerca nel codice, Conoscenza, Proposte, Materiale;
  * Valutazione, Confronto, Arena, Tracce, Osservabilità;
  * Permessi, Limiti, Costi, Registro, Registro firmato;
  * Generale, Chiavi dei servizi, Chiavi API, Utenti, Esporta;
  * Cerca.

  È il contrario del requisito 1 dell'incarico 03.
* **Correzione**:
  * aggiungere nell'area pagina un contenitore `#paginaOspitata`;
  * per le pagine `ospitata`: `$('paginaOspitata').appendChild($('sheet'))`,
    poi la classe;
  * uscendo verso una pagina `app` o `propria`: `#sheet` torna dentro
    `#modal`, la classe si toglie e il contenuto si svuota;
  * `#paginaOspitata` è nascosto quando non ospita.
* **Verifica**: il test browser B-1 (§5).

### B2. Il freno nella barra non funziona e non si può togliere

* **Posizione**: `aggiornaFreno()`, `aggiornaSpesa()`, `renderPlancia()` e
  `renderMenu()` leggono `state.paused`, `state.spentToday`,
  `state.impostazioni` e `state.waiting`. **Nessuno li carica**: lo snapshot
  non li contiene, a parte `waiting`, e `/api/panel` non viene mai letto.
* **Conseguenze**:
  * il pulsante resta «Freno» anche col freno tirato;
  * la fascia rossa non compare mai;
  * il secondo clic manda di nuovo `value: true` (perché `!undefined`),
    quindi **dalla barra il freno si tira ma non si toglie più**. Con B1
    nemmeno la pagina Permessi è raggiungibile: l'utente resta bloccato;
  * la spesa segna sempre `$0.000`;
  * il contatore dei permessi non si aggiorna agli eventi.
* **Correzione**: una funzione
  `async function caricaPannello()` che legge `GET /api/panel` e scrive in
  `state`:
  * `paused`;
  * `spentToday`;
  * `waiting`;
  * `impostazioni = {tetto_giorno: …}`, preso dall'elenco delle
    impostazioni che `/api/panel` restituisce (controllarne la forma reale
    nel server).

  Poi chiama `aggiornaGuscio()`. Va chiamata:
  * all'avvio;
  * dopo ogni `snapshot` (che sostituisce `state`: i quattro campi vanno
    riapplicati);
  * sugli eventi `panel`, `approvalNeeded`, `approvalDone`;
  * ogni 60 s.

  Il pulsante freno manda `value: !state.paused` solo dopo aver letto lo
  stato vero.
* **Verifica**: test browser B-2.

### B3. Il pannello di controllo ospitato non si aggiorna in tempo reale

* **Posizione**: il gestore degli eventi `panel`, `approvalNeeded`,
  `approvalDone` e `proposal` controlla ancora
  `!$('modal').classList.contains('hidden') && …includes('Pannello di controllo')`.
* **Conseguenza**: in modo pagina Permessi, Limiti, Registro eccetera non si
  ridisegnano (era il §3.2 dell'incarico 03).
* **Correzione**: la condizione vale anche quando
  `modoPagina() && PAGINE[paginaCorrente] usa schedaPannello`. Segnare
  queste voci con `pannello: true` in `PAGINE`.
* **Verifica**: test browser B-3.

### B4. «Nuovo» e i pulsanti «+ Nuovo …» aprono una finestra sopra la pagina

* **Posizione**:
  * le voci Agente, Stanza e Missione di `NUOVO`;
  * `+ Nuovo agente`, `+ Nuova stanza`, `+ Affida una missione` nelle
    pagine proprie;
  * «affida una missione» nella Plancia.
* **Conseguenza**:
  * da una pagina `app` o `propria` il modulo compare **come finestra
    sovrapposta**: viola il requisito 2;
  * da una pagina ospitata sostituisce la pagina senza che l'indirizzo
    cambi.
* **Correzione**: un aiuto `ospita(sezione, pagina, funzione)`: fa
  `vai(sezione, pagina)`, poi sposta `#sheet` come in B1 e chiama la
  funzione. Mappatura:
  * agente → `squadra/agenti` + `agentForm`;
  * stanza → `squadra/stanze` + `roomForm`;
  * missione → `auto/missioni` + `missionForm`.

  «Chiudi» nel modulo torna alla pagina elenco (`indietro()`).
* **Verifica**: test browser B-4.

### B5. L'editor dei file non si crea (difetto precedente al guscio)

* **Posizione**: `initEditor` (≈ riga 1992) usa
  `window.CM6.EditorView.placeholder(...)`. Il bundle espone solo
  `EditorState`, `EditorView`, `basicSetup`, `keymap`, `languageFor` e
  `oneDark`.
* **Conseguenza**: `TypeError` e nessun editor.
* **Correzione**: togliere quell'estensione. Il testo d'invito, se serve,
  va in un elemento sopra l'editor quando il file è vuoto.
* **Verifica**: test browser B-5.

## 4. DA CORREGGERE (richiesto dall'incarico 03, non bloccante)

1. **Ricerca dei comandi**:
   * **ordine**: «tracce» + Invio porta a *Valutazione* invece che a
     *Tracce*. Il punteggio va prima alle corrispondenze nell'etichetta,
     poi in «dove», poi nella descrizione; a parità, conta l'ordine di
     `PAGINE`;
   * **accenti**: normalizzare togliendoli
     (`normalize('NFD').replace(/\p{M}/gu,'')`), così «osservabilita»
     trova «Osservabilità»;
   * **nomi di oggi (§3.6.4, mancanti)**: aggiungere come voci che portano
     alla pagina nuova i 19 nomi della vecchia griglia e le 11 schede del
     pannello, con il testo esatto di oggi:
     * griglia: «+ agente», «+ stanza», «+ missione», «chiavi»,
       «chiavi api», «esporta», «connettori», «file», «terminale», «cerca»,
       «cerca codice», «confronto», «orari», «modelli», «costi e consumi»,
       «osservabilita' · tracciato», «conoscenza», «flussi di lavoro»,
       «pannello»;
     * schede del pannello: «generale», «agenti», «limiti», «registro»,
       «firmato», «codice», «materiale», «valutazione», «tracce»,
       «metrica», «utenti».
   * **Verifica**: i 30 nomi, cercati uno per uno, danno come primo
     risultato la pagina giusta (test browser B-6).
2. **Plancia**:
   * le missioni usano `m.name` e `m.steps`, che non esistono. Usare
     `m.title` / `m.objective`, `m.boss` e `m.messages`;
   * manca «Avvisi recenti» (gli ultimi 3 da `/api/alerts`);
   * i riquadri e le azioni rapide sono `div` cliccabili: devono diventare
     `<button>` (requisito 5).
3. **Elenco missioni**:
   * le missioni concluse compaiono come «interrotta» con «Riprendi», che
     il server rifiuta. Lo stato giusto è: in corso (`running`),
     interrotta (`!running && closed === false`), conclusa (il resto);
     «Riprendi» compare solo sulle interrotte;
   * nessun pulsante dentro un altro pulsante: la scheda è un `<button>`
     che seleziona la missione, «Ferma» e «Riprendi» stanno accanto e non
     dentro.
4. **Elenchi agenti e stanze**:
   * le schede devono essere `<button>`;
   * le stanze mostrano gli **id** dei membri: usare `agentName(id)`.
5. **Icone**:
   * il menu usa lo stesso quadrato per le 8 sezioni. Usare queste (tratto
     1.8, 24×24, `fill="none" stroke="currentColor"`):
     * Plancia `<rect x="3" y="3" width="7" height="8" rx="2"/><rect x="14" y="3" width="7" height="5" rx="2"/><rect x="14" y="12" width="7" height="9" rx="2"/><rect x="3" y="15" width="7" height="6" rx="2"/>`
     * Conversazioni `<path d="M4 5h16v11H9l-5 4z"/>`
     * Squadra `<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.8-3.6 3.4-5.5 6.5-5.5s5.7 1.9 6.5 5.5"/><circle cx="17" cy="9" r="2.6"/><path d="M17.5 14.5c2.3.3 3.7 2 4 4.5"/>`
     * Automazioni `<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>`
     * Progetto `<path d="M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2.5h8.5A1.5 1.5 0 0 1 21 9v9.5a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 18.5z"/>`
     * Qualità `<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>`
     * Controllo `<path d="M12 3 4 6v6c0 5 3.4 8 8 9 4.6-1 8-4 8-9V6z"/><path d="m9 12 2 2 4-4"/>`
     * Impostazioni `<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>`
   * la campanella della barra è un'emoji: sostituirla con
     `<path d="M6 9a6 6 0 1 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9"/><path d="M10 20a2 2 0 0 0 4 0"/>`.
6. **Utenti**: la scheda «Utenti» e la voce di ricerca compaiono solo per
   l'amministratore (§3.1 dell'incarico 03).
7. **Indirizzo iniziale**: all'avvio `vai(..., {storia:false})` non scrive
   l'hash. Usare `history.replaceState` in quel caso, così l'indirizzo
   mostra sempre la pagina aperta.
8. **Riquadro avvisi**: non deve chiudersi da solo dopo 8 s. Si chiude con
   un clic fuori, con `Esc` o con un secondo clic sulla campanella.

## 5. TEST RICHIESTI

`tests/test_guscio_browser.py`:

* **Condizione**: `unittest.skipUnless` Playwright è importabile e
  Chromium parte. Nessuna nuova dipendenza obbligatoria.
* **Avvio**:
  * il server vero su porta 0, con lo stesso schema di `ServerCase`;
  * `sessionStorage['hub.avvio.visto']='1'` per saltare la schermata di
    avvio;
  * viewport 1440×900;
  * raccogliere `pageerror` e `console.error`.
* **B-1**: per ogni chiave di `PAGINE`, `vai()`, poi:
  * `#modal` nascosto;
  * il contenitore della pagina è visibile con altezza > 40 px;
  * c'è del testo;
  * per le pagine ospitate il contenitore è `#paginaOspitata`.
* **B-2**:
  * clic sul freno: entro 2 s `GET /api/panel` dice `paused: true`, il
    pulsante dice «Togli il freno» e la fascia è visibile;
  * secondo clic: `paused: false` e la fascia sparisce.
* **B-3**: su `controllo/limiti`, cambiare un'impostazione con
  `POST /api/settings`: entro 2 s il valore mostrato nella pagina cambia.
* **B-4**: da `conv/chat`, «Nuovo» → Agente:
  * l'hash è `#/squadra/agenti`;
  * `#modal` è nascosto;
  * c'è il campo nome del modulo.
* **B-5**: su `progetto/file`, aprire un file creato nel progetto di prova:
  esiste `.cm-editor` e non ci sono `pageerror`.
* **B-6**:
  * `Ctrl+K`, «tracce», `Invio` → `#/qualita/tracce`;
  * i 30 nomi di §4.1 danno ciascuno come primo risultato la pagina giusta.
* **Fine**: nessun `pageerror` nell'intera sessione.

Inoltre:

* `TestShellCoversOldButtons` deve controllare anche i 30 nomi di oggi
  dentro `COMANDI`.
* Tutti i test esistenti restano verdi.

## 6. CRITERI DI ACCETTAZIONE

* I 5 bloccanti e gli 8 punti del §4 corretti, ognuno verificabile con i
  test del §5.
* Il test browser gira davvero su una macchina con Playwright (dire nel
  resoconto dove è stato eseguito, con l'uscita completa). **Se non è
  stato eseguito, dirlo**: non scrivere «verificato».
* `ruff` pulito, CRLF intatto, diff senza riformattazioni.

## 7. MATERIALE DA RESTITUIRE

1. File cambiati, con righe aggiunte e tolte.
2. Uscita completa di `python -m pytest -q`, con il test browser **non**
   saltato.
3. Il nuovo `montaPagina`, `caricaPannello`, `ospita` e la funzione di
   punteggio della ricerca.
4. Catture: Plancia, Controllo › Limiti, Squadra › Agenti con il modulo
   aperto, Progetto › File con un file aperto.
