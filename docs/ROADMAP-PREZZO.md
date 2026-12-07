# RyzhukOS — tabella di marcia per alzare il prezzo

> Piano commerciale di settembre, riferito alla versione 1.14. Per scegliere il prossimo lavoro usa il [resoconto corrente](STATO-SVILUPPO.md).

Documento di lavoro dell'architetto. Per ogni lavoro c'è l'essenziale per
scrivere l'incarico a DeepSeek: obiettivo, stato reale nel codice, cosa fare,
file, criterio di chiusura.

* **Base**: 1.14.0, controllata il 22/09/2026.
* **Legenda dello stato**:
  * `ESISTE` — c'è ed è usabile;
  * `BASE` — c'è un pezzo da completare;
  * `MANCA` — non c'è.
* **Taglia**: S ≈ 1 incarico, M ≈ 2, L ≈ 3 o più.

Regole per tutti gli incarichi:

* CRLF in `index.html`, nessuna riformattazione;
* test di sorgente **e** test nel browser (vedi 03b);
* voce nel CHANGELOG;
* nessuna dipendenza obbligatoria nuova senza motivo scritto.

---

## FASE 0 — Stabilità (prima di tutto)

**0.1 Correzioni del guscio** — incarico 03b, già scritto. Taglia M.
Chiude i 5 bloccanti della 1.14: pagine vuote, freno, pannello non in tempo
reale, «Nuovo» in finestra, editor dei file.

**0.2 Pagine disegnate: Squadra e Automazioni** — incarico 04. Taglia L.
Agenti, Stanze, Missioni, Flussi, Orari e Prompt come nel prototipo
approvato, al posto delle finestre ospitate.

**0.3 Pagine disegnate: il resto** — incarico 05. Taglia L.
Progetto, Qualità, Controllo, Impostazioni.

**0.4 Controllo continuo su 3 sistemi** — `MANCA`. Taglia S.

* GitHub Actions con i test su Windows, macOS e Ubuntu, Python 3.10 e 3.12,
  più il test nel browser (Playwright) su Ubuntu.
* Chi fallisce blocca l'unione.
* I file già preparati in `ryzhukos-repo/.github/` sono la base.
* **Fine**: 3 sistemi verdi.
* Prerequisito: repository caricato (aspetta il tuo via).

---

## FASE 1 — Prodotto vendibile

Senza questa fase il prezzo resta basso.

**1.1 Licenza e piani** — incarico 02 già scritto. **Aspetta il tuo
«licenza»**. Taglia M.

* Lemon Squeezy: commissione 5% + 0,50 $ a transazione, IVA gestita da
  loro, chiavi di licenza comprese.
* Da aggiornare prima di consegnarlo: la base oggi è 1.14.0, non 1.8.0;
  piani Free/Pro/Business secondo la risposta sui prezzi.

**1.2 Backup e ripristino dall'interfaccia** — `BASE`. Taglia S.

* Oggi esistono solo i comandi `ryzhuk_os backup` e `ryzhuk_os restore`, e
  `store._migrate()`.
* Da fare:
  * pagina Impostazioni › Dati con «Crea copia», elenco delle copie e
    «Ripristina», con conferma e riavvio del server;
  * copia automatica ogni giorno, tenendo le ultime N (impostazione
    `backup_giorni`);
  * copia con `sqlite3.Connection.backup()`, non copiando il file a caldo;
  * vanno copiati anche `data/allegati` e la chiave del registro firmato.
* **Migrazioni**: numero di schema in una tabella `meta`; test che apre
  database salvati dalle versioni 1.8, 1.13 e 1.14 (file fissati in
  `tests/fixtures`).
* **Fine**: il ripristino riporta agenti, conversazioni, allegati e un
  registro firmato valido.

**1.3 Pacchetto Windows con installatore** — `BASE` (esiste la finestra
nativa `ryzhuk_os desktop`, con PySide6 facoltativo). Taglia L.

* Da fare:
  * programma impacchettato con PyInstaller in modalità **cartella** (non un
    file unico): serve perché le librerie LGPL, PySide6 e
    docstring-to-markdown, restino file separati e sostituibili;
  * **l'estensione `lsp` resta fuori dal pacchetto**, come già scritto in
    THIRD_PARTY_NOTICES;
  * installatore Inno Setup: collegamento sul Desktop e nel menu Start,
    disinstallazione, dati in `%APPDATA%\RyzhukOS` (non nella cartella del
    programma);
  * all'avvio: server e finestra Qt, e l'icona del marchio.
* **Fine**: installazione pulita su un Windows senza Python.

**1.4 Aggiornamenti automatici** — `MANCA`. Taglia M. Dipende da 1.3.

* **tufup** (aggiornatore per applicazioni Python, basato su TUF, con
  pacchetti firmati e patch); aggiornamenti scaricati dal tuo sito o da
  GitHub Releases.
* Canale stabile e canale di prova; avviso «aggiornamento pronto, riavvia».
* **Fine**: dalla 1.x.0 alla 1.x.1 senza reinstallare, con un pacchetto
  manomesso rifiutato.

**1.5 Firma del codice** — lavoro tuo, non di DeepSeek.

* **Azure Artifact Signing** (ex Trusted Signing): 9,99 $/mese; nell'UE è
  disponibile per le **organizzazioni**, quindi serve la tua azienda Ryzhuk
  con la verifica d'identità Microsoft.
* In alternativa, certificato OV tradizionale (per esempio Certum, circa
  99 $/anno, chiave su token o nel cloud).
* Nessuno dei due toglie subito l'avviso di SmartScreen: la reputazione
  cresce con i download.
* DeepSeek aggiunge solo il passo di firma allo script di build.

**1.6 Interfaccia in italiano e inglese** — `MANCA`. Taglia L, in 3 blocchi.

* Tutte le scritte di `index.html` in `web/lang/it.json` e `en.json`;
  funzione `t('chiave', {parametri})`.
* Lingua scelta in Impostazioni › Generale (predefinita quella del sistema).
* Anche i messaggi d'errore del server e i testi dei `SETTINGS` in
  `permissions.py`.
* Un test fallisce se una chiave usata non esiste in una delle due lingue.
* **Blocchi**: guscio e Plancia, poi Squadra e Automazioni, poi il resto.

**1.7 Primo avvio guidato** — `BASE` (esistono le ricette di agenti:
`recipes`, `recipe-add`). Taglia M.

* Al primo avvio, senza agenti, una procedura in 3 passi:
  1. scegli come far pensare gli agenti: chiave di un servizio, oppure
     Ollama in locale se risponde su `localhost:11434`;
  2. scegli una squadra pronta (vedi 2.1);
  3. primo messaggio d'esempio già scritto.
* **Fine**: dal primo avvio alla prima risposta in meno di 3 minuti,
  cronometrato.

**1.8 Rapporto degli errori (solo se l'utente accetta)** — `MANCA`.
Taglia S.

* Errori della pagina e del server in un registro locale che ruota.
* Pagina Impostazioni › Diagnostica: versione, sistema, provider
  raggiungibili, Docker e Ollama presenti.
* «Copia rapporto»: file .zip senza chiavi né testi delle conversazioni
  (usa `guardrails.redact`).
* Niente invio automatico.

**1.9 Mac e Linux** — `BASE`. Taglia M. Dipende da 0.4.

* `desktop.py` (controllo di schermo, mouse e tastiera) funziona solo su
  Windows: sugli altri sistemi quei poteri vanno nascosti, con la spiegazione.
* Pacchetto per Mac: PyInstaller e .dmg, firmato e autenticato con un
  account sviluppatore Apple a pagamento (lavoro tuo).
* Linux: AppImage.

---

## FASE 2 — Piano Pro (verso 20–25 € al mese)

**2.1 Squadre pronte da importare** — `BASE` (le ricette coprono solo i
singoli agenti). Taglia M.

* Formato `.ryzpack` (JSON firmato): agenti, stanza, flusso, prompt e
  impostazioni consigliate, **senza chiavi**.
* Importa ed esporta da Squadra › Agenti.
* 6 pacchetti inclusi: sviluppo software, revisione del codice, ricerca e
  report, contenuti e marketing, assistenza clienti, analisi di documenti.
* Chi importa sceglie quale chiave o modello usare per ogni agente.

**2.2 Approvazioni dal telefono** — `BASE` (`alerts.py` manda già a ntfy e
webhook). Taglia M.

* Per ogni richiesta di permesso, notifica ntfy con 2 pulsanti «Permetti» e
  «Nega» (azioni `http`, al massimo 3 per notifica).
* **Il telefono non deve raggiungere il PC**: il pulsante scrive su un
  *argomento di risposta* ntfy segreto; RyzhukOS è in ascolto su quel
  canale con una connessione in uscita e applica la risposta.
* Ogni risposta porta `id` della richiesta, scadenza e firma HMAC con un
  segreto locale; una risposta scaduta, falsa o ripetuta viene ignorata e
  scritta nel registro.
* Impostazioni: server ntfy (anche uno privato), argomento, prova d'invio.
* **Fine**: approvazione dal telefono in meno di 5 s, e una risposta falsa
  rifiutata.

**2.3 Avvii da eventi** — `BASE` (esistono webhook dei flussi, orari e il
controllo dei file cambiati). Taglia L.

* Nuovi avvii per i flussi, tutti **in uscita, senza aprire porte**:
  * cartella: file nuovo o cambiato;
  * posta IMAP: messaggio nuovo con filtro su mittente e oggetto;
  * GitHub: issue o PR nuove, controllando l'API a intervalli con token;
  * RSS.
* Ogni avvio passa il contenuto come `{{INPUT}}` e ha limite di frequenza,
  prova a vuoto e registro.

**2.4 Connettori con un clic** — `BASE` (`connectors.py` ha un catalogo,
UI in `drawCatalog`). Taglia M.

* Catalogo curato di server MCP con, per ognuno: comando, campi richiesti
  (token, cartella), link «dove si prende il token» e «Prova connessione»,
  che elenca gli strumenti.
* Minimo: GitHub, File system, Google Drive, Notion, Slack, Gmail, Postgres
  e browser (Playwright).
* Stato per connettore: attivo / errore / da configurare.

**2.5 Modelli locali con un clic** — `BASE` (il provider `ollama` esiste).
Taglia M.

* Pagina Squadra › Modelli › Locali.
* Da Ollama:
  * è installato e acceso? (`GET /api/tags`);
  * elenco dei modelli installati;
  * scarica un modello con la barra di avanzamento (`POST /api/pull`,
    campi `completed` e `total`);
  * elimina (`DELETE /api/delete`);
  * modelli caricati in memoria (`GET /api/ps`).
* Consigli secondo la RAM del computer.
* LM Studio tramite l'interfaccia compatibile OpenAI su
  `localhost:1234`.
* Se Ollama manca: spiegazione e link, nessun errore.

**2.6 Terminale isolato per impostazione predefinita** — `BASE`
(`sandbox.py` usa Docker se c'è, senza rete). Taglia S.

* Con Docker disponibile l'isolamento è acceso per tutti gli agenti.
* Indicatore «isolato / non isolato» nella scheda agente e nella barra di
  stato.
* Impostazione per scegliere l'immagine e se dare la rete.
* Avviso chiaro quando manca Docker.

**2.7 Resoconto del valore** — `BASE` (costi per agente e per giorno,
`/api/costs`). Taglia M.

* Etichetta «progetto / cliente» su conversazioni, missioni e flussi.
* Costi e numero di lavori per progetto e per periodo.
* Esportazione PDF e CSV con il marchio: per le agenzie che rifatturano.
* Stima del tempo risparmiato, con parametri scelti dall'utente e dichiarati
  come stima.

---

## FASE 3 — Piano Business (a utente)

**3.1 Server di squadra** — `BASE` (esistono utenti, login, SSO, chiavi API
e proprietà delle risorse). Taglia L.

* Modalità `ryzhuk_os serve --team`:
  * ascolta nella rete locale;
  * login obbligatorio;
  * HTTPS (certificato proprio o dietro un proxy, con guida).
* Agenti e stanze: privati o condivisi.
* Tetto di spesa per utente.
* SQLite in modalità WAL: sufficiente per piccole squadre, **da misurare**
  con 10 utenti in contemporanea prima di promettere numeri.

**3.2 Ruoli e conservazione dei dati** — `BASE` (colonna `role` negli
utenti). Taglia M.

* Ruoli:
  * amministratore — tutto;
  * operatore — usa gli agenti, non cambia permessi e chiavi;
  * osservatore — solo lettura.
* Controllo su ogni rotta del server e test per ogni ruolo.
* Cancellazione automatica delle conversazioni dopo N giorni, per progetto,
  con voce nel registro firmato.

**3.3 Protezione dei dati sensibili in entrata** — `BASE` (`guardrails.py`
maschera in uscita con regole fisse). Taglia M.

* Opzione per mascherare **prima** di mandare il testo ai modelli esterni,
  per agente.
* Regole italiane in più: codice fiscale, partita IVA, IBAN, telefoni, targhe.
* Se Microsoft Presidio è installato (facoltativo, italiano con il modello
  spaCy) si usa quello; altrimenti bastano le regole.
* Registro di cosa è stato mascherato, senza il valore.

**3.4 Pacchetto di conformità** — soprattutto documenti. Taglia S.

* Pagina «Dove vanno i tuoi dati»: sul PC, dai servizi scelti, niente a
  Ryzhuk.
* Modello di accordo sul trattamento dei dati (DPA) per i clienti Business.
* Spiegazione del registro firmato come prova di cosa hanno fatto gli agenti.
* **AI Act, art. 50, in vigore dal 2 agosto 2026**: chi parla con un sistema
  AI deve saperlo. Nei canali verso terzi (Telegram, email automatiche) va
  messo un avviso automatico «risposta generata da AI», attivo per
  impostazione predefinita.
* Da far verificare a un legale; DeepSeek fa solo la parte tecnica.

**3.5 Versione col marchio del cliente** — `MANCA`. Taglia M. Dipende da
1.6.

* Nome, logo, colori e testo di avvio da un file di marchio caricato nella
  licenza Rivenditore.
* Il marchio RyzhukOS resta nella pagina «Informazioni».

**3.6 Assistenza** — processo, non codice. Taglia S.

* Pagina diagnostica (1.8), tempi di risposta per piano, base di
  conoscenza sul sito.

---

## FASE 4 — Più avanti (non ora)

* Versione online gestita con crediti dei modelli compresi: serve
  un'architettura per più clienti separati e terminali isolati sui server.
* Negozio di pacchetti `.ryzpack` creati dagli utenti.
* App per telefono / PWA oltre alle notifiche.

---

## Ordine consigliato degli incarichi a DeepSeek

| # | Incarico | Dipende da |
|---|---|---|
| 03b | correzioni del guscio | — |
| 06 | 1.2 backup e migrazioni | 03b |
| 07 | 1.7 primo avvio + 2.5 modelli locali | 03b |
| 08 | 2.1 squadre pronte | 07 |
| 09 | 2.2 approvazioni dal telefono | 03b |
| 10 | 1.8 diagnostica + 2.6 isolamento | 03b |
| 04 / 05 | pagine disegnate | 03b |
| 11–13 | 1.6 lingua inglese (3 blocchi) | 04, 05 |
| 14 | 1.3 pacchetto Windows | 11–13 |
| 15 | 1.4 aggiornamenti | 14, 1.5 |
| 02 | licenza e piani | al tuo «licenza», prima di 14 |
| 16 | 0.4 controllo continuo | caricamento su GitHub |
| 17+ | fase 2 restante, poi fase 3 | — |

**Lavori tuoi, non delegabili**:

* firma del codice (1.5), con la verifica aziendale Microsoft;
* account Lemon Squeezy;
* account sviluppatore Apple, se vuoi il Mac;
* pagina di vendita su ryzhukai.net;
* verifica legale (3.4);
* 5–10 persone che provano prima del lancio.

## Fonti consultate

* Azure Artifact Signing, prezzi e disponibilità:
  https://www.devclass.com/security/2026/01/14/code-signing-windows-apps-may-be-easier-and-more-secure-with-new-azure-artifact-service/4079554
  e https://my-ssl.com/learn/azure-trusted-signing-vs-code-signing-certificate
* tufup: https://github.com/dennisvang/tufup
* Pulsanti delle notifiche ntfy: https://docs.ntfy.sh/publish/
* AI Act, art. 50:
  https://www.cooley.com/news/insight/2026/2026-08-03-eu-ai-act-transparency-obligations-take-effect-2-august-2026
* Lemon Squeezy: https://www.lemonsqueezy.com/pricing
* Presidio: https://microsoft.github.io/presidio/faq/
* API di Ollama: https://mljourney.com/ollama-rest-api-reference-every-endpoint-with-examples/
