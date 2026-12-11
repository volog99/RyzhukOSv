# BOZZA — da approvare

# MZ2 — Profilo delle preferenze e previsione: spec figlia di design (11/12/2026)

Spec madre: `docs/superpowers/specs/2026-12-10-motore-progetto-design.md` (F5, sez. 3.2, criteri 12, 13, 33; non si
modifica). Piano: `docs/superpowers/plans/2026-12-11-motore-progetto.md`, tappa MZ2. Si appoggia ai contratti della
spec figlia MZ1 (`docs/superpowers/specs/2026-12-11-motore-domande-design.md`, branch `spec-mz1-bozza`, **approvata
dal capo l'11/12/2026** con la regola dei temi riservati: sui temi riservati si chiede sempre, anche se già deciso;
finché non è unita a `main`, se cambia questa spec si riallinea prima del piano). Riuso:
`docs/riuso/mz2-profilo-previsione.md`. Simboli verificati su `main` = `8c248ff`; `previsioni.py` è fuori dal repo e
le sue righe non sono verificabili da un worktree (sez. 3.3, «Formule da copiare»).

**Temi riservati (regola del capo, MZ1 sez. 3.2).** Nessun pezzo di MZ2 applica da solo una scelta su un tema
riservato: la previsione si fa solo sulla categoria `preferenza`, e un fatto del profilo su un tema riservato arriva al
capo come consigliata con la sua data, come vuole MZ1 al punto 5.

## 1. Scopo e se vale la pena

Oggi ogni domanda di preferenza ferma il suo ramo fino alla risposta del capo o alla regola dell'ora (MZ1: dopo 60
minuti il motore sceglie la consigliata, «da confermare»). MZ2 fa tre cose:
1. **Profilo:** le scelte del capo diventano fatti datati (`Preferenza`), un fatto nuovo chiude il vecchio senza
   cancellarlo; le decisioni del quaderno si importano con la loro data.
2. **Previsione in ombra:** prima di chiedere, il motore scrive quale opzione si aspetta e con che probabilità `p`;
   alla risposta segna colpo o errore. Costo zero: `p` viene dallo storico, nessun modello.
3. **Decisione da sola:** solo con `p ≥ 0,8` e, sulle previsioni sicure già risolte (almeno 10), limite basso di
   Wilson al 95 % ≥ 0,7 (la regola di `previsioni.py`, strumento del capo). Mai per approvazioni, categorie riservate,
   spesa o cose irreversibili. La decisione resta «deciso, da confermare».

**Vale la pena per uso personale?** Sì, con un guadagno misurato e non promesso. Il guadagno vero non è la regola
dell'ora (che già sceglie la consigliata) ma il tempo: un ramo con una preferenza prevedibile non aspetta un'ora e il
capo non viene interrotto. Il quaderno mostra che il capo sceglie spesso la consigliata: se la misura lo conferma,
dopo una ventina di domande il motore smette di chiedere quelle prevedibili; se non lo conferma, continua a chiedere e
lo dice con i numeri (colpi, Brier). Costo: due tappe, zero token, zero dipendenze. Limite onesto: come per MZ1, il
giro che chiama queste funzioni arriva con MZ5 e la vista dei numeri con MZ9; prima si vede solo nei test.

Nessun prodotto trovato fa la cosa intera (preferenze datate + previsione + decisione sopra Wilson; ricerca non
esaustiva, `docs/riuso/mz2-profilo-previsione.md`). Il cuore è già in casa (`previsioni.py`).

## 2. Cosa c'è già (verificato) e cosa manca

| Pezzo | Dove | Stato |
|---|---|---|
| `Preferenza` (`chiave`, `scelta`, `perche`, `fonte`, `valido_da`, `valido_fino`, `sostituita_da`) | `ryzhuk_os/contracts/motore.py:365` | c'è; **senza `id`**: `sostituita_da` non ha un bersaglio |
| `DecisioneAutomatica`, `OrigineDecisione.PREVISIONE` | `contracts/motore.py:390`, `:52` | c'è |
| `Domanda` | `contracts/motore.py:316` | c'è; **senza `chiave`**: una domanda non sa a quale preferenza si riferisce |
| Soglie della previsione | `schemas/motore/soglie.default.json`: `motore.previsione_alta` 0,8, `_min_n` 10, `_min_basso` 0,7 | c'è |
| Wilson, Brier, fascia alta | `~/.claude/skills/carlo/previsioni.py` `wilson_lower` (`:68`), `resolved` (`:58`), `bucket` (`:75`), `cmd_stats` (`:106`), `cmd_can_decide` (`:117`) | c'è fuori dal repo (righe lette sul PC del capo, non verificabili da un worktree); **non calcola `p`** (la riceve); JSONL e percorso fisso |
| `match` dello stesso file | `previsioni.py:49` | **da non copiare**: basta la prima parola uguale («Una alla volta» = «Una sola», colpo falso) |
| Memoria gerarchica | `hierarchical_memory.py:119` | **non regge come archivio**: la scadenza vale solo per `temporary` (`:253-256`) e `purge_expired` cancella (`:546-550`); i fatti chiusi si perderebbero |
| Porte dei plugin | `motore/protocollo.py:16` `PORTE`; MZ1 aggiunge `ingresso(nome)` e `registra_esempio` | basta `ingresso` (sez. 3.4) |
| Controllo statico | `motore/controllo.py:48` `NOMI_PER_MODULO` | il plugin importa solo `contracts.motore`, `protocollo` e moduli di calcolo (`math` compreso): non serve cambiarlo |
| Ordine di decisione, `rispondi`, `conferma`, `cambia`, `FonteDecisioni` | spec MZ1 sez. 3.2-3.4, `motore/domande.py` (da MZ1b) | punto 7 «previsione» vuoto, da riempire qui |
| Migrazioni | `ryzhuk_os/migrazioni.py:70` `MIGRAZIONI` | MZ1 prende 2 e 3; MZ2 la successiva libera |
| Redazione, parole chiave, ledger, soglie | `guardrails.py:49` `redact`, `:128` `scrub`; `memory.py:79` `keywords`; `ledger.py:135` `write`, `:311` `verify`; `permissions.py:851` `setting` | c'è |

**Correzioni alla madre e al piano** (trovate dalla verifica; la madre non si modifica):
- Madre 3.2 «sta sopra `HierarchicalMemory`»: il profilo ha **una tabella propria**; `hierarchical_memory.py` non si
  tocca e non si legge.
- Madre 3.2 «copia adattata di `previsioni.py`»: si copiano `wilson_lower`, la fascia alta e il Brier; `match` no
  (confronto esatto); `p` la calcolano gli stimatori nuovi (sez. 3.3).
- Madre 3.2 «se il tasso cala, il motore torna a chiedere»: con tutto lo storico non succederebbe mai in fretta; serve
  una finestra (scelta 3).
- Piano, «Tocca» di MZ2: mancano `contracts/motore.py` e i suoi schemi, il registro dei contratti, `migrazioni.py`,
  `store.py` (un archivio come `Memories`, `store.py:671`), `motore/domande.py` (punto 7 e risoluzione delle
  previsioni), `tests/contracts/test_motore_contratti.py`, `tests/test_migrazioni.py`,
  `tests/test_architecture_motore.py`. `hierarchical_memory.py` esce dall'elenco. Il lavoro diventa due tappe (sez. 6).

## 3. Disegno

### 3.1 Moduli e responsabilità

| File | Ruolo | Note |
|---|---|---|
| `ryzhuk_os/motore/preferenze.py` (nuovo) | **nucleo**: archivio dei fatti datati, chiusura del vecchio, ricerca alla data, `cerca(testo)` (implementa `FonteDecisioni` di MZ1), importazione del quaderno | unica via d'accesso alla tabella `preferenze`; redige prima di scrivere |
| `ryzhuk_os/motore/previsione.py` (nuovo) | **nucleo**: registra e risolve le previsioni, decide se il motore può scegliere da solo, statistiche | `# Adattato da ~/.claude/skills/carlo/previsioni.py`; unica via d'accesso alla tabella `previsioni` |
| `ryzhuk_os/motore/plugin/profilo.py` (nuovo) | **plugin** (flag `motore_previsione`): dagli ingressi `domanda` e `storico` propone `prevista`, `p`, `fonte` | solo calcolo; nessuna porta oltre `ingresso` |
| `ryzhuk_os/motore/domande.py` (di MZ1) | riempie il punto 7; `rispondi`, `conferma`, `cambia` risolvono la previsione e scrivono il fatto | interfaccia di MZ1 invariata |
| `ryzhuk_os/store.py` | un archivio `preferenze` e uno `previsioni` costruiti con `self._db`, `self._lock` | `Store` resta l'unico che apre il database |

Come in MZ1: il plugin propone, il nucleo decide e scrive. Lo stimatore si sostituisce (con un modello in MZ13) senza
toccare la regola di decisione.

### 3.2 Fatti datati (`preferenze.py`)

- Tabella `preferenze`: `id`, `chiave`, `scelta`, `perche`, `fonte`, `valido_da`, `valido_fino`, `sostituita_da`,
  `schema_version`. Indice su `chiave, valido_da`.
- **Fonti** (testo libero nel contratto, valori fissati qui): `risposta` (il capo ha risposto), `conferma` (ha
  confermato una decisione automatica), `cambio` (l'ha cambiata), `quaderno.md` (importata).
- `aggiungi(chiave, scelta, perche, fonte, valido_da) -> Preferenza`, in una transazione (idea di Graphiti
  `resolve_edge_contradictions`, riscritta):
  - il fatto valido per la `chiave` con `valido_da` precedente si chiude con `valido_fino = valido_da` del nuovo e
    `sostituita_da = id` del nuovo;
  - un fatto **retrodatato** (più vecchio del valido) non chiude il più recente: entra già chiuso, con
    `valido_fino = valido_da` del fatto successivo e `sostituita_da` = il suo id; il fatto che lo precede (se c'è)
    si richiude alla data del retrodatato (`valido_fino = valido_da` del retrodatato, `sostituita_da` = il suo id):
    così a ogni data vale al più un fatto per `chiave` (criterio 13 della madre; si aggiornano le date di chiusura,
    nessuna riga si cancella);
  - stessa `chiave`, stessa `scelta`, nessun fatto in mezzo: nessuna riga nuova (il fatto valido resta).
- `valida(chiave, alla_data="") -> Preferenza | None`: il fatto con `valido_da <= data` e `valido_fino` vuoto o
  `> data`; data vuota = adesso (orologio iniettato).
- `cerca(testo) -> Preferenza | None` (`FonteDecisioni` di MZ1): parole chiave (`memory.keywords`) del testo contro
  `chiave`, `scelta` e `perche` dei soli fatti validi adesso, con la soglia di MZ1 (`motore.gia_deciso_min_parole`).
- **Ordine al punto 5 di MZ1** (in `domande.py`): se la domanda ha una `chiave` e `valida(chiave)` dà un fatto, quello è
  il «già deciso», senza contare le parole; altrimenti `cerca(testo)` sul profilo e poi, se non trova, il lettore del
  quaderno di MZ1. L'esito segue MZ1: tema riservato = si chiede con il fatto come consigliata, senza scadenza; gli
  altri secondo la scelta 3 di MZ1.
- **Date:** ISO 8601 UTC (`AAAA-MM-GGTHH:MM:SSZ`); le date del quaderno (`GG/MM/AAAA`) diventano `AAAA-MM-GG`. Il
  contratto confronta stringhe: la sola data precede ogni ora dello stesso giorno, quindi l'ordine resta giusto.
- **Redazione:** `scelta` e `perche` passano da `redact` e poi `scrub` prima di scrivere (come MZ1 sez. 3.2).
- Nessuna cancellazione: nessuna funzione toglie righe. Una decisione automatica **non** scrive un fatto (il motore non
  impara da se stesso); lo scrivono solo risposta, conferma e cambio del capo, e solo se la domanda ha una `chiave`.

**Importazione del quaderno** (`importa_quaderno(percorso) -> dict` con `nuovi`, `gia_presenti`, `senza_data`,
`chiusi`):
- usa il lettore del quaderno di MZ1 (un solo parser) con il suo stesso ambito (anche le voci datate fuori dalla
  sezione «Decisioni», es. `quaderno.md:141`, `:143`, se il lettore di MZ1 le legge); una voce con data diventa un fatto con
  `chiave = "quaderno." + 12 caratteri dello sha256 del testo normalizzato`, `fonte = "quaderno.md"`,
  `valido_da` = la data della voce, `perche` = il testo redatto (al più 500 caratteri);
- idempotente: una seconda importazione dello stesso file non aggiunge nulla; una voce sparita dal quaderno chiude il
  suo fatto con la data dell'importazione;
- una voce senza data si salta e si conta; quaderno vuoto o assente = tutto a zero, nessun errore;
- le voci decise da Carlo in assenza del capo («Deciso da Carlo per assenza del capo» senza «Confermata dal capo»)
  seguono la scelta 4; se la scelta le tiene fuori dal profilo come fatti applicabili, entrano con
  `fonte = "quaderno.carlo"` e `domande.py` non le applica mai al punto 5: accoda la domanda con quella scelta come
  consigliata (poi vale MZ1, regola dell'ora compresa sui temi non riservati), così il motore le trova e le mostra;
- i fatti del quaderno servono solo a `cerca` (già deciso): non entrano nello storico delle previsioni (sez. 3.3);
- riga nel ledger `motore.preferenze.importate` con i soli conteggi.

Dopo MZ2 `domande.smista` cerca prima nel profilo e poi, sempre, nel lettore del quaderno di MZ1 (non solo a profilo
vuoto): `importa_quaderno` non ha chiamanti in produzione fino a MZ5, e il primo fatto scritto da `rispondi` non deve
far sparire le decisioni del quaderno dal «già deciso» (criterio A3 di MZ1).

### 3.3 Previsione (`previsione.py` e plugin `profilo`)

**Quando.** Al punto 7 dell'ordine di MZ1, per ogni domanda con `tipo = preferenza` **e** `categoria = preferenza`,
con flag `motore_previsione` acceso. Ogni altra combinazione salta al punto 8 senza previsione.

**Chi stima `p`** (plugin `profilo`, scelta 1). Ingressi: `domanda` (dizionario della `Domanda`) e `storico` (le
ultime 200 previsioni risolte **di ogni `p`**, solo `chiave`, `consigliata`, `scelta_finale`). Lo storico **non** è la
finestra della fascia alta (che contiene solo previsioni con `p ≥ 0,8`): con la fascia, all'inizio vuota, `p` resterebbe
0,5 per sempre e il motore non deciderebbe mai. Due stimatori in ordine:
1. **per chiave:** se la domanda ha una `chiave` con almeno `motore.previsione_min_chiave` (3) risposte passate, la
   prevista è la scelta più frequente fra le opzioni attuali, `p = (k+1)/(n+2)` (lisciatura di Laplace: 3 su 3 = 0,8);
2. **consigliata:** altrimenti, se la domanda ha una consigliata, la prevista è la consigliata e `p` è la stessa
   lisciatura sul numero di volte in cui il capo ha scelto la consigliata nello storico (0 risposte = 0,5).
- `p` si limita a 0,99 (come `previsioni.py`). Prevista fuori dalle opzioni, nessuna consigliata e nessuno storico,
  flag spento o plugin rotto: **nessuna previsione**, si chiede.
- Il secondo stimatore è il più utile: una chiave già decisa diventa un fatto e la domanda non torna (punto 5), quindi
  lo storico per chiave cresce poco.

**Registrazione in ombra.** Ogni previsione valida si scrive **prima** di decidere o di accodare: tabella
`previsioni` con `id`, `domanda_id`, `chiave`, `prevista`, `consigliata`, `p`, `fonte` (`storico_chiave` o
`consigliata`), `creata_il`, `scelta_finale`, `esito` (`aperta`, `colpo`, `errore`), `via` (`risposta`, `conferma`,
`cambio`), `risolta_il`. Una previsione per domanda (vincolo unico su `domanda_id`).

**Risoluzione** (in `domande.py`, stessa transazione dell'azione del capo):
- `rispondi(domanda_id, scelta)`: `scelta_finale = scelta`, `via = risposta`;
- `conferma(decisione_id)`: `scelta_finale` = la scelta della decisione, `via = conferma`;
- `cambia(decisione_id, scelta)`: `scelta_finale = scelta`, `via = cambio`;
- colpo se `norm(scelta_finale) == norm(prevista)`; mai la prima parola;
- una decisione (da previsione o da scadenza) mai confermata né cambiata lascia la previsione `aperta`: non conta
  (scelta 2 per le conferme).

**Decisione** (`puo_decidere(previsione) -> bool`, copia adattata di `cmd_can_decide`):
- falso se il triage di MZ1 non era `certo` (uscita `certo` del plugin `triage`): una domanda riservata classificata
  male come `preferenza` non si decide subito (resta la previsione in ombra e si chiede);
- vero solo se `p ≥ motore.previsione_alta`, e nella **fascia alta** (previsioni risolte con `p ≥ alta`, ultime
  `motore.previsione_finestra`, scelta 3) ci sono almeno `motore.previsione_min_n` risolte con limite basso di Wilson
  (`wilson_lower`, z = 1,96) ≥ `motore.previsione_min_basso`;
- numeri di controllo: 10/10 decide (0,72), 9/10 chiede (0,60), 18/20 chiede (0,699), 19/20 decide (0,76);
- **campione** (scelta 2): con `motore.previsione_campione = N > 0`, una decisione possibile ogni N va comunque al
  capo (contatore nella tabella, non a caso: i test sono ripetibili);
- se vero: `DecisioneAutomatica(origine = previsione, scelta = prevista, stato = da_confermare)`, domanda
  `decisa_auto`, nessuna voce nella cassetta, riga nel ledger `motore.decisione.automatica` (sez. 3.5); se falso:
  punto 8 di MZ1, la previsione resta aperta e la risolve la risposta.
- Soglie lette con `permissions.setting` (madre 2.4); valore mancante o non numerico = predefinito.

**Formule da copiare** (scritte qui perché `previsioni.py` è fuori dal repo e l'esecutore non lo ha; se il capo mette
il file nel repo, l'esecutore lo legge e segnala nella PR ogni differenza):
- limite basso di Wilson, `z = 1,96`, `k` colpi su `n`: `(q + z²/2n − z·√(q(1−q)/n + z²/4n²)) / (1 + z²/n)` con
  `q = k/n`; `n = 0` → 0;
- Brier: media di `(p − c)²` sulle risolte, `c` = 1 se colpo e 0 se errore, arrotondata a 3 decimali;
- `norm(t)`: forma NFKD senza segni diacritici, `casefold`, spazi ridotti a uno e tolti ai lati, tolto un prefisso
  d'opzione iniziale (una lettera o cifra seguita da `)` o `.` e spazi, es. «a) »).

**Statistiche** (`statistiche() -> StatistichePrevisioni`, copia adattata di `cmd_stats`): risolte, colpi, aperte,
Brier (vuoto se nessuna risolta), fascia alta (n, colpi, limite basso), finestra, `risparmiate` (decisioni con origine
`previsione`). Solo numeri: è ciò che mostrerà la vista del capo (F21, MZ9).

### 3.4 Porte e plugin

Il plugin `profilo` dichiara `ingressi = ("domanda", "storico")`, `uscite = ("prevista", "p", "fonte")`,
`soglie = ("motore.previsione_min_chiave",)`, nessun permesso. Usa solo la porta `ingresso` (MZ1) e `leggi_soglia`:
niente `egress`, `ledger`, `inbox`, `run_program`. **Nessuna porta nuova** in `protocollo.py` (il riuso ne
ipotizzava tre: non servono perché il nucleo legge e scrive). Esito vuoto o fallito = nessuna previsione.

### 3.5 Dati nuovi: percorsi e controllo

Le scelte del capo e il suo profilo sono dati personali. **Restano locali** (madre 4, riga «Profilo delle
preferenze»; criterio 33).

| Dato (dove si scrive) | Rotte che lo rendono leggibile in MZ2 | Chi legge, admin e non admin | Controllo |
|---|---|---|---|
| tabella `preferenze` (SQLite di `Store`, via `preferenze.py`) | nessuna | nessuno dei due via HTTP | `scelta` e `perche` redatti (`redact` + `scrub`) prima di scrivere; nessuna funzione restituisce il profilo intero |
| tabella `previsioni` (idem, via `previsione.py`) | nessuna | nessuno dei due via HTTP | `prevista`, `consigliata`, `scelta_finale` vengono dalle opzioni già redatte da MZ1; `chiave` validata (minuscole, cifre, `._-`, al più 80 caratteri) |
| `Domanda.chiave` (tabella domande di MZ1) | nessuna (rotte di MZ9) | nessuno dei due via HTTP | validata come sopra; non entra nel ledger |
| ingressi del plugin `profilo` (memoria del processo) | nessuna | nessuno | il plugin non ha porte di uscita; il controllo statico vieta rete, file e shell (`controllo.py`) |
| righe del ledger `motore.decisione.automatica` (origine `previsione`) e `motore.preferenze.importate` | `GET /api/ledger` (`server.py:2002`) | **solo admin**: la rotta risponde 403 al non admin (`server.py:2005`; MZ1 sez. 3.6 dice il contrario, da correggere lì); il file del ledger resta leggibile a chi ha il PC | solo id, origine, `p` arrotondata a 2 cifre, n e limite basso, conteggi; **mai** `chiave`, `scelta`, `perche` |
| statistiche (calcolate, non salvate) | nessuna in MZ2 | nessuno | solo numeri |
| file del database | nessuna esportazione | — | l'esportazione dataset (`POST /api/dataset/export`, `server.py:1931`; `dataset.py:279` `FILES`) non legge le due tabelle (test) |

Nessun testo del profilo va verso modelli, git o GitHub in MZ2: nessun modulo che parla con l'esterno importa
`preferenze` o `previsione` (test di architettura). Quando MZ5 costruirà i prompt, userà solo `valida(chiave)` per il
fatto necessario (madre 4, criterio 33).

## 4. Contratti tra i moduli

Tutti con `schema_version`, riga in `.cline/memory/contract-registry.md`, schema in `schemas/contracts/`, test in
`tests/contracts/test_motore_contratti.py`. Compatibilità: solo campi facoltativi aggiunti (madre 2.3).

| Contratto | Cambio | Dettaglio |
|---|---|---|
| `Preferenza` (`motore-preferenza`) | **aggiunta** `id` facoltativo | `sostituita_da`, se non vuoto, è l'`id` di un'altra preferenza; lettori vecchi ignorano il campo |
| `Domanda` (`motore-domanda`) | **aggiunta** `chiave` facoltativa | la propone chi crea la domanda (brief della fase idea, MZ1 `schemas/motore/chiarimento.md`); vuota = solo lo stimatore «consigliata» |
| `Previsione` (`motore-previsione`, **nuovo**) | campi della sez. 3.3 | `p` fra 0 e 0,99; `esito` `aperta` vuole `scelta_finale` e `via` vuoti; `colpo`/`errore` li vogliono pieni |
| `StatistichePrevisioni` (`motore-statistiche-previsioni`, **nuovo**) | campi della sez. 3.3 | lo legge la vista del capo (MZ9) |
| `FonteDecisioni` (MZ1) | nuova implementazione `preferenze.Profilo` | firma `cerca(testo) -> Preferenza | None` invariata |
| Uscita del plugin `profilo` | `Esito.uscite = {"prevista", "p", "fonte"}` o vuote | |
| `previsione` (nucleo) | `prevedi(domanda) -> Previsione | None`, `puo_decidere(previsione) -> bool`, `risolvi(domanda_id, scelta, via) -> Previsione | None`, `statistiche() -> StatistichePrevisioni` | lo usa solo `domande.py` |
| `preferenze` (nucleo) | `aggiungi`, `valida`, `cerca`, `importa_quaderno` | lo usano solo `domande.py` e `previsione.py` |

Permessi e audit: nessuna azione verso l'esterno. Azioni nuove con riga nel ledger (`actor="agente"`): decisione
automatica da previsione, importazione del quaderno; `Ledger.verify` resta valido (criterio 29). Registrare e risolvere
una previsione è stato interno, senza riga propria (la risoluzione accompagna la riga di `rispondi`, `conferma`,
`cambia` di MZ1).

## 5. Criteri di accettazione (verificabili)

| # | Quando…, il sistema… | Test |
|---|---|---|
| B1 (madre 12) | Con meno di 10 previsioni sicure risolte, o limite di Wilson < 0,7, il motore chiede sempre; 10/10 decide, 9/10 chiede, 18/20 chiede, 19/20 decide | `tests/motore/test_previsione.py::test_previsione_soglie_e_riservati` |
| B2 (madre 12) | Con `p = 0,99` e 30/30 colpi, una domanda di categoria diversa da `preferenza` (idee, spec, dipendenze, spesa, irreversibili, approvazioni riservate…), di tipo diverso da `preferenza` o con triage non `certo` va sempre al capo; un fatto del profilo su un tema riservato arriva come consigliata, senza scadenza (regola del capo) | idem, `test_previsione.py::test_fatto_riservato_si_chiede` |
| B3 | Su uno storico finto noto, `statistiche()` dà risolte, colpi, aperte, Brier (3 decimali) e fascia attesi; senza risolte il Brier è vuoto, senza errori | `test_previsione.py::test_statistiche` |
| B4 | «Una alla volta» prevista e «Una sola» scelta è un errore; «a) Una sola» e «Una sola» è un colpo | `test_previsione.py::test_confronto_esatto` |
| B5 | 3 risposte uguali sulla stessa chiave danno `p = 0,8` su quella scelta; senza chiave vale la consigliata; senza consigliata e senza storico nessuna previsione; `p` mai sopra 0,99; prevista fuori opzioni = nessuna previsione | `tests/motore/test_plugin_profilo.py` |
| B6 | Con finestra 30: dopo 100 colpi, 4 errori lasciano decidere (26/30, 0,703) e 5 errori fanno tornare a chiedere (25/30, 0,664); con tutto lo storico 100 colpi e 5 errori deciderebbero ancora (0,893). Lo storico del plugin parte vuoto e, dopo 10 colpi in ombra con `p ≥ 0,8`, il motore decide (nessuno stallo) | `test_previsione.py::test_finestra_torna_a_chiedere`, `::test_avvio_da_storico_vuoto` |
| B7 | Conferma = colpo, cambio = errore; una decisione scaduta o prevista mai confermata lascia la previsione aperta e non conta | `test_previsione.py::test_risoluzione` |
| B8 | Con `motore.previsione_campione = 10`, la decima decisione possibile arriva comunque al capo (secondo la scelta 2) | `test_previsione.py::test_campione` |
| B9 (madre 13) | Un fatto nuovo chiude il vecchio (`valido_fino` = `valido_da` del nuovo, `sostituita_da` = il suo id); `valida(chiave, data)` dà solo il fatto valido alla data; un fatto retrodatato non chiude il più recente e richiude il precedente (a ogni data al più un fatto per chiave); nessuna riga si cancella | `tests/motore/test_preferenze.py::test_preferenze_fatti_datati` |
| B10 | L'importazione del quaderno dà fatti con fonte `quaderno.md` e data ISO; la seconda importazione aggiunge 0; voce senza data saltata e contata; quaderno vuoto o assente = zeri; voce sparita = fatto chiuso; con un fatto nel profilo una decisione presente solo nel quaderno è ancora «già decisa»; una domanda con `chiave` che ha un fatto valido è «già decisa» anche con meno di 3 parole in comune | `test_preferenze.py::test_importa_quaderno` |
| B11 | Una decisione automatica non scrive un fatto; risposta, conferma e cambio con `chiave` lo scrivono; senza `chiave` no | `test_preferenze.py::test_chi_scrive_i_fatti` |
| B12 (madre 33) | Una sentinella messa nel profilo non compare negli argomenti di `egress.outbound`, `providers.run`, git e GitHub finti lungo smista, rispondi, conferma, cambia, importazione e statistiche; il ledger non contiene `chiave` né `scelta`; nessun modulo fuori da `motore/domande.py`, `motore/previsione.py`, `store.py` importa `preferenze` o `previsione`; nessuna rotta nuova in `server.py` | `tests/motore/test_profilo_resta_locale.py::test_profilo_resta_locale`, `tests/test_architecture_motore.py` |
| B13 (madre 29, 30) | `Ledger.verify` valido dopo ogni azione nuova; una sentinella di forma riconosciuta da `redact` in `scelta`, `perche` e voce del quaderno non compare nelle tabelle `preferenze` e `previsioni` | `test_preferenze.py::test_nessun_segreto_in_uscita`, `test_previsione.py::test_ledger_verificabile` |
| B14 | Flag `motore_previsione` spento o plugin rotto: nessuna previsione e comportamento di MZ1 identico | `test_previsione.py::test_flag_spento` |
| B15 | Valori vuoti: chiave, opzioni, consigliata, storico, quaderno vuoti e soglie mancanti o non numeriche non rompono nulla (si chiede, o si usa il predefinito) | `test_previsione.py::test_valori_vuoti`, `test_preferenze.py::test_valori_vuoti` |
| B16 | La migrazione di `preferenze` e `previsioni` va avanti, indietro e di nuovo avanti | `tests/test_migrazioni.py` |
| B17 | `Previsione`, `StatistichePrevisioni`, `Preferenza.id`, `Domanda.chiave`: schema, registro, andata e ritorno, lettore vecchio | `tests/contracts/test_motore_contratti.py` |
| B18 | Nessuna dipendenza nuova; Python 3.10; `previsione.py` porta «Adattato da» e la voce in `THIRD_PARTY_NOTICES.md` | `scripts/verify_contract_registry.py`, CI |

## 6. Tappe

Il lavoro supera una tappa Sonnet (circa 16 file) e una parte è contratto tra moduli. Proposta (decisione tecnica):
due tappe in serie, dopo MZ1b.

| Tappa | Modello | Crea | Tocca | Test prima |
|---|---|---|---|---|
| **MZ2a** contratti, tabelle, fatti datati | Opus (contratti tra moduli) | `ryzhuk_os/motore/preferenze.py`, `schemas/contracts/motore-previsione.schema.json`, `schemas/contracts/motore-statistiche-previsioni.schema.json`, `tests/motore/test_preferenze.py` | `contracts/motore.py` (`Preferenza.id`, `Domanda.chiave`, `Previsione`, `StatistichePrevisioni`), `schemas/contracts/motore-preferenza.schema.json`, `motore-domanda.schema.json`, `migrazioni.py` (tabelle `preferenze`, `previsioni`), `store.py` (due archivi), `.cline/memory/contract-registry.md`, `tests/contracts/test_motore_contratti.py`, `tests/test_migrazioni.py` | B9-B11 (parte fatti), B13 (tabella `preferenze`), B15, B16, B17 |
| **MZ2b** previsione, plugin, aggancio † | Sonnet | `ryzhuk_os/motore/previsione.py`, `ryzhuk_os/motore/plugin/profilo.py`, `tests/motore/test_previsione.py`, `tests/motore/test_plugin_profilo.py`, `tests/motore/test_profilo_resta_locale.py` | `motore/domande.py` (punto 7, risoluzione, fatti da risposta/conferma/cambio, profilo come `FonteDecisioni`), `motore/registro.py` (`PREDEFINITI`), `feature_flags.py` (`motore_previsione`), `schemas/motore/soglie.default.json` (`motore.previsione_finestra`, `motore.previsione_campione`, `motore.previsione_min_chiave`), `THIRD_PARTY_NOTICES.md` (`previsioni.py` «strumento del capo, copia interna»; idee di Graphiti e agent-approval-gateway), `tests/test_architecture_motore.py` | B1-B8, B11, B12, B13 (ledger), B14, B15, B18 |

Note per la regia:
- MZ2b è la tappa † della sua onda (O4 del piano): file condivisi dei plugin. `store.py` è un file caldo: MZ2a in serie
  con le tappe aperte che lo toccano.
- Il numero della migrazione si fissa all'unione (dopo quelle di MZ1).
- Deviazioni dal piano da scrivere nelle PR: elenco della sez. 2 («Correzioni»); nessuna porta nuova; due tappe.
- Revisione indipendente dell'11/12/2026 (commento sulla PR #92): storico del plugin separato dalla finestra, triage
  `certo` richiesto per decidere, profilo e quaderno sempre in catena, `valida(chiave)` prima delle parole chiave,
  retrodatati senza sovrapposizioni, formule scritte qui, ledger solo admin.

## 7. Fuori scopo

Prompt con il fatto necessario (MZ5); vista del capo con numeri e decisioni da confermare, rotte `/api/motore` (MZ9);
stima di `p` con un modello e preferenze apprese dalle correzioni (MZ13, idea di PRELUDE); giro del motore che chiama
importazione e previsione in produzione (MZ5). In MZ2 nessuno chiama `importa_quaderno` né `prevedi` fuori dai test,
come `applica_scadenze` in MZ1.

## 8. Scelte del capo

Solo scelte di prodotto; i dettagli tecnici sono decisi sopra. Consigliata sempre per prima.

**Scelta 1 — Chi indovina la tua risposta prima di chiedertela**
1. **Solo lo storico delle tue risposte, zero costi:** prima le tue scelte passate sulla stessa questione, poi quanto
   spesso accetti la consigliata. All'inizio il motore chiede tutto; decide da solo solo dopo almeno 10 previsioni
   sicure azzeccate. (consigliata: costo zero, misurabile, coerente con la tua decisione 4 sulle librerie)
2. Storico più un modello a pagamento quando lo storico non basta: impara prima, qualche centesimo per domanda dentro
   il tetto di 1 € per tappa; il modello vedrebbe la domanda (non il profilo).
3. Storico più un modello locale: zero costi di API, ma serve un modello installato e occupa RAM.

**Scelta 2 — Come il motore continua a misurarsi quando decide da solo**
1. **Una tua conferma conta come colpo e un tuo cambio come errore; in più, una volta su 10 ti chiede comunque una
   preferenza che saprebbe decidere,** per controllare che ti conosca ancora (soglia `motore.previsione_campione`,
   cambiabile). (consigliata: la misura non si ferma e il costo è una domanda ogni dieci)
2. Contano solo conferme e cambi, nessuna domanda in più: meno interruzioni, ma se non confermi le decisioni la misura
   si ferma e il motore continua a decidere sui numeri vecchi.
3. Conta solo la tua risposta diretta: la misura più pulita, ma appena il motore decide da solo smette di imparare.

**Scelta 3 — Su quanta storia il motore giudica se ti conosce**
1. **Sulle ultime 30 previsioni sicure:** se comincia a sbagliare, torna a chiederti dopo pochi errori (soglia
   `motore.previsione_finestra`). (consigliata: segue i tuoi cambi di gusto, che il profilo già registra)
2. Su tutto lo storico, come lo strumento attuale: più stabile, ma un periodo di errori pesa poco e il motore ci mette
   molto a tornare a chiedere.
3. Sugli ultimi 90 giorni: segue il tempo, ma con poche domande al mese la fascia resta sotto 10 e chiede quasi sempre.

**Scelta 4 — Le decisioni del quaderno prese da Carlo in tua assenza**
1. **Entrano nel profilo come scelte tue solo quelle che hai confermato** («Confermata dal capo»); le altre il motore
   non le applica: te le chiede, con la decisione di Carlo come consigliata. (consigliata: il profilo contiene solo
   scelte tue)
2. Entrano tutte, con fonte «Carlo»: meno domande sulle preferenze, ma il profilo mescola i gusti di Carlo con i tuoi.

Con ogni opzione, sui temi riservati (dipendenze, spesa, segreti…) il motore ti chiede comunque, con la decisione
passata come consigliata (tua regola dell'11/12/2026): la scelta 4 cambia solo le preferenze.
3. Dal quaderno non entra nulla nel profilo: solo le tue risposte dalla plancia (il «già deciso» di MZ1 resta).
