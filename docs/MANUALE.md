# Manuale delle funzioni di Ryzhuk OS

Percorsi e comandi di questa guida partono dalla cartella principale del progetto. Per i risultati delle prove e i limiti delle singole aree consulta lo [stato dello sviluppo](STATO-SVILUPPO.md). Per installare e avviare la plancia segui i [primi passi](ONBOARDING.md).

## Come si presenta

L'interfaccia parla la lingua visiva di **Ryzhuk AI**: base dark-navy, accento
al neon cyan → bianco → arancio, Space Grotesk per i titoli, Manrope per il
testo, JetBrains Mono per numeri e codice. Gli stessi token del design system
del sito, applicati a una plancia di lavoro invece che a una pagina pubblica.

## Avvio

```
Avvia.cmd
```

Apre `http://localhost:8801`. Il token dell'API viene creato al primo avvio,
salvato in `data/token.txt`.

## I tre modi di aggiungere un agente

| Tipo | Come parla | A cosa serve |
|---|---|---|
| `api` | HTTP verso il servizio, in streaming | Anthropic, DeepSeek, OpenRouter, OpenAI, Ollama locale, o qualunque endpoint compatibile |
| `terminal` | processo figlio, prompt sullo standard input | `claude -p`, `ollama run`, un tuo script: qualunque riga di comando |
| `browser` | Playwright su un profilo dove sei gia' connesso | i servizi di cui hai l'abbonamento ma non la chiave |

Il tipo `browser` e' l'unico che chiede qualcosa in piu' (`pip install
playwright` e `playwright install chromium`) ed e' anche il piu' fragile: si
appoggia ai selettori di una pagina che il servizio puo' cambiare quando vuole.

## Chi parla dopo

Una stanza ha una modalita':

| Modalita' | Chi decide |
|---|---|
| `manuale` | tu: parlano quando premi «fai parlare» |
| `a turno` | l'ordine in cui hai messo i membri |
| `auto` | **la conversazione stessa** |

In `auto`, chi viene nominato con `@nome` parla subito dopo: l'istruzione
«puoi rivolgerti a un altro con @nome» c'era dall'inizio, ma fino alla 1.0
nessuno la ascoltava. Se non viene nominato nessuno si prosegue in ordine. Se
un agente scrive `FINE` su una riga da sola, la stanza si ferma: il tetto di 12
turni resta comunque, quindi una discussione che non converge finisce lo
stesso.

## Ruolo e capacita'

Ogni agente porta quattro cose che finiscono nel suo prompt di sistema, in
questo ordine: il **nome**, il **ruolo** (cosa fa nel gruppo), le **capacita'**
(cosa sa fare, e l'istruzione di dirlo quando gli si chiede altro) e le
**istruzioni permanenti**. Si scrivono nella colonna di destra e valgono sia
nella chat personale sia nella stanza.

## Quanto costa davvero

Ogni risposta viene prezzata quando viene salvata, e il numero dice sempre da
dove viene:

| Fonte | Cosa significa |
|---|---|
| `dichiarato` | l'ha detto il servizio (OpenRouter, lo stream-json di Claude Code) |
| `listino` | calcolato dai prezzi, con le tariffe della cache dove esistono |
| `sconosciuto` | modello fuori listino: si contano i token, non i soldi |

Il listino e' datato e la pagina lo dice. Per DeepSeek tiene conto della
finestra di sconto — picco lun-ven 01:00-04:00 e 06:00-10:00 UTC, meta' prezzo
fuori — e applica la tariffa del momento in cui il messaggio e' stato scritto,
non di quando apri la tabella. I token riletti dalla cache si pagano alla
tariffa della cache, non a quella piena: e' li' che si vede il risparmio.

I prezzi di OpenRouter si scaricano dal servizio stesso, con un pulsante o con
`POST /api/pricing/refresh`: sono gli unici pubblicati in modo leggibile da un
programma, e per quei modelli non ha senso tenerne una copia che invecchia.

```
python -m ryzhuk_os.cli costs
python -m ryzhuk_os.cli server-add --name progetti --command "npx -y ..."
```

Dalla pagina: il pulsante «costi», con il conto per agente e per giorno. Se
qualche risposta non ha prezzo, il totale lo dichiara: e' un minimo, non il
conto completo.

## Il lavoro svolto, come materiale per i modelli

Tutto quello che gli agenti fanno resta registrato, e da li' si ricava il
materiale che serve per addestrare o — piu' utile ancora — per **misurare** i
modelli. Pannello, scheda «materiale», oppure:

```
python -m ryzhuk_os.cli export-dataset
```

Quattro file in `data/dataset/`:

| File | Cosa contiene | A cosa serve |
|---|---|---|
| `sft.jsonl` | domanda e risposta | affinamento supervisionato |
| `strumenti.jsonl` | domanda → chiamata → risultato vero → conclusione | insegnare a **usare** gli strumenti, non a parlarne |
| `preferenze.jsonl` | cio' che ha funzionato contro cio' che no | allineamento (DPO e simili) |
| `valutazione.jsonl` | compiti con esito verificabile e costo | misurare i modelli sul tuo lavoro |

La differenza rispetto a un dataset comprato sta in una parola: **esito**. Un
test che passa, un comando che esce con zero, una proposta applicata invece che
annullata non sono giudizi di qualcuno, sono fatti — ed e' quel segnale a
decidere cosa finisce fra gli esempi buoni e cosa fra quelli da evitare, senza
etichettare niente a mano. Le coppie di preferenza escono da li': la modifica
che ha passato i test contro quella che li ha fatti fallire.

Ogni riga porta scritto **da quale modello viene** (agente, servizio, modello),
e i testi passano da una ripulitura che toglie chiavi, token, intestazioni di
autorizzazione e indirizzi di posta. Un `MANIFESTO.md` accanto ai file dice
cosa contengono, da chi vengono e cosa conviene ricordare prima di usarli.

`valutazione.jsonl` e' quello da usare per primo: misurare non e' addestrare, e
risponde alla domanda di ogni giorno — quale modello conviene per quale lavoro.

## La coda di compiti

Una striscia fissa in cima alla pagina, sopra le tre colonne: c'e' in ogni
schermata e **si aggiorna da sola**. Un compito aperto da te nel campo a
destra, uno aperto o chiuso da un agente, un cambio di stato: compare subito,
senza ricaricare niente, con un lampo su cio' che si e' mosso.

Quattro stati — `da fare`, `in corso`, `fatta`, `bloccata` — con in cima
quello che sta succedendo adesso e in fondo quello che e' chiuso. Un clic su un
compito lo fa avanzare, la × lo toglie, «pulisci» leva quelli finiti.

Gli agenti la usano come usano tutto il resto, con un blocco recintato dentro
una risposta normale:

```compito
{"nuovo": "posare i cavi", "dettaglio": "piano terra", "a": "Muratore"}
{"stato": "posare i cavi", "a": "in corso"}
{"fatta": "posare i cavi"}
{"bloccata": "gettare il solaio", "perche": "manca il cemento"}
```

Si nominano per titolo o per identificativo. Ogni movimento finisce nel
registro firmato. Il potere si chiama `compiti` nel pannello ed e' acceso di
suo, perche' non tocca niente fuori da Ryzhuk OS.

## Riserva, ricerca, avvisi

**Riserva.** Nella scheda di un agente, parametro `riserva`: il nome di un
altro agente. Se il servizio del primo non risponde, il turno passa alla
riserva nello stesso momento, la sostituzione resta scritta nel registro e il
costo viene addebitato al modello che ha risposto davvero.

**Ritentativi.** Prima di passare alla riserva, un errore transitorio — `429`,
`5xx`, timeout di rete — viene ritentato con un'attesa che cresce (mezzo
secondo, poi un secondo, poi due). Gli agenti `api` si ritentano due volte di
suo; un `terminal` o un `browser` mai, perche' un comando o una pagina possono
aver gia' cambiato stato. Si regola con `--param retries=N` (fino a 5). Un
errore definitivo — chiave sbagliata, modello inesistente — non viene
ritentato: ripetere un no non lo trasforma in un si'.

**Ricerca.** Pulsante «cerca»: due o tre parole e si ritrova la riga detta
settimane fa, in qualunque filo, con il testo intorno e le parole evidenziate.
Le parole si sommano — chi cerca «errore chiave» vuole le righe che
contengono tutte e due — e un clic porta dentro quella conversazione.

**Avvisi.** Quattro fatti soltanto: missione finita, permesso da dare, spesa
vicina al tetto, servizio caduto sulla riserva. Compaiono in alto a destra e,
se metti un indirizzo nel pannello (scheda «avvisi»), partono anche come POST
verso di esso. Quello di spesa arriva **prima** del muro, all'ottanta per
cento, e una volta sola per soglia.

## Confronto affiancato e valutazione

Pulsante «confronto»: la stessa domanda a piu' modelli, nello stesso momento,
le risposte una accanto all'altra mentre arrivano. Quella che preferisci resta
scritta — e non serve solo a te adesso: esce con il materiale di addestramento
come coppia gia' etichettata (`preferenze.jsonl`, fonte `confronti`).

Dal terminale, la stessa domanda su scala piu' grande:

```
python -m ryzhuk_os.cli valuta Dora Bruno --compiti 10
python -m ryzhuk_os.cli valuta Dora Bruno --chiedi "riassumi questo verbale"
```

Rifa' i compiti presi da `valutazione.jsonl` (o quelli che scrivi tu) con ogni
agente e stampa: risposte, falliti, millisecondi medi, costo. Misura quello che
si puo' misurare; la qualita' della risposta non e' fra i numeri, e il comando
lo dice invece di far finta.

Ora la qualita' si misura anche. Un **dataset** di compiti (pannello, scheda
«valutazione») porta con se' una **rubrica**; un **giudice** — un agente
qualunque — da' a ogni risposta un punteggio da 0 a 10, e il voto si puo'
correggere a mano col bottone «vota». La tabella finale mostra risposte,
falliti, millisecondi, costo e voto medio.

La scelta che fai nel confronto non resta un fatto isolato: diventa un
**incontro d'arena**. Ogni agente ha un punteggio **Elo** che parte da 1500 e
si muove a ogni preferenza — il vincitore sale, gli altri scendono, tanto piu'
quanto il risultato era inatteso. La classifica, dal terminale con `arena` o
nella scheda «metrica» e nella modale del confronto, mette in ordine i modelli
per come rispondono davvero al tuo lavoro, non per il listino.

```
python -m ryzhuk_os.cli valuta Dora Bruno --dataset <id> --judge Censore
```

## Agenti su orario, e missioni che riprendono

Pulsante «orari»: un agente puo' partire **ogni N minuti** oppure **a un'ora
fissa tutti i giorni**. La prossima partenza vive nel database, quindi
sopravvive a un riavvio; le partenze perse mentre il programma era spento non
si recuperano, perche' eseguire dieci volte di fila un compito orario dopo una
notte di spegnimento fa danni invece che recuperare. Chi parte da solo passa
dai permessi come chiunque altro: col freno tirato non parte, e il motivo resta
scritto accanto all'orario.

Una missione interrotta da un riavvio si riconosce dal filo — non ha scritto la
sua ultima riga — e nell'elenco compare come «interrotta» con un bottone
**riprendi**: riparte dallo stesso filo, le mosse gia' fatte restano fatte e il
capo se le ritrova davanti.

## Allegati

File e immagini si trascinano nel campo del messaggio, o si scelgono con
«allega». Le immagini viaggiano come immagini verso i modelli che sanno
riceverle — blocco `image` per Anthropic, `image_url` per i compatibili
OpenAI — mentre i file di testo finiscono dentro il messaggio, che costa molto
meno di una figura e si legge meglio. Restano sul disco in `data/allegati/`,
non dentro il database: un database che ingrassa di immagini diventa lento per
tutto il resto.

## I file del progetto, visti mentre cambiano

Pulsante «file» in basso a sinistra: a sinistra l'albero della cartella che hai
scelto, a destra un editor per **qualunque estensione** — `.py`, `.html`,
`.csv`, senza estensione, quello che c'e'. Si salva con il pulsante o con
Ctrl+S, il Tab inserisce quattro spazi, i file binari vengono dichiarati tali
invece di essere rovinati.

La parte che serve davvero: **mentre gli agenti scrivono, tu lo vedi**. La
cartella viene guardata ogni due secondi e la pagina avvisa quando qualcosa e'
stato creato, modificato o e' sparito. Con «segui le modifiche» acceso, il file
aperto si ricarica da solo e ti dice cos'e' successo; spento, compare un avviso
e ricarichi tu.

Due protezioni che valgono la pena: il salvataggio **rifiuta di sovrascrivere**
un file che e' cambiato da quando lo hai aperto — cioe' su cui ha appena
scritto un agente — e `data/` resta invisibile anche dentro la cartella,
perche' li' ci sono le chiavi, non il lavoro.

La cartella si sceglie nel pannello, scheda «limiti» → «Cartella del
progetto». Vuota vuol dire: la cartella di Ryzhuk OS stesso.

## Il registro firmato

Un file di testo, `data/registro.log`, che si aggiunge in fondo e **non viene
mai riaperto in scrittura**. Ogni riga porta l'impronta della precedente e una
firma calcolata con una chiave che sta sul tuo computer, protetta come le
altre. Cambiare una parola a meta' registro obbliga a rifare la firma di quella
riga e di **tutte** quelle dopo.

Ogni azione ci finisce, tua o di un modello, e chi ha agito e' scritto in
chiaro: `operatore` sei tu; per un agente restano nome, servizio e modello
esatto — `Dora · deepseek/deepseek-v4-pro`. A distanza di mesi si sa chi ha
fatto cosa.

Lo leggi dal pannello, scheda «firmato», con in cima l'esito del controllo:
**catena integra** oppure **manomesso alla riga N**. Non esiste nessuna via per
scrivere nel registro dall'interfaccia: si legge e basta.

Detto onestamente, perche' conta: su un computer dove sei amministratore
nessun file e' davvero immodificabile — puoi sempre cancellarlo. La promessa
qui e' un'altra e si mantiene: **se qualcuno lo tocca, te ne accorgi**, e il
controllo dice a quale riga. Per coprire anche il caso peggiore — qualcuno che
abbia pure la chiave — il pannello mostra l'**impronta di testa**: annotala
ogni tanto fuori dal computer, e nessuna riscrittura potra' passare inosservata.

## Il pannello di controllo

Un pulsante in alto a sinistra, e da li' si governa tutto. Ogni potere di ogni
agente ha **tre stati**, non due:

| Stato | Cosa succede |
|---|---|
| **spento** | non si fa, e l'agente legge perche' |
| **chiede** | si ferma e aspetta che tu dica di si', adesso |
| **acceso** | si fa, e resta scritto nel registro |

Il terzo stato e' quello che serve davvero: dare un potere per questa volta
senza darlo per sempre. Se nessuno risponde entro il tempo che decidi, l'azione
**non** avviene: il silenzio vale come un no.

Il pannello ha cinque schede:

- **generale** — tutti i poteri, con la spiegazione di cosa comportano:
  rispondere, ricordare, scriversi la memoria, riassumere, usare la cache,
  parlare nelle stanze, dirigere missioni, creare agenti, usare i connettori,
  eseguire comandi, modificare Ryzhuk OS, vedere lo schermo, mouse, tastiera.
- **agenti** — gli stessi poteri per singolo agente, con «come il generale»
  per tornare a seguire l'impostazione comune.
- **limiti** — freno, tetti di spesa (giorno e missione), secondi di attesa per
  un'approvazione, giri massimi di stanza, mosse massime di una missione,
  riprese per turno, budget di contesto.
- **registro** — cosa ha chiesto ogni agente e com'e' finita, rifiuti compresi.
- **codice** — le modifiche che gli agenti propongono ad Ryzhuk OS stesso.

In cima, sempre visibile: **ferma tutto** e quanto hai speso oggi.

Tre poteri del computer — schermo, mouse e tastiera — sono spenti di default e
si accendono dal pannello: le azioni passano dal Gate come tutte le altre, e
funzionano solo su Windows.

Lo stesso da riga di comando:

```
python -m ryzhuk_os.cli panel
python -m ryzhuk_os.cli allow comandi ask
python -m ryzhuk_os.cli allow codice on --agent Sviluppatore
python -m ryzhuk_os.cli set-limit tetto_giorno 5
python -m ryzhuk_os.cli stop-all
python -m ryzhuk_os.cli audit
```

## Gli agenti modificano Ryzhuk OS

Un agente con il permesso `codice` legge il proprio sorgente, propone
modifiche, lancia i test. Si lavora **a proposte**:

```codice
{"azione": "leggi", "file": "ryzhuk_os/hub.py", "da": 1, "a": 120}
{"azione": "proponi", "file": "ryzhuk_os/hub.py", "cerca": "<testo esatto>", "sostituisci": "<nuovo>", "perche": "..."}
{"azione": "prova"}
```

Una proposta **non tocca niente**: produce una differenza riga per riga che
vedi nella scheda «codice» del pannello. Quando la applichi — tu, o l'agente
se gli hai dato il permesso pieno — succede questo, in quest'ordine: copia
dell'originale da parte, scrittura, **esecuzione dei test**. Se i test non
passano, il file torna com'era da solo. Se passano, resta, e puoi comunque
annullare con un pulsante.

Il perimetro: solo i file del progetto, mai `data/`, mai fuori dalla cartella,
solo estensioni note. Il testo da cercare deve comparire **una volta sola**,
altrimenti la proposta viene rifiutata: meglio allargare il contesto che
indovinare.

## Connettori: gli strumenti che gia' usi

Ryzhuk OS e' un **client MCP**. Un server MCP e' un programma che espone
strumenti — leggere file, interrogare un database, cercare in un repository — e
li descrive da solo: chi li chiama non deve sapere niente di quel programma.
Quindi i connettori che hai gia' configurato altrove li usi anche qui, senza
scrivere una riga di codice per ciascuno.

```
python -m ryzhuk_os.cli server-add --name progetti \
    --command "npx -y @modelcontextprotocol/server-filesystem C:\progetti"
python -m ryzhuk_os.cli server-tools progetti
```

Dalla pagina: il pulsante «connettori» in basso a sinistra, con il tasto
«prova» che accende il server e ne elenca gli strumenti — se non parte, dice
perche'.

Poi decidi **quali agenti hanno quali connettori** (spunte nella scheda
dell'agente, o `--param connettori=progetti,github`). Ogni agente riceve nel
prompt il catalogo dei soli strumenti che gli hai dato, con gli argomenti che
ciascuno vuole, e li chiama cosi':

```strumento
{"connettore": "progetti", "strumento": "read_file", "argomenti": {"path": "README.md"}}
```

Il risultato gli torna come testo e lui prosegue. Uno strumento che non e' nel
suo elenco, o un connettore che non gli e' stato dato, tornano `RIFIUTATO` con
il motivo: non vengono chiamati.

**Due ere, un client.** Il protocollo ha cambiato forma: fino alla revisione
2025-11-25 il client apriva una sessione con `initialize`, dalla 2026-07-28 non
c'e' piu' handshake e ogni richiesta porta versione e capacita' nel campo
`_meta`. Ryzhuk OS sonda con `server/discover` e, se dall'altra parte non c'e'
un server moderno, ripiega su `initialize` — quindi funziona sia con i server
nuovi sia con quelli che hai installato l'anno scorso.

L'ambiente di un connettore (`TOKEN=...`) viene protetto come una chiave: la
pagina e l'API ne mostrano solo i nomi, mai i valori.

## Ryzhuk OS come server MCP

Ryzhuk OS non e' solo un client: puo' fare anche il giro opposto e **esporsi
come server MCP**, cosi' Claude Desktop, Cursor o un altro Ryzhuk OS chiamano i
suoi agenti e le sue stanze come strumenti qualunque. Gli strumenti esposti
sono `elenca_agenti`, `elenca_stanze`, `invia_a_agente`, `scrivi_in_stanza` e
`cerca_conversazioni`, tutti passati da `store` e `hub` come qualunque rotta:
valgono permessi, freno e registro.

L'endpoint parla JSON-RPC 2.0 su HTTP (lo stesso trasporto del client), una
richiesta per POST. Il comando

```
python -m ryzhuk_os.cli mcp-server
```

stampa l'indirizzo, lo stato e gli strumenti. Il client deve mandare il token
nell'intestazione `X-Hub-Token` (lo trovi in `data/token.txt`). Dal pannello,
la manopola «Server MCP» lo spegne del tutto.

## Agenti che lavorano, non solo che parlano

Un agente puo' eseguire comandi in mezzo a una risposta: scrive il comando,
lo legge eseguito, e riprende sapendo com'e' andata davvero. E' la differenza
fra un consulente e un collega.

```shell
python -m pytest -q
```

Non e' una shell aperta, ed e' voluto. Il comando lo scrive un modello che
prima ha letto qualcosa — una pagina, un file, la battuta di un altro agente —
quindi non sempre e' farina del suo sacco. Il recinto:

| Difesa | Cosa vuol dire |
|---|---|
| `shell` | acceso a mano, agente per agente |
| `shellCwd` | **obbligatoria**: senza cartella di lavoro non parte niente |
| `shellAllow` | elenco di prefissi consentiti, deciso da te |
| un comando per riga | niente `&&`, `;`, `\|`, `>`, backtick: non si infila un comando vietato in coda a uno permesso |
| niente shell di sistema | il comando parte come lista di argomenti, quindi cio' che e' stato autorizzato e' esattamente cio' che gira |
| tempo e giri contati | un tempo massimo per comando, pochi comandi per risposta, poche riprese per turno |
| tutto scritto | comando, esito e rifiuto finiscono nel filo, leggibili dopo |

Dalla pagina: sezione «Comandi» nella scheda dell'agente. Da riga di comando:

```
python -m ryzhuk_os.cli set Operaio --param shell=si \
    --param shellCwd=C:\Users\tu\progetto \
    --param "shellAllow=git, python -m pytest, dir"
```

Un comando fuori elenco non viene eseguito: torna all'agente come
`RIFIUTATO`, con il motivo, e lui prosegue sapendo di non poterlo fare. Il capo
di una missione puo' equipaggiare cosi' i suoi agenti solo se quella missione
ha i comandi abilitati.

## La memoria di un agente

Un agente puo' tenersi due cose fra una conversazione e l'altra:

- **appunti**: poche righe sempre presenti nel suo prompt — decisioni, vincoli,
  come vuoi che lavori;
- **archivio**: tutto il resto, che non viene mai caricato per intero ma
  cercato per parole quando il discorso lo tocca.

Se le scrive da solo, dentro una risposta normale:

```memoria
{"appunto": "il committente vuole cifre, non aggettivi"}
{"archivia": "la build gira su python 3.11, non 3.14"}
{"dimentica": "consegna il venerdi"}
```

Le vedi e le correggi nella scheda dell'agente, o da riga di comando:

```
python -m ryzhuk_os.cli memory Dora --remember "non usare grafici"
python -m ryzhuk_os.cli memory Dora --forget "grafici"
```

La ricerca usa FTS5 quando SQLite ce l'ha e `LIKE` quando non c'e': la memoria
funziona ovunque giri Python, non solo dove il database e' stato compilato con
l'opzione giusta. Si spegne per singolo agente con `--param memory=no`.

## Quando la conversazione diventa troppo lunga

Oltre una certa taglia, la parte piu' vecchia viene **riassunta** invece che
tagliata: un agente — quello indicato in `summarizer`, altrimenti chi sta per
parlare — scrive un riassunto che tiene decisioni, vincoli, questioni aperte e
dati precisi, e butta convenevoli e ripetizioni. Il riassunto prende il posto
di cio' che riassume, con la coda recente lasciata testuale.

Niente viene cancellato: i messaggi vecchi restano leggibili nel filo, e il
riassunto compare nel punto esatto del taglio. Da li' in avanti gli agenti
leggono il riassunto piu' la coda.

## Le due conversazioni

- **Chat personale**: tu e l'agente, con la sua storia. E' dove intervieni
  quando serve.
- **Stanza**: piu' agenti sullo stesso filo. Ognuno riceve la trascrizione con i
  nomi di tutti, sa chi sono gli altri e con quale ruolo, e risponde solo per
  se'. Puo' rivolgersi a un altro con `@nome`. Parlano a turno, nell'ordine in
  cui li hai messi, per il numero di giri che decidi tu: nessuna catena parte da
  sola e il tetto massimo e' 12 turni.

## Il capo: un agente che si costruisce la squadra

Puoi affidare un obiettivo a un agente e lasciare che sia lui a decidere chi
serve. Sceglie i modelli fra quelli per cui hai una chiave, crea gli agenti con
ruolo e capacita', li mette in una stanza, li fa lavorare, legge cosa e' uscito
e decide la mossa dopo.

```
python -m ryzhuk_os.cli mission "prepara la recensione del progetto" \
    --boss Capo --max-agents 4 --max-rounds 6
```

`--max-agents` e `--max-rounds` valgono zero per default, e zero vuol dire
**nessun limite**: la missione va avanti finche' l'obiettivo non e' raggiunto o
tu non la fermi. Un tetto esiste solo se lo imposti (`--max-agents`,
`--max-rounds`, `--max-room-rounds`, `--timeout`, `--max-depth`).

Dalla pagina: il pulsante «+ missione» in basso a sinistra. La missione ha un
suo filo, che si guarda mentre accade e resta li' dopo.

Il capo parla normalmente e agisce scrivendo un blocco:

```hub
[{"azione": "crea_agente", "nome": "Critico", "provider": "deepseek",
  "modello": "deepseek-v4-pro", "chiave": "<id>", "ruolo": "trova i difetti",
  "capacita": ["revisione"]}]
```

Le azioni sono `crea_agente`, `configura`, `spegni_agente`, `crea_stanza`,
`fai_parlare`, `chiedi`, `richiedi`, `leggi_file`, `scrivi_file`, `affida`,
`fine`. Non e' una funzione nativa di un servizio: e' un blocco di testo, quindi
**qualunque** agente puo' fare il capo — API, riga di comando o sessione browser.

### Fra cosa sceglie

Il capo riceve l'elenco dei **servizi attivi**: per ogni servizio per cui hai
salvato una chiave, l'id della chiave e i modelli disponibili; piu' i modelli
che Ollama ha davvero installato, chiesti a Ollama nel momento in cui parte la
missione. Mischiare servizi nella stessa squadra e' previsto ed e' spesso la
scelta giusta — un modello economico per il lavoro ripetitivo, uno forte per il
giudizio — e il capo viene istruito esplicitamente in questo senso.

I nomi dei modelli vivono in un posto solo (`providers.CATALOG`): la pagina e
il capo leggono quello, cosi' non esistono due elenchi che invecchiano in modo
diverso. Accanto a ogni modello il capo vede anche il **prezzo** (dal listino
`pricing.py`), la **fascia qualitativa** (`providers.MODEL_GUIDE`) e il rating
**Elo** dell'arena quando esiste: cosi' sceglie con i dati, non a intuito —
economico per il ripetitivo, forte per il giudizio.

Puo' anche impostare i parametri degli agenti che crea: `temperature`,
`maxTokens`, `contextBudget`, `cache` per gli agenti API; `command`, `cwd`,
`timeoutSeconds`, `streamJson` per quelli da riga di comando; `url`,
`inputSelector`, `replySelector`, `profileDir` per quelli browser. Tutto il
resto viene scartato e il rifiuto gli viene detto, cosi' non puo' toccare
campi come la credenziale o lo stato di attivazione passando dai parametri.

### File, richieste e sub-capi

Il capo puo' leggere e scrivere i file del progetto (`leggi_file`, `scrivi_file`)
e produrre gli artefatti su piu' file, non in un unico blocco. Se gli manca
qualcosa — una chiave, uno strumento, un permesso, un dato — usa `richiedi` e la
missione resta **in attesa**: ricevi l'avviso, fornisci cio' che chiede e la
riprendi, senza ricominciare. Con `affida` delega un obiettivo a un altro capo
(una sotto-missione annidata), con profondita' limitata solo da `--max-depth`
(0 = illimitata).

Prima di `fine` gli viene chiesto di verificare il risultato, e lo storico della
missione viene **riassunto** invece di essere tagliato quando supera il budget di
contesto: le decisioni prese restano, i token non si sprecano.

### Cosa non puo' fare

Il punto non e' cosa chiede, e' cosa gli viene concesso.

- **Niente shell, se non gliela dai tu.** Di base puo' creare solo agenti API.
  Con `--allow-terminal`, o la spunta «poteri concessi» nel modulo, puo' creare
  agenti da riga di comando completi del loro comando — che girera' con i tuoi
  permessi. E' un potere reale e il modulo lo dice chiaramente: acceso quando la
  squadra deve lavorare sulla macchina, spento tutte le altre volte. Lo stesso
  vale per `--allow-browser`.
- **Niente chiavi.** Vede l'elenco delle credenziali con id, servizio,
  etichetta e ultime cifre. Non puo' leggerle, crearne, ne' passarne una a un
  servizio diverso da quello per cui e' stata salvata.
- **Niente cancellazioni.** Puo' spegnere un agente, mai eliminarlo: resta li',
  visibile, e lo riaccendi tu.
- **Tetti solo se li imposti.** Quanti agenti, quante mosse, quanti giri di
  stanza: zero vuol dire nessun limite.
- **Tutto scritto.** Ogni azione e ogni rifiuto finiscono nel filo della
  missione. Niente accade fuori dal registro.

## Il router: un modello che sceglie il modello

Quando una richiesta e' singola e ben definita, non serve una squadra: serve il
modello giusto. Il **router** e' un agente (ruolo «router») che riceve il menu
dei modelli disponibili — lo stesso del capo, con prezzo, fascia ed Elo — e
risponde indicando a quale provider/modello/chiave girarla. Il codice valida la
scelta e la inoltra, con fallback prudente se il router tace.

```python
python -m ryzhuk_os.cli route "riassumi questo file" --router Router
```

Da codice o dal pannello: `POST /api/route` con `{"text": "...", "router":
"<id>"}`. Dentro una missione il capo puo' usare l'azione `instrada` per lo
stesso scopo. Il permesso si chiama `instradare` (spento di default).

## Dal terminale

```
python -m ryzhuk_os.cli agents
python -m ryzhuk_os.cli add-key --provider deepseek --secret sk-...
python -m ryzhuk_os.cli add --name Dora --kind api --provider deepseek \
    --model deepseek-v4-pro --key <id-chiave> \
    --role "critica le proposte" --cap analisi --cap sicurezza
python -m ryzhuk_os.cli say Dora "che rischi vedi qui?"
python -m ryzhuk_os.cli room-new "Sala progetto" --member Bruno --member Dora
python -m ryzhuk_os.cli room-say "Sala progetto" "partiamo" --turn --rounds 2
python -m ryzhuk_os.cli mission "obiettivo" --boss Capo
python -m ryzhuk_os.cli route "domanda da girare al modello giusto" --router Router
python -m ryzhuk_os.cli costs
python -m ryzhuk_os.cli server-add --name progetti --command "npx -y ..."
python -m ryzhuk_os.cli memory Dora --remember "una cosa da non dimenticare"
python -m ryzhuk_os.cli valuta Dora Bruno --compiti 10
```

## Dall'API

Stessa API che usa la pagina. Il token va nell'intestazione `X-Hub-Token`.

```
GET    /api/state                     agenti, stanze, chiavi, totali
GET    /api/agents                    elenco con lo stato di ognuno
POST   /api/agents                    crea
PATCH  /api/agents/<id>               modifica (ruolo, capacita', modello, ...)
DELETE /api/agents/<id>               elimina
POST   /api/agents/<id>/say           {"text": "...", "attachments": [...]}
POST   /api/credentials               {"provider": "...", "secret": "..."}
POST   /api/rooms                     {"name": "...", "members": ["id", ...]}
PATCH  /api/rooms/<id>                nome, argomento, modalita', membri
POST   /api/rooms/<id>/say            {"text": "...", "thenTurn": true, "rounds": 2}
POST   /api/rooms/<id>/turn           {"rounds": 2, "speakers": ["id", ...]}
POST   /api/rooms/<id>/stop           ferma la stanza
POST   /api/missions                  {"objective": "...", "boss": "<id>", "maxAgents": 4}
POST   /api/jobs/<id>/stop            ferma una risposta in corso
GET    /api/messages?thread=agent:<id>
GET    /api/costs                     il conto per agente e per giorno
POST   /api/pricing/refresh           scarica il listino di OpenRouter
GET    /api/memories?agent=<id>       cosa ricorda un agente
POST   /api/memories                  {"agent": "<id>", "text": "...", "kind": "appunto"}
POST   /api/memories/forget           {"agent": "<id>", "text": "frammento"}
GET    /api/dataset                   i file di materiale gia' esportati
POST   /api/dataset/export            esporta il lavoro svolto
GET    /api/files/tree                l'albero della cartella del progetto
GET    /api/files?path=...           il contenuto di un file
POST   /api/files                     salva (rifiuta se il file e' cambiato)
GET    /api/ledger                    il registro firmato, in sola lettura
GET    /api/ledger/verify             controlla la catena riga per riga
GET    /api/panel                     tutto il pannello in una chiamata
POST   /api/permissions               {"key": "comandi", "state": "ask", "agent": "<id>"}
POST   /api/settings                  {"key": "tetto_giorno", "value": 5}
POST   /api/approvals/<id>            {"approved": true}
GET    /api/audit                     il registro
GET    /api/proposals                 le modifiche proposte al codice
POST   /api/proposals/<id>/apply      applica (test compresi)
POST   /api/proposals/<id>/rollback   annulla
GET    /api/servers                   i connettori MCP configurati
POST   /api/servers                   {"name": "...", "command": "...", "env": {}}
POST   /api/servers/<id>/probe        accende il connettore e ne elenca gli strumenti
GET    /api/tasks                     la coda di compiti
POST   /api/tasks                     {"title": "...", "detail": "..."}
PATCH  /api/tasks/<id>                {"state": "in corso"}
DELETE /api/tasks/<id>                toglie un compito
POST   /api/tasks/clear               leva quelli fatti
GET    /api/search?q=due+parole       cerca fra tutti i messaggi
GET    /api/alerts                    gli ultimi avvisi
GET    /api/events/hooks              i webhook in uscita configurati
POST   /api/events/hooks              {\"event\": \"...\", \"url\": \"...\", \"secret\": \"...\"}
DELETE /api/events/hooks/<id>         toglie un webhook in uscita
POST   /api/events/emit               emette un evento verso i webhook configurati
POST   /api/comparisons               {"prompt": "...", "agentIds": [...]}
POST   /api/comparisons/<id>/choose   {"winnerId": "<id>"}
GET    /api/arena?kind=agent|model    la classifica Elo (agenti o modelli)
GET    /api/schedules                 gli agenti su orario
POST   /api/schedules                 {"agentId": "...", "prompt": "...", "atHhmm": "18:00"}
POST   /api/schedules/<id>/now        fallo partire adesso
POST   /api/evaluations               {"agentIds": [...], "datasetId": "...", "judgeId": "...", "limit": 5}
GET    /api/evaluations/<id>          stato, tabella e voti della prova
POST   /api/evaluations/<id>/annotate {"index": 0, "score": 7}
GET    /api/eval-datasets             i dataset di compiti salvati
POST   /api/eval-datasets             {"name": "...", "tasks": [...], "criteria": "..."}
DELETE /api/eval-datasets/<id>        cancella un dataset
GET    /api/traces                   le tracce recenti, col riassunto
GET    /api/traces/<id>              l'albero degli span di una traccia
GET    /api/metrics                  costo, latenza, qualita' ed errori, in un colpo
GET    /api/otel/traces              le tracce in formato OTLP/JSON (semantic GenAI)
POST   /api/otel/export              {"endpoint": "...", "limit": 50}
GET    /api/sso/status               se il login SSO (OIDC) e' configurato
GET    /api/sso/authorize            l'URL del provider per entrare
GET    /api/sso/callback             completa il login e riporta alla pagina
POST   /api/knowledge/import         {"path": "...", "title": "..."}
POST   /api/knowledge/ingest         {"url": "..."} — scarica una pagina e la indicizza
GET    /api/knowledge/parsers        quali parser di file sono disponibili
GET    /api/a2a/cards                le card A2A degli agenti locali
POST   /api/a2a/rpc                  message/send verso un agente locale (JSON-RPC)
GET    /api/mcp/status               se il server MCP e' acceso, endpoint e strumenti
POST   /api/mcp/rpc                  JSON-RPC: gli agenti e le stanze come strumenti MCP
POST   /api/knowledge/context         {"query": "...", "full": true}
POST   /api/prompts/<id>/versions     salva una nuova versione del prompt
POST   /api/prompts/<id>/deploy       mette in uso una versione (rollback)
GET    /api/prompts/<id>/metrics      le prove del playground, per versione
POST   /api/playground                prova un prompt su un modello, senza agente
GET    /api/keys                      le chiavi API dell'utente in corso
POST   /api/keys                      crea una chiave (scope all o read)
POST   /api/labels                    fissa in alto / tagga un agente o una stanza
POST   /api/export                    conversazioni in JSON o CSV
POST   /api/stt                       dettatura vocale (SAPI5 su Windows)
POST   /api/workflows/<id>/trigger    webhook: avvia un flusso con {{INPUT}}
POST   /api/openapi/discover          operazioni di un servizio dalla sua spec
POST   /api/missions/<id>/resume      riprende una missione interrotta
GET    /events?token=<token>          flusso SSE: messaggi, pezzi di risposta, stato
```

## Quanto contesto riceve un agente

Ogni turno viene tagliato su due misure: il numero di messaggi
(`HISTORY_LIMIT`, `ROOM_TRANSCRIPT_LIMIT`) e un **budget di token stimato**
(`CONTEXT_BUDGET`, 24.000 di default). La stima usa `tiktoken` quando c'e',
altrimenti un rapporto prudente di circa 3,5 caratteri per token: nessuna
chiamata di rete solo per decidere cosa tagliare. Si taglia dal piu' vecchio,
l'ultimo messaggio resta
sempre, e quando in una stanza qualcosa e' stato tolto la trascrizione lo dice
invece di far finta di essere intera.

Per un modello con una finestra piccola, si abbassa per singolo agente:

```
python -m ryzhuk_os.cli set Dora --param contextBudget=8000
```

## Cosa non si ripaga due volte

A ogni turno l'intera conversazione viene rispedita: i modelli non ricordano
nulla fra una chiamata e l'altra. In una stanza il costo cresce quindi in
fretta, perche' la prima battuta viene riletta a ogni turno successivo.

Per questo il prompt e' costruito **a blocchi, solo in coda**: una battuta, un
blocco, sempre nello stesso ordine, e il punto di taglio della cache sull'ultimo
blocco stabile. La coda che cambia ogni volta — «Tocca a te, Dora» — sta dopo
quel punto, non prima. Cosi' il turno successivo ritrova identico tutto
l'inizio.

| Servizio | Come |
|---|---|
| Anthropic | `cache_control` esplicito: la rilettura costa 0,1× l'input, la cache dura 5 minuti e si rinnova a ogni uso |
| DeepSeek | automatica, nulla da chiedere: dichiara `prompt_cache_hit_tokens` |
| OpenRouter | automatica, dichiara `cached_tokens` e il costo reale |
| Ollama | non serve: gira sulla tua macchina |

La pagina mostra quanti token sono arrivati dalla cache, per messaggio e in
totale. Sotto i 4.000 caratteri di prompt la cache non viene nemmeno chiesta:
non scatterebbe. Un agente puo' rifiutarla con `--param cache=no`.

Il taglio del contesto lavora nella stessa direzione: quando si sfora si scende
al 60% del budget invece che al pelo, perche' tagliare a ogni turno
cambierebbe l'inizio del prompt a ogni turno, e una cache che si invalida
sempre non serve a niente.

## Parametri degli agenti `terminal`

| Parametro | Cosa fa |
|---|---|
| `command` | la riga di comando (obbligatorio) |
| `cwd` | cartella di lavoro |
| `promptOnStdin` | prompt su standard input (predefinito) |
| `streamJson` | interpreta lo stream-json di Claude Code |
| `timeoutSeconds` | dopo quanto un comando che non finisce viene ucciso (600 di default) |

Per gli agenti `api` valgono invece `maxTokens`, `temperature`, `contextBudget`
e `cache` (`no` per non chiedere la cache del prompt).

## Model self-management

Un solo punto di controllo per tutto il ciclo di vita dei modelli: registro,
lago di esperienza, fabbrica di dataset, addestramento e promozione. La facciata
è `ryzhuk_os/model_management.py` (compone registry, experience, dataset,
training e promozione per frontend e voce); gateway e routing restano in
`ryzhuk_os/model_gateway.py` e `ryzhuk_os/model_routing.py`. Vedi
`ryzhuk_os/model_control_plane.py` per il piano di controllo.

## Calcolo e desktop

Lease di calcolo tarate su budget e scadenza, watchdog che sorveglia anche senza
client aperto, kill switch a due passi, isolamento per agente e azioni desktop
(schermo, mouse, tastiera) tutte sotto il Gate. Codice in `ryzhuk_os/compute/`,
stato persistito nelle tabelle `compute_leases` e `compute_control` di
`ryzhuk_os/store.py`. Vedi `docs/runbooks/compute-desktop-recovery.md`.

## Project intelligence

Il Project Brain scansiona un repository, esclude i segreti prima di indicizzare
e registra claim verificati solo con evidenza. Codice in
`ryzhuk_os/project_intelligence/`. Vedi
`docs/implementation/project-intelligence-integration-map.md`.

## Model lab

Laboratorio di fine-tuning: ricette di addestramento, preflight che rifiuta base
quantizzate o dataset revocati, e merge che rifiuta tokenizer incompatibili.
Codice in `ryzhuk_os/model_lab/`. Vedi
`docs/implementation/model-lab-integration-map.md`.

## Test

```
python -m unittest discover -s tests -v
```

Questo comando raccoglie i test organizzati in classi. La verifica del progetto comprende anche test raccolti da pytest e una suite separata per il browser. [Risultati e limiti delle prove](STATO-SVILUPPO.md)

## Chiavi e sicurezza

Le chiavi vengono cifrate con DPAPI di Windows, legate al tuo account: il
database non le restituisce mai, la pagina ne vede solo le ultime cifre. Dove
DPAPI non c'e', si usa Fernet (`cryptography`) con una chiave locale; se entrambi i metodi mancano, il programma può salvare valori leggibili tramite base64. Controlla la protezione indicata prima di inserire una chiave.

Il server ascolta unicamente su `127.0.0.1` e ogni chiamata all'API vuole il
token: senza, un'altra scheda del browser potrebbe pilotare i tuoi agenti.

Ascoltare solo su `127.0.0.1` pero' non basta da solo: un sito qualunque puo'
far puntare il proprio dominio a `127.0.0.1` (DNS rebinding) e parlare con
questo server come se fosse in casa. Per questo ogni richiesta, **pagina
compresa**, viene rifiutata con 403 se l'intestazione `Host` non e' `localhost`,
`127.0.0.1` o `::1`. La pagina va protetta quanto l'API perche' e' lei a
contenere il token.

`data/` e' escluso da git: contiene le credenziali e tutte le conversazioni.

## Sviluppo e verifica

python -m pip install -e '.[dev]'
python -m scripts.quality_gate
python -m scripts.benchmark_baseline --output data/quality/baseline.json

Per una verifica offline serve un ambiente che blocchi le connessioni esterne. Alcuni test provano a contattare servizi.


## Contratti versionati (schema 1.0)

Le missioni producono contratti immutabili, tipizzati e JSON, versionati con
`schema_version` 1.0: WorkOrder, Artifact, Evidence, CapabilityLease,
PolicyDecision, ModelDescriptor ed EventEnvelope.

I contratti sono persistiti in SQLite nella stessa base dati del resto
(`contract_records` e `domain_events`), senza chiavi API e senza segreti nei
payload. Le missioni esistenti restano compatibili: ogni missione continua a
funzionare e produce in aggiunta un WorkOrder versionato.

Il quality gate si esegue con:

    python -m scripts.quality_gate
