# Integrazione della ricerca esterna in Ryzhuk OS

Il materiale di ricerca va usato nel repository `volog99/RyzhukOSv` come
riferimento, non come codice da importare alla cieca. Non sono stati copiati
file di terzi e il progetto non richiede nuove dipendenze.

| Area | Parte da riutilizzare | Cosa fare |
| --- | --- | --- |
| Consegne tra agenti | `ryzhuk_os/agent_orchestrator.py`, `agent_message_bus.py`, `agent_inbox.py` | Riutilizzare la posta interna e l'archivio SQLite; consegnare obiettivo, riepilogo, riferimenti, domande aperte e prossimo passo. |
| Compiti e inattività | `ryzhuk_os/work_orders.py`, `agent_lifecycle.py`, `agent_recovery.py` | Provare presa in carico, attività, blocco e ripresa senza duplicare il lavoro. |
| Ciclo di lavoro | `ryzhuk_os/development_workflow.py` | Collegare pianificazione, esecuzione, prove, revisione e approvazione; evitare tentativi infiniti. |
| Modelli locali e online | `ryzhuk_os/local_model_profile.py` e router esistenti | Riutilizzare i profili già presenti e valutare disponibilità, costo e privacy. Non passare rifiuti di sicurezza a un altro modello per eludere controlli. |
| Pannello | Eventi e ordini già registrati | Far vedere chi ha preso in carico il lavoro, cosa manca e dove si trova la prova. |
| Memoria | Archivio di progetto esistente | Migliorare i riferimenti e rendere visibili fonti, date e conflitti, senza un secondo archivio. |

## Primo incremento

- Il coordinatore accetta una consegna soltanto per un ordine esistente,
  verso un altro agente registrato, con almeno un riferimento e il prossimo
  passo. Usa l'obiettivo dell'ordine e la posta interna esistente.
- La conferma è una ricevuta, non cambia l'assegnazione né concede permessi.
  I riferimenti sono dichiarati dal mittente: non garantiscono da soli che il
  risultato sia corretto o che il destinatario abbia accesso all'artefatto.
- Il punto di ripresa conserva i fatti tipizzati e distingue lavoro terminato
  da prossima azione. Non equivale alla prova di riavvio di una missione intera.
- Da completare: mostrare le consegne nel pannello, rendere atomico l'eventuale
  cambio di assegnazione e provarlo con un riavvio reale. Il budget resta nelle
  regole dell'ordine; una ricevuta non autorizza spese.

Riferimenti di studio: [consegne tra agenti in AutoGen](https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/design-patterns/handoffs.html)
e [salvataggio e ripresa in LangGraph](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/checkpointers.mdx).

## Rifinitura del pannello già verificata

Se l’invio in chat non raggiunge il server, la bozza e gli allegati non vengono cancellati. Il campo si svuota solo dopo la risposta del server, senza cancellare testo nuovo scritto mentre aspetta. Verificato con Chromium, un agente locale fittizio e una disconnessione simulata: il secondo invio è riuscito con lo stesso testo.

## Chat su schermo stretto

A 900 px o meno, Elenco, Chat e Scheda si usano nello stesso spazio senza
scorrere in orizzontale. Selezionare un agente dall'elenco riporta alla chat;
passare alla scheda non perde la bozza. Lo spazio di lavoro parte ridotto
solo su schermo stretto e in assenza di una scelta già salvata. Su schermo
largo restano visibili tutte e tre le colonne.

Verificato in Chromium locale a 320, 390, 768, 900, 901 e 1280 px: selezione
di un agente, ritorno alla chat, apertura della scheda, bozza conservata,
pulsante di invio raggiungibile, errore di rete simulato e reinvio riuscito.
Il test usa un agente terminale fittizio e nessun servizio esterno. Questo
collaudo riguarda la chat, non le altre sezioni del pannello.

Riferimenti di progettazione, senza copiare codice o introdurre dipendenze:
[W3C: Reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow) e
[GOV.UK Design System: Layout](https://design-system.service.gov.uk/styles/layout/).

## Presa in carico sicura di un incarico non ancora partito

La ricevuta continua a non assegnare il lavoro. Con l'accettazione esplicita
del destinatario, il motore salva insieme il nuovo assegnatario, l'esito
della proposta e l'avviso al nuovo agente. Controlla che l'ordine sia ancora
alla revisione a cui si riferisce la proposta. Ripetere la stessa accettazione
non invia un secondo avviso. Il passaggio non modifica budget, permessi o
accesso agli allegati. Gli incarichi già in esecuzione non possono essere
trasferiti con questo meccanismo: prima servirà fermarli in sicurezza e
registrare da dove ripartire.

Collaudo locale: 94 test mirati passati. Due connessioni SQLite che tentano di
accettare due proposte concorrenti producono un solo vincitore. Un errore
prima del salvataggio dell'avviso annulla anche il cambio di assegnazione.
Dopo la riapertura dello stesso archivio, l'agente fittizio assegnato esegue
l'incarico una volta sola. Nel test più ampio di questo passaggio c'è ancora
un errore di configurazione preesistente (mancano le fixture di
`test_repository_index_source`), escluso dal conteggio dei test passati.
La presa in carico è disponibile nel motore, non ancora nel pannello.

Riferimento di progettazione: [transazioni SQLite](https://www.sqlite.org/lang_transaction.html).
Nessun file esterno copiato e nessuna nuova dipendenza.

## Consegne nel pannello operativo

In **Organizzazione → Workflow durevole**, il proprietario può creare un
incarico, indicare un suo agente attivo, proporre il passaggio a un secondo
agente e accettarlo o rifiutarlo. La proposta mostra il riferimento e il
prossimo passo. L'accettazione aggiorna l'assegnatario nello stesso archivio;
non avvia un agente. Le decisioni prese dal pannello riportano l'identità
del proprietario nel registro. Gli utenti senza accesso non possono leggere
o modificare gli incarichi operativi da questa API.

Collaudo: 15 test locali passati, inclusi i percorsi HTTP effettivi per
creazione, rifiuto, accettazione ripetuta e isolamento degli agenti. Sintassi
dei cinque script della pagina verificata con Node. Resta la prova visiva
della nuova sezione su desktop e telefono: in questa esecuzione non era
disponibile un eseguibile Chromium locale. Nessuna nuova dipendenza.

## Coda: una sola presa in carico per tentativo

La selezione e la presa in carico ora avvengono insieme in SQLite, anche quando
lavorano processi diversi. Il recupero automatico non rimette in coda un
tentativo che nel frattempo ha inviato un segnale di attività o è già stato
sostituito. Priorità e dati restano nell'archivio esistente.

Collaudo locale: 44 test passati. Sei connessioni concorrenti hanno preso
24 incarichi senza doppioni, nello stesso archivio riaperto. Verificato anche
che una scansione non annulli un segnale di attività più recente. Questo non
dimostra ancora che un'azione esterna già eseguita prima di un arresto sia
ripetibile in sicurezza: per il recupero del lavoro avviato quel caso va
gestito separatamente.

## Riavvio: conserva il risultato e non ripete gli esiti incerti

Il motore operativo registra in SQLite un solo tentativo in corso. Se risulta
già completato, dopo il riavvio restituisce lo stesso risultato. Se il processo
si è fermato prima di salvare l'esito, non rilancia automaticamente l'azione:
mantiene lo stato e richiede una verifica. I vecchi eventi di sola richiesta
non nascondono più il risultato precedente. Da completare: mostrare questo
blocco nel pannello e collegare una ripresa esplicita dopo verifica.

Collaudo locale: 47 test passati. L'agente fittizio è stato chiamato una
sola volta anche riaprendo l'archivio e ripetendo la richiesta. Due connessioni
hanno prenotato un solo tentativo; un esito incerto non è stato rieseguito.
Spunto di progettazione: [risultati e ripetizioni in Temporal](https://docs.temporal.io/activity-definition).
Nessun file esterno copiato e nessuna nuova dipendenza.

## Flusso di lavoro: avanzamento e prove salvati insieme

Il motore salva l'avanzamento dell'ordine, l'evento e il punto di ripresa
in un'unica operazione. Due richieste sulla stessa versione non fanno
avanzare due volte l'ordine. Un nuovo invio con la stessa chiave non
duplica il passaggio; non si può usare quella chiave per un altro ordine.

Collaudo locale: 54 test passati. Il percorso di prova passa da piano a
esecuzione, verifica, revisione e approvazione. Dopo la riapertura dello
stesso archivio, l'ultimo passo resta salvato e il rilascio senza la prova
richiesta è ancora bloccato. Un errore simulato prima del punto di ripresa
annulla anche l'avanzamento e l'evento. Da collegare al pannello senza
trasformare un cambio di stato in un rilascio automatico.

Riferimento per la distinzione tra revisione, stato e rilascio:
[GitHub: protezione dei rami](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).
Nessun file esterno copiato e nessuna nuova dipendenza.

## Verifica dei cambiamenti nel pannello

Nella sezione esistente **Organizzazione → Dogfooding**, il pannello ora
mostra le azioni consentite per lo stato e l'account. Il revisore assegnato
registra il proprio esito; il proprietario registra l'approvazione finale
solo se è diverso dall'autore e ci sono misure con un riferimento al
resoconto. Il pannello non propone più numeri di esempio come se fossero
misure effettuate. I dati sono dichiarati dall'operatore, non verificati o
misurati automaticamente dal pannello. La scheda non crea rami e non
pubblica modifiche in Git.

Collaudo locale: 76 test passati, compreso il percorso HTTP completo con
due account distinti e la verifica che valori mancanti o non confrontabili
non avanzino il flusso. Sintassi dei cinque script verificata con Node.
La prova visiva della nuova scheda resta aperta.

## Selezione dei modelli: dati riservati e tetto di spesa

Il selettore non propone provider remoti per una richiesta riservata o
ristretta: serve un servizio sullo stesso computer che l'ambiente abbia
verificato come isolato. Un indirizzo locale da solo non basta. Un modello
a pagamento senza tariffa confermata non viene autorizzato; il costo
previsto non può superare il budget residuo dell'incarico. Zero non viene
più trattato come budget illimitato. Questo passaggio non aggiunge una
via alternativa per richieste rifiutate.

Collaudo locale: 134 test passati. Nessuna chiamata a modelli o provider;
cataloghi e prezzi di prova erano fittizi. Da collegare al pannello e a
un controllo reale dell'isolamento del servizio locale. Riferimento:
[modalità solo locale di Ollama](https://github.com/ollama/ollama/blob/main/docs/faq.mdx).
Nessun file esterno copiato e nessuna nuova dipendenza.

## Memoria di progetto: provenienza e modifiche concorrenti

La ricerca del pannello mostra anche autore, provenienza e riferimenti già
presenti nell'archivio. Una modifica avanza soltanto se la sua revisione
è ancora quella corrente: controllo, scrittura e aggiornamento dell'indice
avvengono insieme. Anche l'archiviazione dal pannello rifiuta una revisione
superata. In caso di conflitto la scheda mostra la versione salvata senza
sostituire il testo appena scritto. Per confronto, si può caricare la
versione salvata con un'azione esplicita; non c'è fusione automatica.

Prova locale: 73 test passati, incluse due connessioni SQLite che hanno
letto la stessa revisione (una sola scrive), rilettura dopo riapertura e
prove HTTP di provenienza, aggiornamento e archiviazione. Sintassi
JavaScript verificata. La prova visiva su schermo largo e stretto resta
da fare. Nessuna tabella, libreria o codice esterno aggiunti. Il
comportamento di conflitto esplicito prende spunto dalla
[documentazione di CouchDB](https://docs.couchdb.org/en/stable/replication/conflicts.html).

La memoria si può anche cercare per ambito esatto: risultati di progetti
con ID simili e risultati senza ambito non si mescolano. Il filtro vale
con o senza indice testuale e non cambia chi ha accesso ai ricordi.
Da **Nuovo ricordo** si può indicare il riferimento all'incarico o alla
revisione, che riappare nella scheda della memoria. Verifiche: 75 test
mirati e 134 test di regressione in due copie pulite separate. Eseguite
anche le funzioni JavaScript effettive del conflitto con dati e DOM
simulati: la bozza rimane, la versione salvata si carica solo su
richiesta e il testo non è interpretato come HTML. Non è un collaudo
visivo: il browser cloud non ha raggiunto il server locale di prova.

## Tentativo precedente visibile dal pannello

In **Organizzazione → Workflow durevole**, sotto l'incarico operativo,
compare l'ultimo esito di esecuzione registrato. Se il tentativo risulta
avviato ma non concluso, il pannello non lo dichiara bloccato o fallito:
può essere ancora in corso, quindi chiede di controllare l'agente e il
risultato. Un evento successivo non inerente all'esecuzione non nasconde
questo avviso. Vengono restituiti solo stato, posizione e orario, senza
contenuti del risultato. Nessun nuovo pulsante fa ripartire il lavoro.

Collaudo: 56 test locali, compreso il percorso HTTP e i controlli di
accesso, più verifica sintattica dei cinque script inline. Restano da
verificare la ripresa dopo riconciliazione dell'esito con una prova e la
resa in browser.

## Verifica del modello dal pannello, senza invii

Da **Workflow durevole → Consegne tra agenti** si può verificare un modello
candidato per un incarico, senza inviarne il testo o eseguirlo. I nuovi
incarichi del pannello partono come riservati e con tetto di spesa zero.
La riservatezza è salvata sull'incarico e passa alle continuazioni;
il tetto di una continuazione non può superare quello del padre. La
verifica considera anche la spesa già registrata nel registro esistente.
Un controllo sulle autorizzazioni impedisce di consultare il modello di
un incarico assegnato a un agente altrui.

Un tentativo rifiutato o bloccato non viene riproposto a un altro modello.
Senza un servizio locale isolato verificato, per un incarico riservato
non viene indicato un candidato online. La verifica del catalogo, anche
se positiva, **non** verifica che il servizio risponda né abilita una
chiamata: l'esecuzione riservata resta chiusa finché non è possibile
associare la verifica a un esecutore locale effettivo e isolato.

Verifiche: 139 test passati, incluse richieste HTTP di prova, blocco delle
classificazioni e dei tetti non validi, prosecuzione dopo riapertura dello
stesso archivio e stop sui rifiuti. Sintassi di cinque script inline
verificata. Nessun servizio chiamato e nessuna nuova dipendenza. Spunto
per conservare la classificazione del dato lungo il flusso:
[NIST, classificazione delle informazioni](https://csrc.nist.gov/pubs/sp/800/60/v1/r1/final).

## Stato dell'incarico ed esito salvati insieme

L'esecutore governato salva lo stato dell'incarico e il risultato
nella stessa transazione. Finché entrambi non sono salvati, non segna
l'incarico come completato. Se il lavoro ha già risposto ma la scrittura
fallisce, l'esito resta non confermato e il riavvio non ripete l'azione.
Il controllo riguarda l'archivio locale e non rende ripetibile un'azione
esterna senza prova: la riconciliazione manuale rimane da completare.

Collaudo locale: 140 test, inclusa un'interruzione simulata durante la
scrittura dell'esito dopo una singola chiamata a un esecutore fittizio.
Alla riapertura dello stesso archivio l'incarico non risulta completato
e il tentativo non parte una seconda volta. Nessuna libreria aggiunta.
Principio: [transazioni atomiche SQLite](https://www.sqlite.org/transactional.html).

## Ripresa da un risultato effettivamente ricevuto

Quando l'esecutore restituisce un risultato, Ryzhuk OS lo salva prima
di aggiornare lo stato dell'incarico. Se il secondo salvataggio si
interrompe, alla riapertura può completarlo senza richiamare l'esecutore.
In **Workflow durevole → Consegne tra agenti** il proprietario può fare
lo stesso con «Registra il risultato ricevuto». Il pulsante compare solo
se il risultato esiste già in archivio. Una richiesta ripetuta non
avanza due volte, e viene registrato chi l'ha fatto. Se la prima
scrittura non è mai avvenuta, il sistema non può sapere se l'azione
esterna ha avuto effetto: in quel caso non offre un riavvio.

Verifiche: 142 test locali, inclusi errore prima/dopo il salvataggio,
riapertura, tentativi senza autorizzazione e percorso HTTP ripetuto
senza richiamare l'esecutore fittizio. Cinque script inline verificati.
Spunto: [riutilizzo dei risultati registrati in Temporal](https://docs.temporal.io/workflow-definition).
Nessun file copiato e nessuna dipendenza aggiunta.

## Consegna e avvio non si scavalcano

La prenotazione del tentativo e il passaggio dell'incarico a «in corso»
ora si salvano insieme. Se una riassegnazione è stata già registrata,
un esecutore che aveva letto la revisione precedente non parte.
Se invece l'avvio è già prenotato, non resta uno spazio in cui passare
l'incarico a un altro agente come se non fosse partito. Un errore
temporaneo dell'adattatore senza esito confermato non autorizza un
nuovo invio.

Collaudo: 144 test locali, inclusi riassegnazione da una seconda
connessione, rifiuto della revisione superata e ripartenza sicura
dopo un guasto di scrittura avvenuto **prima** dell'esecuzione.
Nessuna nuova dipendenza.
Verificati inoltre 6 test diretti di worker e regole di ripresa.

## Chat: conferma persa senza un secondo invio

La chat può ripetere lo stesso invio se manca la risposta del server,
senza avviare un secondo turno. La chiave resta uguale finché la pagina
è aperta e non cambiano destinatario, testo, allegati o opzioni. Il server
riconosce la richiesta per account e destinazione, anche dopo aver
riaperto il database; non salva una copia del testo nella ricevuta.
Vale per conversazioni con un agente, stanze e Direttore.

La bozza sparisce soltanto quando il server conferma l'accettazione.
Se l'invio era stato prenotato ma non si sa come sia finito, la chat
invita a controllare la cronologia: non rilancia il lavoro e non lo
dichiara consegnato. Il meccanismo non promette di recuperare una
bozza dopo aver chiuso o ricaricato la pagina.

Verificati invii concorrenti e duplicati su HTTP, riapertura dello
stesso archivio, unico avvio del turno in stanza e JavaScript della
bozza con risposta persa in ambiente simulato. Il collaudo visivo
resta separato. Principio di riferimento:
[richieste con chiavi di ripetizione](https://docs.stripe.com/api/idempotent_requests).
Nessun file copiato e nessuna dipendenza aggiunta.

## I candidati locali vengono dall'inventario, non da una lista finta

Per gli incarichi pubblici o interni, l'anteprima consulta la lista modelli
di Ollama sullo stesso computer, senza inviare obiettivi o richieste di
generazione. Valuta solo tag presenti nell'inventario, con un profilo
abilitato e adatto al ruolo, rispettando il contesto dichiarato.
Non usa proxy o reindirizzamenti. La presenza nell'inventario non attesta
l'isolamento: l'anteprima degli incarichi riservati non usa questo
elenco e resta bloccata senza una verifica distinta.

149 prove locali passate, incluso il percorso HTTP con inventario
fittizio e il rifiuto dei profili disabilitati o indicati come remoti.
Sintassi dei cinque script verificata. Non è stato provato un servizio
Ollama del proprietario e non è stata effettuata generazione. Riferimento:
[API di inventario Ollama](https://docs.ollama.com/api/tags).
Nessuna nuova dipendenza.

## Fonti della memoria negli incarichi

In **Consegne tra agenti → Trova una fonte nella memoria del progetto**,
il proprietario può cercare una nota del progetto locale dell'incarico.
La scheda mostra titolo, autore, provenienza e un riferimento con revisione
che si può riportare nella consegna: se la nota viene modificata, il nuovo
risultato ha una revisione diversa. Il riferimento identifica la revisione
consultata, ma non crea un archivio storico delle note. La ricerca non
allega il testo della nota, non lo manda a un modello e non avvia agenti.
Non si possono consultare fonti di altri progetti o altri livelli da questa
scheda. Riutilizza la memoria esistente senza codice esterno o dipendenze.

Verifica locale: 221 test passati. La prova HTTP verifica provenienza,
autorizzazioni, isolamento tra livelli e progetti, revisione dopo la
riapertura e assenza del testo nel risultato. Verificato anche lo script
del pannello con un DOM di prova: una ricerca vecchia non sostituisce
quella corrente. Questa seconda prova non è un collaudo grafico.

## Cronologia più leggibile e risposte tardive

La scheda **Workflow durevole** distingue un errore di rete da un elenco
vuoto e presenta l'ultimo stato salvato e gli ultimi passaggi in italiano.
I passaggi mostrano autore, data e motivo quando sono disponibili. Cambiare
ordine cancella il risultato precedente: una risposta in ritardo non lo
riporta in vista. Anche il caricamento della verifica dei cambiamenti
rispetta la chiusura del pannello. Queste viste non avviano né ripetono
il lavoro. La prova dello script riproduce risposte fuori ordine e un
errore del server senza richiedere nuove dipendenze; non sostituisce
il collaudo grafico.

Verifica locale: 222 test passati e sintassi controllata per tutti e
cinque gli script inclusi nella pagina.

## Stima modello senza avvisi o avvio

La verifica nel pannello indica il costo stimato, se è disponibile, e
distingue un candidato da una richiesta che avrebbe bisogno di
approvazione. La verifica non crea avvisi nella posta degli agenti, non
scrive nel tracciato del lavoro, non invia il contenuto e non cambia lo
stato dell'incarico. Cambiare incarico o tipo di lavoro cancella la
stima precedente senza farla ricomparire se arriva una risposta tardiva.
La rotta legacy di invio non accetta ordini assegnati ad agenti di un
altro proprietario. Restano distinti la stima e l'avvio reale.

Verifica locale: 224 test passati. La prova HTTP confronta posta,
tracciato, spesa e stato prima e dopo due stime che richiederebbero
approvazione e una consentita, usando un catalogo di prova e senza
chiamare servizi esterni.

La cronologia e la verifica dei cambiamenti mostrano il motivo restituito
dal server, come testo, e distinguono esplicitamente il server
irraggiungibile. Aggiunta al collaudo browser esistente una prova della
cronologia con tastiera, testo lungo e tre larghezze (320, 390, 1280 px).
Il test è stato individuato ma non eseguito: su questo ambiente il
binario Chromium manca. Il test locale dello script per errore
temporaneo, permesso negato e server irraggiungibile è passato.

## Avvio della plancia e registro delle rotte

Su Windows `Avvia.cmd` delega l'apertura della plancia al server: avviene
solo dopo che il programma ha preso la porta e ha completato l'avvio dei
servizi. Se la porta è occupata, non avvia un secondo gruppo di servizi e
non apre la pagina di un altro programma. La finestra del launcher resta
aperta in caso di errore. L'indirizzo `localhost` resta lo stesso per non
perdere le preferenze che il browser conserva per quell'indirizzo. La
guida raccomanda Python 3.12 senza dichiarare non supportate versioni
che non sono state collaudate in questo passaggio.

Verificati 226 test locali più due controlli di avvio eseguiti direttamente.
Una prova riceve la vera pagina HTTP sulla porta scelta dal sistema; una
seconda occupa la porta e verifica che non partano browser o servizi.
Il file `.cmd` non è stato eseguito su Windows. Il registro delle rotte
include ora i cinque percorsi delle consegne e delle fonti: il controllo
dedicato verifica 63 contratti su 63 e 308 rotte su 308.

## Prima assegnazione e posta interna, insieme

Alla creazione di un incarico già assegnato, l'ordine e il messaggio per
l'agente vengono salvati insieme. Lo stesso vale se cambia l'assegnazione
ordinaria. Se la posta non si salva, la creazione o la modifica viene
annullata: niente ordini senza notifica e niente notifiche per ordini
inesistenti. Chi osserva le notifiche viene avvisato solo dopo il
salvataggio, quando l'ordine è già visibile anche da un'altra connessione.
La creazione non avvia il lavoro. Rimane distinto il caso di una risposta
HTTP persa dopo che la creazione è già riuscita.

Verifica locale: 238 test mirati passati. Due prove interrompono il
salvataggio della posta e verificano l'annullamento della creazione o
della modifica, senza residui nella posta o nella cronologia.

## Regresso degli allegati verificato con l'invio effettivo

Il controllo della chat non si basa più sul numero di occorrenze della
parola `attachments` nel sorgente, che era cambiato riunendo i payload.
Il test HTTP invia un allegato senza testo e poi ripete lo stesso invio.
Controlla nella cronologia che esistano un solo messaggio e un solo
allegato. Passati i 12 test delle rotte e dello script interessati.

La verifica ampia della bozza precedente è arrivata a 2.878 test
(3 fallimenti, 22 errori, 148 saltati). Fra gli errori ci sono moduli
che non si importano senza pytest e test con punti di simulazione
non più presenti. Non è un collaudo completo riuscito. Il problema del
controllo degli allegati è stato corretto con la prova sopra.

## Nuovi incarichi: riprovare dopo una risposta persa

**Crea un incarico** riusa l'identificatore dell'ultimo invio se
il modulo è rimasto uguale e la pagina è ancora aperta. Il server salva
la ricevuta, l'ordine e la notifica nella stessa transazione. Ricevere
lo stesso invio contemporaneamente o dopo un riavvio mostra l'ordine
già registrato senza un'altra notifica. Se si riusa la stessa chiave
con dati diversi, il server segnala il conflitto. Se la ricevuta non
si salva, niente resta a metà e si può riprovare con la stessa chiave.
Non è una protezione per chi ricarica la pagina o invia una nuova
creazione. La protezione riguarda la creazione, non l'invio delle
proposte di consegna.

Verifica locale: 241 test mirati passati, inclusi HTTP e prova dello
script del pannello. Verificati invii simultanei, riapertura dello
stesso archivio, variazione dei dati e guasto durante la scrittura
della ricevuta. Registro: 308 rotte su 308.

## Anche una proposta di consegna si può ritentare

Se la risposta non arriva, **Proponi consegna** riusa l'identificatore
dell'ultimo invio con gli stessi campi. Una ripetizione per lo stesso
incarico restituisce la proposta già registrata: non la riapre se nel
frattempo è stata accettata. Una proposta nuova deve ancora corrispondere
alla revisione e allo stato attuali dell'incarico; non cambia
l'assegnazione né avvia un agente. Restano necessari i permessi
dell'operatore e la titolarità sugli agenti. Gli identificatori del
modulo di creazione e di proposta restano separati. Dopo aver ricaricato
la pagina, aprire la cronologia prima di inviare di nuovo.

Verifica locale: 242 test mirati passati. Una prova HTTP fa partire due
proposte simultanee e ripete l'invio dopo accettazione e riapertura
dell'archivio: una sola proposta, stesso identificatore, nessuna
riapertura. La prova dello script conferma che i due moduli non si
scambiano gli identificatori.

## Inventario Ollama: lettura locale con limiti

Per l'anteprima dei modelli, Ryzhuk OS legge solo `GET /api/tags` sul
computer locale. Non segue reindirizzamenti, non usa i proxy configurati
nell'ambiente e scarta risposte compresse, troppo grandi o malformate.
La lettura non manda testo dell'incarico né genera risposte; non dimostra
che il servizio Ollama sia isolato. I profili disabilitati e i modelli
segnalati come remoti restano esclusi.

Verifica locale: 270 test mirati passati, compresa una prova HTTP contro
un servizio di inventario fittizio, non un modello. La prova verifica
che l'unico percorso richiesto sia `/api/tags`, anche quando il servizio
risponde con un reindirizzamento o un elenco troppo grande.

## Verifica dei cambiamenti legata alla scheda letta

Revisione, misure e approvazione si applicano alla versione della scheda
che l'operatore ha letto. Se un'altra sessione la aggiorna, il primo invio
mostra il conflitto e il pulsante **Rileggi le schede**, senza salvare
l'azione precedente o ripeterla da solo. I permessi verificati prima del
salvataggio valgono per la stessa versione, anche per i client che non
inviano la revisione esplicitamente.

Verifica locale: 273 test mirati passati. La prova HTTP controlla sia
una scheda vecchia, sia una scrittura concorrente dopo il controllo
dei permessi. Una seconda prova collega creazione, consegna accettata,
esecuzione fittizia, riapertura dello stesso archivio e registrazione
del risultato dal pannello: un solo avvio, nessuna ripetizione del
lavoro. Non è una prova con un modello reale.

## Cronologia: solo i dati che servono al pannello

La cronologia operativa è disponibile al proprietario. Il pannello
chiede un riepilogo con stato, data, passaggi e motivo; non scarica i
risultati salvati, i riferimenti di prova grezzi o la coda degli errori.
La vista completa dell'API resta disponibile al proprietario.
L'elenco dei contratti e la relativa scheda nascondono gli ordini
classificati riservati o strettamente riservati agli altri account.

Verifica locale: 275 test mirati passati. Le prove HTTP controllano
l'accesso con due identità e verificano che dati del risultato e prove
grezze non arrivino nel riepilogo, senza togliere la lettura completa
al proprietario. Registro delle rotte: 308 su 308.

## La verifica non cancella una proposta ancora da inviare

Se registri un passaggio su un'altra scheda, il testo di una nuova
proposta rimane nei campi anche se la prima rilettura fallisce.
La rilettura non invia la bozza. In caso di conflitto o risposta
mancante, occorre rileggere lo stato prima di tentare un nuovo invio.
La bozza resta solo in questo pannello aperto, non nel database o dopo
la chiusura della pagina.
Riferimento di progettazione: [GOV.UK Design System: conservare i valori
inseriti in caso di errore](https://design-system.service.gov.uk/components/error-message/).
Nessun codice esterno riutilizzato.

Verifica locale: 276 test mirati passati e cinque controlli di sintassi
JavaScript. La prova dello script simula un salvataggio, una rilettura
fallita e il ripristino senza un secondo invio; non è un test grafico.

## Interruzione di un processo durante il salvataggio

Il collaudo esegue un agente fittizio in un processo separato che
si arresta durante la scrittura SQLite, senza chiudere l'archivio
in modo ordinato. Aprendo lo stesso archivio da un altro processo,
un risultato già ricevuto viene registrato senza eseguire di nuovo
l'incarico. Se manca la ricevuta, l'esito resta incerto e il sistema
non ripete l'azione. In entrambi i casi il finto agente lascia una
sola traccia. Non sono stati usati modelli o servizi a pagamento.

Verifica locale: 277 test mirati passati, compresi entrambi i casi
di interruzione. Il registro contiene 63 contratti e 308 rotte coerenti.

## Confronto della suite con main

Nello stesso ambiente, con la stessa configurazione e senza Chromium,
la suite estesa su main (4b10c44) ha 2 fallimenti, 21 errori e 147
test saltati su 2831 voci; la bozza prima del nuovo test di interruzione
(cdb4e33) ha 1 fallimento, 22 errori e 148 test saltati su 2890 voci.
Il controllo statico sugli allegati non fallisce più nella bozza.
Il solo errore aggiuntivo era l'importazione della suite delle consegne:
richiedeva pytest, assente in questo ambiente. I sei test di consegna
ora usano unittest e passano, compresi conflitto tra connessioni e
annullamento dopo un errore nello scrivere la notifica. Sono separati
dai 277 test mirati riportati sopra.

Rimangono il caso preesistente sull'insieme di frasi per gli embedding,
tre prove A2A/eventi con mock preesistenti e i moduli che richiedono
pytest. La suite completa non è verde in questo ambiente. I collaudi
grafici della nuova plancia, l'avvio nativo Windows e Ollama reale
non sono sostituiti da questo confronto.

## Verifiche riallineate senza cambiare il codice operativo

I test di notifiche e messaggi A2A osservano l'interfaccia di trasporto
che il codice usa davvero: verificano i dati e la firma su risposte finte.
Non fanno richieste esterne e non modificano i controlli di rete.
Due estratti del set per la ricerca semantica puntano ora alla guida
corrente; identificatori, domande e collegamenti restano invariati.
Cambia l'impronta del set: i vecchi risultati non certificano la nuova
versione e qui non è stato eseguito alcun modello di embedding reale.

Suite estesa, stessa configurazione del confronto precedente: 2.896
voci, 2.730 passate, 148 saltate e 18 errori di importazione perché
manca pytest, tutti presenti anche su main. Zero errori di asserzione.
Restano da collaudare la nuova plancia in Chromium, l'avvio su Windows
e un Ollama reale. Non è il via libera all'integrazione in main.

## Dalla fonte di memoria alla bozza di consegna

In **Workflow durevole → Consegne tra agenti**, puoi usare un
riferimento trovato nella memoria senza copiarlo a mano. Il pulsante
compila solo il riferimento nella bozza dello stesso incarico, senza
inviare nulla e senza sostituire un riferimento già scritto. Il cambio
di incarico rimuove il riferimento inserito automaticamente, non un
nuovo valore digitato. La proposta salvata contiene il riferimento con
la sua revisione, non il testo della nota.

Verifica: 284 test mirati passati e cinque controlli di sintassi
JavaScript. La prova dello script controlla l'ordine selezionato,
le risposte di ricerca vecchie, il testo già scritto e l'assenza di
invio automatico. La prova HTTP salva la proposta e la rilegge senza
esporre il testo. Non sostituisce il collaudo grafico.

## Una proposta vale per l'incarico letto nel pannello

La proposta porta la revisione visualizzata insieme all'assegnatario.
Se nel frattempo l'incarico è cambiato o è partito, il server non
pubblica una consegna riferita al nuovo stato. L'operatore deve
riaprire il pannello e verificare. In caso di risposta persa, ripetere
lo stesso invio è ancora sicuro anche dopo accettazione: recupera la
ricevuta originale. La stessa chiave con una revisione diversa non
può essere usata per riaprire o sostituire la proposta. I client
precedenti possono omettere il campo; il loro controllo usa la
revisione letta dal server all'inizio della richiesta.

Verifica: 285 test mirati passati, sintassi dei cinque script e
registro di 308 rotte controllati. Le prove HTTP coprono scheda
superata, formati non validi, uso della versione corrente, doppio
invio e riapertura dello stesso archivio.

## Rilettura dell'incarico senza perdere la bozza

Dopo un conflitto, il pulsante **Rileggi l’incarico** aggiorna
solo l'incarico selezionato e la lista dei destinatari. Non invia
la proposta. Riepilogo, riferimento e prossimo passo restano nel
modulo aperto, anche se l'incarico non è più disponibile. Se il
destinatario precedente non è più valido, il campo resta vuoto:
occorre sceglierlo prima di un nuovo invio.

Verifica: 286 test mirati passati e cinque controlli di sintassi
JavaScript. La prova dello script controlla dove va la risposta
dopo un cambio di selezione e verifica che la rilettura faccia
solo richieste GET; non è un collaudo grafico.

## Il collaudo grafico saltato non vale come successo

Il comando del collaudo segnala quando non passa nessuna prova.
Per il controllo di rilascio, `--require-pass` esce con errore anche
se Chromium è assente e tutte le prove vengono saltate. Il controllo
ordinario mantiene il browser facoltativo e non aggiunge dipendenze.

Il caso mirato verifica il modulo di consegna a 320, 390 e 1280 px,
la conservazione dei campi, la tastiera e la revisione inviata.
Usa il pannello nel browser con risposte HTTP di prova, senza avviare
agenti o modelli. Dalla radice del progetto, su una macchina con
Chromium e Playwright già disponibili:

```text
python -m scripts.run_browser_suite --require-pass --suite tests.test_guscio_browser.TestGuscioNelBrowser.test_handoff_draft_remains_usable_at_phone_and_desktop_widths --dump-file data/browser-hang.txt
```

Verifica: 301 test mirati passati, compresi quelli del comando di
collaudo. Qui la prova grafica è stata saltata: il comando obbligatorio
ha restituito un errore, come previsto. Il collaudo visivo resta aperto.

## Perché l'anteprima non trova un modello locale

Il pannello distingue assenza di profili attivi, profili illeggibili,
elenco non raggiunto, risposta non valida e risposta valida senza
modelli compatibili. Il rilevamento è unicamente la lettura locale
di [GET /api/tags](https://docs.ollama.com/api/tags). Non invia il
contenuto dell'incarico, non considera riuscita una generazione e
non certifica l'isolamento. Per ordini riservati il pannello non
chiede l'elenco e non abilita un ripiego online.

Verifica: 302 test mirati passati, cinque script controllati e
308 rotte nel registro. Provati i diversi risultati con un servizio
finto e il mancato accesso all'inventario per ordini riservati.
Ollama reale e collaudo grafico restano aperti.

## Avvio Windows: un solo server per porta

Il server della plancia non chiede più a Windows di riusare una porta
occupata. Se la versione di Python espone l'opzione di uso esclusivo,
la imposta prima di aprire il socket. Su Linux non cambia il modo
in cui la porta viene riutilizzata dopo un arresto. Riferimento:
[Microsoft Learn, uso esclusivo di una porta](https://learn.microsoft.com/it-it/windows/win32/winsock/so-exclusiveaddruse).

Verifica: 304 test mirati passati più due prove di avvio separate.
Su Linux due istanze non hanno potuto aprire la stessa porta;
il comando reale di avvio, in una copia isolata, ha servito
la plancia su loopback. La configurazione Winsock è provata
con un socket finto. Non è stato eseguito `Avvia.cmd` su Windows.

## Stato per area e prove da ripetere

Stato del codice al commit `dfe54c8`. Gli incrementi precedenti
sopra descrivono verifiche storiche, non il collaudo di questo commit.

| Area | Risultato verificato | Limite della prova |
| --- | --- | --- |
| Consegne | Ricevuta distinta dal passaggio. Rifiuto e accettazione provati via HTTP. Una vecchia scheda non cambia l'assegnazione; una seconda richiesta identica non duplica l'avviso. | La prova con browser aggiornato resta aperta. |
| Ripresa | In una copia isolata, dopo l'arresto del processo un risultato già registrato si recupera senza richiamare l'agente finto; un esito incerto non riparte. | Non garantisce che una qualsiasi azione esterna possa essere ripetuta. |
| Ciclo di lavoro | Ogni avanzamento è salvato con le relative prove; una scheda superata non sovrascrive quella corrente. | La prova registra misure dichiarate, non fa una misurazione reale né pubblica il risultato. |
| Modelli | Anteprima HTTP con budget, disponibilità e casi riservati; nessuna chiamata a un modello e nessun ripiego online per i dati protetti. | Inventario finto. Generazione con Ollama reale e isolamento offline non provati. |
| Pannello | Chat provata in Chromium su una revisione precedente. Nella bozza corrente, provati via HTTP i dati e in Node gli script di cronologia e consegna. | Non equivale al collaudo grafico corrente; resta anche l'avvio nativo su Windows. |
| Memoria di progetto | Fonte, revisione, conflitti e ambito verificati in SQLite. I riferimenti nel contesto restano nel progetto esatto; il cambio di assegnatario si vede alla richiesta successiva. | Il pannello inserisce il riferimento nella bozza, non il testo della nota. Nessuna iniezione automatica nei modelli. |

Il contesto temporaneo si riusa solo per lo stesso agente e la stessa
richiesta, compresi riferimenti e limite di risposta. Per gli incarichi
si legge prima la versione corrente. Una fonte temporaneamente
indisponibile non viene ricordata come risposta valida. Non si aggiunge
un archivio e non si modificano i permessi.

Per ripetere la verifica di integrazione più vicina ai sei percorsi, senza
browser e senza provider reali, dalla radice di una copia isolata:

```text
python -m unittest tests.test_handoff_http tests.test_handoff_integration tests.test_governed_execution_resume tests.test_workflow_panel tests.test_workflow_atomic_step tests.test_governed_model_limits tests.test_context_request_cache tests.test_memory_routes -v
python -m scripts.verify_contract_registry
```

Su `dfe54c8` passano 77 prove di questo gruppo e il registro
conferma 63 contratti e 308 rotte.

## Collaudi mancanti prima di integrare in main

Registrare il commit effettivamente provato, sistema e versione di Python,
comando, risultato osservato e motivo di ogni prova saltata. Usare una copia
di prova con archivio nuovo, senza account, token o dati reali. Una prova
saltata non è un via libera e una prova su un commit vecchio va ripetuta
se sono cambiati i file coinvolti.

1. **Pannello in Chromium.** Eseguire i due casi separatamente: uno verifica
   la cronologia, l'altro la bozza di consegna. Devono passare entrambi.
   Verificare anche a vista i campi, i messaggi di errore e il percorso
   da tastiera a 320, 390 e 1280 px. Le risposte finte del browser isolano
   la grafica: non sostituiscono le prove del salvataggio e del riavvio.

   ```text
   python -m scripts.run_browser_suite --require-pass --suite tests.test_guscio_browser.TestGuscioNelBrowser.test_work_order_history_is_usable_at_phone_and_desktop_widths --dump-file data/browser-history-hang.txt
   python -m scripts.run_browser_suite --require-pass --suite tests.test_guscio_browser.TestGuscioNelBrowser.test_handoff_draft_remains_usable_at_phone_and_desktop_widths --dump-file data/browser-handoff-hang.txt
   ```

2. **Avvio su Windows.** Nella copia di prova con Python 3.12 e le dipendenze
   già previste dal progetto, eseguire
   `python -m unittest tests.test_server_startup.ServerLaunchTests -v`.
   Poi aprire `Avvia.cmd` e verificare che la plancia compaia nel browser.
   Lasciando la prima istanza aperta, lanciare una seconda volta: deve
   mostrare l'errore di porta occupata, non aprire una nuova scheda e non
   interrompere la prima. Fermare la propria prima istanza, quindi
   verificare che la plancia si apra di nuovo. Non fermare servizi
   estranei se la porta risulta già occupata prima della prova.

3. **Ollama reale e isolamento.** Con un modello di prova già presente
   su una macchina autorizzata, confrontare quello che la plancia mostra
   con l'inventario locale; usare un testo dimostrativo non riservato
   per verificare separatamente una risposta del motore locale.
   Ripetere l'anteprima a servizio spento: la plancia deve indicare che
   non raggiunge l'elenco, senza far partire un modello. La porta locale
   e una risposta corretta non certificano l'isolamento. Per dati
   riservati, verificare la configurazione offline indipendentemente
   e lasciare bloccata l'esecuzione se non si può dimostrarla. Non
   provare con dati privati e non abilitare ripieghi online.

Le prove d'integrazione HTTP e di interruzione del processo coprono il
motore, con agenti finti e senza servizi a pagamento. Sono necessarie
anche dopo i tre collaudi, in particolare per dimostrare che l'accettazione
cambia assegnatario e un risultato già registrato non causa un nuovo invio.

## La conferma resta visibile se l'aggiornamento non riesce

Dopo un salvataggio confermato, un errore nel leggere di nuovo l'elenco
non cancella la conferma. **Rileggi le consegne** ripete soltanto la
lettura: non invia di nuovo, non assegna e non avvia incarichi. Il messaggio
distingue l'esito del salvataggio dall'errore nel caricare l'elenco.
Il messaggio usa la tecnica [W3C per il ruolo di stato](https://www.w3.org/WAI/WCAG21/Techniques/aria/ARIA22).

Verifica: 314 test mirati e cinque controlli di sintassi JavaScript.
La prova dello script controlla letture fallite, risposta incompleta,
conferma conservata e assenza di un nuovo invio. La verifica in Chromium
e con tecnologie assistive resta aperta.

Mentre un salvataggio delle consegne attende risposta, lo stesso pannello
non invia un'altra azione, neppure da un modulo diverso. Non la mette in
coda: dopo la risposta bisogna avviarla esplicitamente. La prova dello
script controlla entrambi i moduli. Passati 314 test mirati e cinque
controlli di sintassi; nessun nuovo collaudo grafico.

## Consegne attraverso il server reale su Linux

Sul commit `1f63907`, il comando `python -m ryzhuk_os.server` è stato
avviato tre volte sulla stessa copia temporanea, con una porta locale e
un nuovo archivio SQLite. Verifica tramite HTTP, non dentro un browser:

1. Il server ha servito la pagina con il pannello delle consegne e ha
   negato la lettura delle consegne senza accesso. Creati due agenti di
   prova, un incarico e una proposta. Dopo il rifiuto, una seconda
   proposta è rimasta da decidere.
2. Al primo riavvio erano visibili l'assegnatario originale e la proposta
   da decidere. L'accettazione ha cambiato l'assegnatario lasciando
   l'incarico nello stato **Da avviare**.
3. Al secondo riavvio, ripetere l'accettazione ha dato lo stesso esito.
   L'elenco mostrava un solo incarico e le due decisioni distinte.

Nessun agente o modello è stato avviato; le connessioni in uscita del
server erano bloccate. Non è una prova di esecuzione dell'incarico, del
comportamento grafico o dell'avvio su Windows.

Per ripetere la prova su Linux, dalla radice del progetto con Python 3.12:

```text
python -m scripts.check_handoff_restart
```

Il comando crea e rimuove una copia temporanea dei soli file necessari.
Non usa il tuo archivio, non apre il browser e non invia il contenuto
a servizi o modelli. Un errore restituisce un codice diverso da zero.

## La bozza di un nuovo incarico resta durante la rilettura

Se aggiorni le consegne dopo aver salvato un'altra azione, il modulo
**Crea un incarico** conserva i campi non ancora inviati, anche dopo una
rilettura fallita. Se l'agente selezionato non è più attivo ma ce ne
sono altri, il campo resta vuoto invece di sceglierne un altro. Un
incarico appena registrato non torna come bozza se i campi sono
rimasti uguali. Tutto resta nella stessa pagina, senza invii automatici.

Verifica: 78 prove nelle aree coinvolte, cinque controlli di sintassi
JavaScript e prova di riavvio del server Linux. La tenuta dei campi
è provata nello script, non in Chromium.
