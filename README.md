# AgentHub

Una plancia per gli agenti: li aggiungi da dove vuoi, ognuno ha la sua chat, e
quando serve li metti nella stessa stanza a discutere fra loro.

Progetto indipendente. Solo libreria standard di Python (3.10+), un file SQLite
sotto `data/`, nessuna dipendenza da installare.

## Avvio

```
Avvia.cmd
```

Apre `http://localhost:8801`. Il token dell'API viene creato al primo avvio,
stampato a video e salvato in `data/token.txt`.

## I tre modi di aggiungere un agente

| Tipo | Come parla | A cosa serve |
|---|---|---|
| `api` | HTTP verso il servizio, in streaming | Anthropic, DeepSeek, OpenRouter, OpenAI, Ollama locale, o qualunque endpoint compatibile |
| `terminal` | processo figlio, prompt sullo standard input | `claude -p`, `ollama run`, un tuo script: qualunque riga di comando |
| `browser` | Playwright su un profilo dove sei gia' connesso | i servizi di cui hai l'abbonamento ma non la chiave |

Il tipo `browser` e' l'unico che chiede qualcosa in piu' (`pip install
playwright` e `playwright install chromium`) ed e' anche il piu' fragile: si
appoggia ai selettori di una pagina che il servizio puo' cambiare quando vuole.

## Ruolo e capacita'

Ogni agente porta quattro cose che finiscono nel suo prompt di sistema, in
questo ordine: il **nome**, il **ruolo** (cosa fa nel gruppo), le **capacita'**
(cosa sa fare, e l'istruzione di dirlo quando gli si chiede altro) e le
**istruzioni permanenti**. Si scrivono nella colonna di destra e valgono sia
nella chat personale sia nella stanza.

## Le due conversazioni

- **Chat personale**: tu e l'agente, con la sua storia. E' dove intervieni
  quando serve.
- **Stanza**: piu' agenti sullo stesso filo. Ognuno riceve la trascrizione con i
  nomi di tutti, sa chi sono gli altri e con quale ruolo, e risponde solo per
  se'. Puo' rivolgersi a un altro con `@nome`. Parlano a turno, nell'ordine in
  cui li hai messi, per il numero di giri che decidi tu: nessuna catena parte da
  sola e il tetto massimo e' 12 turni.

## Dal terminale

```
python -m agenthub.cli agents
python -m agenthub.cli add-key --provider deepseek --secret sk-...
python -m agenthub.cli add --name Dora --kind api --provider deepseek \
    --model deepseek-chat --key <id-chiave> \
    --role "critica le proposte" --cap analisi --cap sicurezza
python -m agenthub.cli say Dora "che rischi vedi qui?"
python -m agenthub.cli room-new "Sala progetto" --member Bruno --member Dora
python -m agenthub.cli room-say "Sala progetto" "partiamo" --turn --rounds 2
```

## Dall'API

Stessa API che usa la pagina. Il token va nell'intestazione `X-Hub-Token`.

```
GET    /api/state                     agenti, stanze, chiavi, totali
GET    /api/agents                    elenco con lo stato di ognuno
POST   /api/agents                    crea
PATCH  /api/agents/<id>               modifica (ruolo, capacita', modello, ...)
DELETE /api/agents/<id>               elimina
POST   /api/agents/<id>/say           {"text": "..."}
POST   /api/credentials               {"provider": "...", "secret": "..."}
POST   /api/rooms                     {"name": "...", "members": ["id", ...]}
PATCH  /api/rooms/<id>                nome, argomento, modalita', membri
POST   /api/rooms/<id>/say            {"text": "...", "thenTurn": true, "rounds": 2}
POST   /api/rooms/<id>/turn           {"rounds": 2, "speakers": ["id", ...]}
POST   /api/rooms/<id>/stop           ferma la stanza
POST   /api/jobs/<id>/stop            ferma una risposta in corso
GET    /api/messages?thread=agent:<id>
GET    /events?token=<token>          flusso SSE: messaggi, pezzi di risposta, stato
```

## Chiavi e sicurezza

Le chiavi vengono cifrate con DPAPI di Windows, legate al tuo account: il
database non le restituisce mai, la pagina ne vede solo le ultime cifre. Dove
DPAPI non c'e', il campo dice chiaramente che sono solo codificate in base64.

Il server ascolta unicamente su `127.0.0.1` e ogni chiamata all'API vuole il
token: senza, un'altra scheda del browser potrebbe pilotare i tuoi agenti.

`data/` e' escluso da git: contiene le credenziali e tutte le conversazioni.
