# [TASK DEEPSEEK: ryzhuk_os.licenza]

## 0. IDENTIFICATIVO E STATO DI PARTENZA

* **Incarico**: 02 — piani e chiavi di attivazione.
* **Base**: cartella `Ryzhuk OS` al 21/09/2026, versione 1.8.0 (`pyproject.toml`),
  357 test verdi. Letta e verificata dall'architetto su quella base.
* **Gia' presenti e da NON riscrivere**: `LICENSE`, `THIRD_PARTY_NOTICES.md`, i
  campi `license` / `license-files` in `pyproject.toml`.
* **Prerequisito per distribuire, non per questo lavoro**: i difetti della 1.8
  segnalati nella revisione del 21/09 (primo avvio che fallisce senza `httpx`,
  versione incoerente, moduli non collegati, test di `desktop.py` mancanti).

## 1. SCOPO

Il programma si scarica gratis e funziona in una versione limitata; una chiave
acquistata su Lemon Squeezy (abbonamento o acquisto singolo) sblocca il piano
Pro o Business. Tutto quello che un piano non consente viene spento **dal
pannello e dal Gate che esistono gia'**, con il motivo scritto, non da controlli
sparsi.

## 2. MAPPA DI RIFERIMENTO FILE

* **Target Create**
  * `ryzhuk_os/licenza.py` — piani, stato, verifica, backend. (nuovo)
* **Target Edit** (tutti **confermati**)
  * `ryzhuk_os/permissions.py` — `state()` e `panel()`: una capacita' fuori piano
    e' `off`, con `lockedBy` e `why`.
  * `ryzhuk_os/store.py` — `add_agent()`, `add_room()`: chiamano un gancio
    `self.limit_hook` prima di inserire.
  * `ryzhuk_os/server.py` — rotte `/api/licenza*`; `402` sulle funzioni fuori
    piano; il filo di verifica periodica accanto a `WATCHER` e `SCHEDULER`;
    `licenza` dentro `snapshot()`.
  * `ryzhuk_os/hub.py` — `backup_for()` restituisce `None` se il piano non ha
    `riserva`.
  * `ryzhuk_os/schedule.py` — `Scheduler.fire()` controlla la funzione `orari`
    e scrive il motivo in `lastWhy`.
  * `ryzhuk_os/alerts.py` — webhook e ntfy solo con `avvisi_esterni`.
  * `ryzhuk_os/mission.py` — `_create_agent()` trasforma `LimiteRaggiunto` in
    `"errore: ..."` leggibile dal capo.
  * `ryzhuk_os/cli.py` — comandi `license`, `activate`, `deactivate`.
  * `ryzhuk_os/web/index.html` — scheda «Licenza» nel pannello, chip del piano
    in testata, lucchetti.
  * `tests/test_ryzhuk_os.py` — classi nuove (vedi §7).
* **Moduli correlati da leggere prima** (non modificare)
  * `ryzhuk_os/gate.py` — `Gate.check()`, `Denied`.
  * `ryzhuk_os/store.py` — `seal()` / `unseal()` per cifrare la chiave,
    `setting()` / `set_setting()` per lo stato.
  * `ryzhuk_os/alerts.py` — `notify()` per avvisare quando il piano scade.

## 3. CONTRATTI DI INTERFACCIA E FLUSSO DATI

### 3.1 I piani sono dati, in un posto solo

```python
PIANI: dict[str, dict] = {
    "free": {
        "nome": "Free",
        "capacita": {"rispondere", "memoria", "memoria_scrittura",
                     "compattazione", "cache", "stanze", "compiti"},
        "funzioni": {"ricerca", "allegati"},
        "limiti": {"agenti": 3, "stanze": 1},
    },
    "pro": {
        "nome": "Pro",
        "capacita": TUTTE,         # ogni chiave di permissions.CAPABILITIES
        "funzioni": TUTTE_LE_FUNZIONI,
        "limiti": {},              # nessun limite
    },
    "business": {                  # oggi = Pro; le postazioni le conta Lemon Squeezy
        "nome": "Business", "capacita": TUTTE,
        "funzioni": TUTTE_LE_FUNZIONI, "limiti": {},
    },
}
FUNZIONI = ("ricerca", "allegati", "orari", "confronto", "valuta", "dataset",
            "avvisi_esterni", "riserva")
ORDINE = ("free", "pro", "business")
```

Chi vuole cambiare cosa e' gratis tocca **solo** questa tabella.

### 3.2 Configurazione del negozio (segnaposto dichiarati)

```python
NEGOZIO = {
    "store_id": 0,                      # DA COMPLETARE dal pannello Lemon Squeezy
    "product_id": 0,                    # DA COMPLETARE
    "varianti": {                       # variant_id -> piano. DA COMPLETARE
        # 111111: "pro", 222222: "pro", 333333: "business",
    },
    "acquista": "https://DA-COMPLETARE",   # pagina di acquisto
}
VERIFICA_OGNI = 72 * 3600      # secondi fra due verifiche in rete
TOLLERANZA = 14 * 86400        # quanto si resta sul piano pagato senza rete
```

Con `store_id == 0` il programma resta Free e il pannello dice
«negozio non configurato»: mai un piano pagato per errore di configurazione.

### 3.3 Il backend

```python
class Risposta(TypedDict):
    ok: bool                 # activated / valid
    errore: str              # messaggio di Lemon Squeezy o di rete, "" se ok
    stato: str               # license_key.status: active, expired, disabled, inactive
    istanza: str             # instance.id
    scadenza: str | None     # license_key.expires_at
    store_id: int
    product_id: int
    variant_id: int | None   # SOLO da validate: activate non lo restituisce
    rete: bool               # False se il servizio non e' stato raggiunto

class Backend(Protocol):
    def attiva(self, chiave: str, nome_istanza: str) -> Risposta: ...
    def verifica(self, chiave: str, istanza: str) -> Risposta: ...
    def disattiva(self, chiave: str, istanza: str) -> Risposta: ...

class LemonSqueezy:
    """POST https://api.lemonsqueezy.com/v1/licenses/{activate,validate,deactivate}
    Intestazione Accept: application/json, corpo form-encoded:
      activate:   license_key, instance_name
      validate:   license_key, instance_id
      deactivate: license_key, instance_id
    Nessuna chiave API. Timeout 15 s. Un errore di rete da' rete=False,
    mai un'eccezione verso l'alto."""
```

Verificato sulla documentazione ufficiale: indirizzi, parametri, campi della
risposta, messaggio di limite raggiunto (*"This license key has reached the
activation limit."*). **Da verificare con una chiave in modalita' test**:
che il corpo form-encoded sia accettato cosi' com'e'.

### 3.4 Lo stato e le funzioni pubbliche

```python
def stato(store) -> dict:
    """Solo lettura, nessuna rete. Sempre un dict completo:
    {"piano": "free|pro|business", "nome": "...", "chiave": "••••ABCD" | "",
     "scadenza": iso|None, "verificataIl": float|0, "validaFino": float|0,
     "motivo": "perche' questo piano", "acquista": url, "negozioPronto": bool}"""

def piano(store) -> str:
    """Il piano effettivo adesso: 'free' se manca la chiave, se lo stato e'
    expired/disabled, se validaFino e' passato, o se l'orologio e' tornato
    indietro (vedi 3.5)."""

def consente_capacita(store, chiave: str) -> bool
def consente(store, funzione: str) -> bool
def limite(store, nome: str) -> int | None          # None = nessun limite

def richiedi(store, funzione: str) -> None
    """Alza PianoRichiesto(funzione, piano_minimo) se non consentita."""

def controlla_limite(store, tipo: str, attuali: int) -> None
    """Alza LimiteRaggiunto(tipo, limite, piano_minimo). Installata come
    store.limit_hook dal server."""

def attiva(store, chiave: str, backend: Backend | None = None) -> dict
    """activate -> se ok, validate con l'istanza per avere variant_id ->
    controlla store_id e product_id -> mappa variant_id nel piano -> salva.
    Rifiuta (e non salva) se store_id/product_id non sono i nostri o se la
    variante non e' in NEGOZIO['varianti']. Ritorna stato(store)."""

def verifica(store, backend: Backend | None = None, forza: bool = False) -> dict
    """In rete solo se forza o se sono passate VERIFICA_OGNI ore.
    ok -> aggiorna verificataIl e validaFino.
    stato non active -> piano free subito, avviso 'licenza' grave.
    rete=False -> non cambia niente: decide validaFino."""

def disattiva(store, backend: Backend | None = None) -> dict
    """deactivate in rete (se fallisce, lo dice) e cancella la chiave locale."""

class PianoRichiesto(Exception): funzione: str; piano: str
class LimiteRaggiunto(Exception): tipo: str; limite: int; piano: str
```

### 3.5 Regole che non si discutono

1. **La chiave non esce mai in chiaro**: cifrata con `store.seal()` in
   `licenza.chiave`; in pagina, registro, audit e log compare solo
   `••••` + ultime 4 cifre.
2. **`instance_name` e' un UUID casuale** generato una volta sola, mai il nome
   del computer: la `LICENSE` promette un identificativo casuale.
3. **Nessun altro dato viaggia**: non si inviano conversazioni, file, chiavi
   dei provider. Di Lemon Squeezy si salvano solo piano, scadenza, istanza,
   date. Nome ed email del cliente **non** si salvano.
4. **Orologio all'indietro**: si salva `oraMassimaVista`. Se l'ora attuale e'
   piu' di un'ora prima di quella, serve una verifica in rete; senza rete si
   torna a Free.
5. **Il declassamento non tocca i dati**: tornando a Free niente viene
   cancellato. Agenti e stanze oltre il limite restano visibili e usabili;
   si blocca solo la **creazione** di nuovi.
6. **Ogni cambio di piano** scrive una riga nel registro firmato
   (`store.note_action("licenza", ...)`) e pubblica `{"kind": "licenza",
   "licenza": stato(store)}`.

### 3.6 API e flusso dati

```
GET  /api/licenza              -> {"licenza": stato, "piani": PIANI serializzati}
POST /api/licenza/attiva       {"chiave": "..."} -> stato | 400 con il motivo
POST /api/licenza/verifica     -> stato (forza=True)
POST /api/licenza/disattiva    -> stato
```

Una funzione fuori piano risponde **402**:
`{"error": "Questa funzione richiede il piano Pro.", "piano": "pro",
"acquista": url}`. Si applica a: `POST /api/schedules`,
`POST /api/schedules/<id>/now`, `POST /api/comparisons`,
`POST /api/evaluations`, `POST /api/dataset/export`, e ai limiti di
`POST /api/agents` e `POST /api/rooms`.

## 4. PERIMETRO

**Dentro**: tutto il §2.

**Fuori**, da non toccare: chiavi firmate offline (Ed25519) per clienti senza
rete, che saranno un secondo backend; compilazione od offuscamento del
codice; installer; prezzi; testi della `LICENSE`; multi-utente.

## 5. ORDINE DEGLI INTERVENTI

1. `licenza.py` con `PIANI`, `stato`, `piano`, `consente*`, `limite`,
   eccezioni, e un `BackendFinto` nei test. Solo test, nessun innesto.
2. `LemonSqueezy` + `attiva` / `verifica` / `disattiva`, con test sul
   backend finto (nessuna rete nei test).
3. Innesto in `permissions.py` e nel gancio di `store.py`.
4. Rotte, `402`, filo di verifica in `server.py`; `hub`, `schedule`,
   `alerts`, `mission`.
5. CLI.
6. Pagina: scheda «Licenza», chip, lucchetti.

## 6. CRITERI DI ACCETTAZIONE

* Installazione pulita senza chiave: piano Free. Il quarto agente e la
  seconda stanza vengono rifiutati con `402` e un messaggio leggibile; una
  missione che prova a creare agenti riceve `errore: ...` e prosegue.
* Nel pannello le capacita' fuori piano sono spente, non attivabili, con la
  scritta «richiede Pro». Anche con `permessi` dell'agente su `on`, lo stato
  effettivo resta `off`.
* Chiave di un altro negozio o di un altro prodotto: rifiutata, niente salvato.
* Abbonamento scaduto (`status` = `expired`): alla verifica successiva il
  piano torna Free, il registro lo scrive, compare un avviso.
* Senza rete: il piano pagato regge fino a `validaFino`, poi Free.
* Orologio portato indietro di un giorno senza rete: Free.
* `grep` della chiave completa nel database, nel registro e nell'output SSE:
  zero occorrenze.
* `python -m unittest discover -s tests` passa per intero, **senza rete**.

## 7. TEST RICHIESTI — classe `TestLicenza` e `TestLicenzaApi`

1. Senza chiave il piano e' `free` e `stato()` e' completo.
2. `store_id == 0`: resta `free`, `negozioPronto` e' falso.
3. Attivazione riuscita -> piano giusto dalla variante.
4. Store o prodotto diversi -> rifiuto, niente salvato.
5. Variante sconosciuta -> rifiuto.
6. Limite di attivazioni -> messaggio di Lemon Squeezy riportato.
7. Verifica con `expired` -> `free` + riga `licenza` nel registro.
8. Rete assente dentro la tolleranza -> resta pagato; oltre -> `free`.
9. Orologio all'indietro -> `free` senza rete.
10. `permissions.state()` di una capacita' Pro in Free e' `off` anche con
    permesso d'agente `on`; `panel()` porta `lockedBy`.
11. Limite agenti: il quarto `add_agent` alza `LimiteRaggiunto`; declassare
    non cancella agenti esistenti.
12. `Scheduler.fire()` in Free non parte e scrive il motivo.
13. `backup_for()` in Free restituisce `None`.
14. API: `402` su `POST /api/comparisons` in Free, con `piano` e `acquista`.
15. La chiave completa non compare nel database in chiaro, ne' nel registro,
    ne' negli eventi pubblicati.

## 8. MATERIALE DA RESTITUIRE

* `ryzhuk_os/licenza.py` completo.
* I diff (non i file interi) di ogni file in «Target Edit».
* Le nuove classi di test.
* Ultime 20 righe di `python -m unittest discover -s tests -v`.
* Una schermata della scheda «Licenza» in Free e una in Pro.
* La risposta di un'attivazione vera in **modalita' test** di Lemon Squeezy,
  con chiave ed email oscurate.
