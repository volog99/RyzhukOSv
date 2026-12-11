# BOZZA — da approvare

# MZ1 — Domande, triage, regola dell'ora ed esempi: spec figlia di design (11/12/2026)

Stato: **bozza, da approvare dal capo** (fase 3 del flusso, solo documenti). Spec madre:
`docs/superpowers/specs/2026-12-10-motore-progetto-design.md` (sez. 3.1, 3.3, 3.9; righe F3, F4, F6, F27; criteri 7,
8, 9, 10, 39, 40, 29, 30). Piano: `docs/superpowers/plans/2026-12-11-motore-progetto.md`, sezione «MZ1». Riuso:
`docs/riuso/motore-domande-mz1.md`. Codice letto a `main` = `a1f3a25`; ogni `file:riga` qui sotto è stato cercato con
grep su quel commit.

## 1. Scopo e se vale la pena

Oggi una domanda dell'agente arriva al capo in chat, si perde al riavvio, e la regola dell'ora (quaderno, 10/12:
«Domanda senza risposta per 1 ora») la applica a mano la regia. MZ1 la rende parte del prodotto:
- ogni domanda nasce come `Domanda` tipizzata (`contracts/motore.py:316`) e passa da un **triage**: le tecniche non
  arrivano mai al capo, quelle già decise nemmeno, le altre arrivano con opzioni numerate, la consigliata, il perché e
  la scadenza;
- alla scadenza il motore sceglie la consigliata, scrive «deciso, da confermare» nel ledger e prosegue sul resto; le
  categorie riservate non scadono mai e fermano solo il loro ramo;
- la cassetta del capo (`OwnerInbox`) sopravvive al riavvio (oggi è un dizionario in memoria, `owner_inbox.py:42`);
- ogni domanda lascia un **esempio** redatto in `esempi_motore`, materia prima per DSPy dopo l'MVP (MZ13).

**Vale la pena per uso personale? Sì.** Il costo che toglie è il tempo del capo: ogni domanda tecnica o già decisa che
non arriva è un'interruzione risparmiata, e la regola dell'ora evita che il lavoro si fermi di notte. È anche il
prerequisito di MZ2 (previsione), MZ3b (domande in un solo gruppo) e MZ9 (domande in plancia). Costo in denaro: zero
(nessun modello nel triage di MZ1, vedi scelta 1). Rischio principale: un falso «già deciso» che salta una domanda
vera; lo copre la scelta 3.

Esiste già? Nessun progetto fa la cosa intera (ricerca in `docs/riuso/motore-domande-mz1.md`): scadenza con
predefinita esiste (shep, agent-deck, vocion), il triage preferenza/tecnica/informazione con categorie che non
scadono no. Si riusa il comportamento della scadenza di shep (MIT) e il formato delle domande di spec-kit (MIT).

## 2. Cosa c'è già (verificato) e cosa manca

| Pezzo | Dove | Stato |
|---|---|---|
| `Domanda`, `TipoDomanda`, `CategoriaDomanda`, `scade` | `ryzhuk_os/contracts/motore.py:28`, `:34`, `:316` | c'è; rifiuta scadenza su categorie riservate e consigliata fuori opzioni |
| `DecisioneAutomatica` con `ETICHETTA = "deciso, da confermare"` | `contracts/motore.py:390` | c'è; `OrigineDecisione` ha solo `scadenza`, `previsione` (`:52`) |
| Cassetta del capo | `ryzhuk_os/owner_inbox.py:39` | in memoria; `INBOX_KINDS` (`:14`) senza domande; `now` fisso (`:40`) |
| Costruzione della cassetta | `cognitive_service.py:27`, usata da `server.py:549` e `server.py:557` | una sola istanza condivisa |
| Porte del plugin | `ryzhuk_os/motore/protocollo.py:16` `PORTE` | **mancano** `registra_esempio` (spec 3.9) e un modo per dare l'ingresso al plugin |
| Controllo statico dei plugin | `motore/controllo.py` `NOMI_PER_MODULO` | un plugin importa solo `contracts.motore`, `protocollo` e moduli di calcolo: niente `guardrails`, `intake`, `memory` |
| Registro e flag | `motore/registro.py:32` `PREDEFINITI` (vuoto); `feature_flags.py:27` `motore_progetto` | si aggiunge una riga per plugin |
| Migrazioni | `ryzhuk_os/migrazioni.py:70` `MIGRAZIONI` (solo la 1), `:93` `migra`, `:115` `allinea` | `Store` le applica all'avvio (`store.py:690`) |
| Redazione | `guardrails.py:49` `redact`, `:128` `scrub` | c'è |
| Parole chiave | `memory.py:79` `keywords` | c'è |
| Brief della fase idea | `intake.py:54` `intake_from_request` | c'è |
| Ledger | `ledger.py:134` `write`, `:294` `verify` | c'è |
| Soglia dell'ora | `schemas/motore/soglie.default.json` `motore.ora_decisione_minuti: 60` | c'è |

Due correzioni alla spec madre, scritte qui perché le ha trovate la verifica:
- **`ScheduledJob` non è un timer** (`contracts/schedule.py:35` è la pianificazione dei costi). La scadenza si applica
  con una funzione idempotente (`applica_scadenze(ora)`), chiamata a ogni lettura delle domande in MZ1 e dal giro
  del motore in MZ5. `contracts/schedule.py` non si tocca.
- La regola del quaderno è oggi a `docs/idee/quaderno.md:26` (non `:9`).

## 3. Disegno

### 3.1 Moduli e responsabilità

| File | Ruolo | Note |
|---|---|---|
| `ryzhuk_os/motore/domande.py` (nuovo) | **nucleo**: ordine di decisione (sez. 3.1 madre), regola dell'ora, conferma e cambio, archivio delle domande | può usare `OwnerInbox`, `ledger`, `memory.keywords`, `permissions.setting` |
| `ryzhuk_os/motore/esempi.py` (nuovo) | scrive e chiude gli esempi; redige con `redact` + `scrub` prima di scrivere | unica via d'accesso a `esempi_motore` |
| `ryzhuk_os/motore/plugin/triage.py` (nuovo) | **plugin** a regole: propone `tipo`, `categoria`, `certo`, `regola` per una domanda | flag `motore_triage`; solo calcolo sul testo |
| `ryzhuk_os/motore/plugin/fase_idea.py` (nuovo) | **plugin**: dal brief con marcatori `[DA CHIARIRE: …]` ricava le `Domanda` chiuse, al massimo N per giro (scelta 2) | flag `motore_fase_idea`; il brief lo scrive l'agente |
| `schemas/motore/chiarimento.md` (nuovo) | istruzioni per l'agente che scrive il brief: tassonomia e formato delle domande | `# Adattato da github/spec-kit/templates/commands/clarify.md` (MIT) |
| `ryzhuk_os/owner_inbox.py` | durevole, orologio iniettato, tipo `question` | interfaccia esistente invariata |
| `ryzhuk_os/store.py` | un archivio `inbox` costruito come `Memories(self._db, self._lock)` (`store.py:671`) | `Store` resta l'unico che apre il database |

Perché il triage è diviso fra nucleo e plugin: il controllo statico (`controllo.py`) vieta al plugin di leggere il
quaderno, il ledger in lettura e la cassetta. Il plugin propone, il nucleo decide e scrive. Così le regole del triage
si cambiano o si sostituiscono (MZ13, un modello) senza toccare l'ordine di decisione.

### 3.2 Ordine di decisione (`domande.smista`)

1. **Validazione:** testo vuoto o fatto di spazi = rifiutata con messaggio italiano; nessuna riga in coda.
2. **Triage:** il registro esegue `triage` con l'ingresso `domanda`. Flag spento o plugin rotto = tipo incerto.
3. **Categoria riservata prima del tipo:** se la categoria proposta è riservata (tutte tranne `preferenza` e
   `informazione`), la domanda va al capo anche se il tipo era `tecnica`.
4. **Tipo incerto = informazione mancante** (il caso prudente della madre); senza opzioni la categoria diventa
   `informazioni_senza_opzione` (non scade).
5. **Già decisa:** cerca nelle decisioni del quaderno (e da MZ2 nel profilo, stessa interfaccia `FonteDecisioni`). Una
   corrispondenza vale solo sopra soglia (`motore.gia_deciso_min_parole`, predefinita 3 parole chiave in comune su
   `keywords`); sotto soglia si chiede. Cosa succede sopra soglia lo decide la scelta 3.
6. **Tecnica:** non va al capo; riga nel ledger `motore.domanda.tecnica` con l'agente assegnato e il perché.
7. **Preferenza con previsione sicura:** punto d'aggancio vuoto in MZ1 (la previsione è di MZ2); si passa al punto 8.
8. **Al capo:** `Domanda` salvata con `creata_il`, `scade_il` (solo se scade e ha una consigliata), voce `question`
   nella cassetta, riga nel ledger `motore.domanda.accodata`.

Ogni ramo chiude con un esempio (sez. 3.5).

### 3.3 Regola dell'ora (`domande.applica_scadenze(ora)`)

- L'ora viene da un orologio iniettato (`Callable[[], str]` ISO UTC); nei test è finto.
- Per ogni domanda `aperta` con `scade_il <= ora`: aggiornamento condizionato `WHERE stato = 'aperta'` (idea di
  mission-control #857), così due giri o un riavvio applicano la scelta **una volta sola**; poi `DecisioneAutomatica`
  con `origine = scadenza`, `scelta = consigliata`, `stato = da_confermare`; riga nel ledger
  `motore.decisione.automatica` con l'etichetta «deciso, da confermare».
- **Il capo vince:** una risposta registrata prima dell'aggiornamento condizionato chiude la domanda e la scadenza non
  fa nulla (comportamento di shep #924).
- Le categorie riservate non hanno `scade_il` (il contratto lo vieta già): restano `aperte`, il loro `ramo` è
  `fermo`, gli altri rami proseguono. `domande.rami_fermi()` dà l'elenco al motore (MZ5).
- `conferma(decisione_id)` e `cambia(decisione_id, scelta)`: la seconda scrive `nuova_scelta`, riga nel ledger, e
  restituisce le tappe toccate perché il motore torni alla fase spec (ritorno 3 della madre; l'esecuzione è di MZ5,
  i pulsanti di MZ9). Una decisione mai confermata resta visibile, non si cancella.

### 3.4 Cassetta durevole

- Tabella `owner_inbox` (migrazione numerata): colonne di `InboxItem` (`owner_inbox.py:20`).
- `OwnerInbox(now="", orologio=None, archivio=None)`: senza archivio si comporta come oggi (i test esistenti restano
  verdi); con l'archivio ogni `enqueue` e ogni `act` scrive, e all'avvio rilegge. Le voci scadute restano scadute.
- `INBOX_KINDS` più `question`; `INBOX_STATES` più `answered`; `ACTIONS` più `answer`. Le voci `question` portano in
  `resource_ref` l'id della domanda: opzioni e consigliata stanno nella domanda, non nella voce.
- Collegamento: una riga in `server.py` vicino a `:549` passa l'archivio di `STORE` a `cognitive_service.inbox`. È un
  file caldo: la regia mette MZ1 in serie con le tappe aperte che toccano `server.py`.

### 3.5 Esempi (`esempi_motore`)

- Scritti dal plugin `triage` con la porta `registra_esempio` del `Contesto` e chiusi dal nucleo (`esempi.chiudi`)
  quando la domanda si chiude: risposta del capo, scadenza, già decisa, tecnica assegnata.
- La porta redige sempre (`redact` e poi `scrub`) prima di scrivere: il plugin non può dimenticarlo. Un valore
  sentinella di un vault finto non compare mai nella tabella (criterio 39).
- Locali, mai in uscita: nessuna rotta e nessun `egress` li legge in MZ1.

## 4. Contratti tra i moduli

Tutti con `schema_version`, riga in `.cline/memory/contract-registry.md`, schema in `schemas/contracts/`, test in
`tests/contracts/test_motore_contratti.py`.

| Contratto | Cambio | Dettaglio |
|---|---|---|
| `Domanda` (`motore-domanda`) | **aggiunta** di campi facoltativi: `progetto_id`, `ramo`, `stato` (`aperta`, `risposta`, `decisa_auto`, `gia_decisa`, `assegnata`) | lettori vecchi ignorano i campi nuovi (`_Contratto.from_dict`, `contracts/motore.py:198`); lo schema JSON va aggiornato (`additionalProperties: false`). Nuova regola: `scade_il` richiede una `consigliata` (l'informazione scade solo con un'opzione sicura, madre 3.3) |
| `Esempio` (`motore-esempio`, **nuovo**) | `id`, `tipo` (`domanda`, `esito`), `fase`, `ingresso` (redatto), `scelta`, `esito`, `fonte`, `creato_il`, `chiuso_il` | sostituisce lo `schemas/motore/esempio.schema.json` del piano: un tipo nuovo va nel registro (regola del piano, «Contratti nuovi») |
| `OrigineDecisione` | **aggiunta** `gia_deciso` solo se il capo sceglie l'opzione 1 della scelta 3 | |
| `PORTE` (`protocollo.py:16`) | **aggiunta** `registra_esempio(tipo, ingresso, scelta, fase) -> id` e `ingresso(nome) -> Any` | `ingresso` dà al plugin i dati dichiarati in `Dichiarazione.ingressi`; oggi nessun plugin riceve dati. `protocollo.py` non è nei file «Tocca» del piano: deviazione necessaria, scritta nella PR |
| Uscita del plugin `triage` | `Esito.uscite = {"tipo", "categoria", "certo", "regola"}` | `regola` è il nome della regola che ha deciso, per il ledger e gli esempi |
| Uscita del plugin `fase_idea` | `Esito.uscite = {"domande": [Domanda.to_dict(), …]}` | |
| `FonteDecisioni` (Protocol in `domande.py`) | `cerca(testo) -> Preferenza | None` | MZ1: quaderno; MZ2: profilo |
| `OwnerInbox` | costruttore con `orologio` e `archivio` facoltativi | firma attuale invariata |

Permessi e audit: nessuna azione verso l'esterno. Ogni azione nuova (accodata, tecnica, già decisa, decisione
automatica, conferma, cambio) scrive una riga in `ledger.write` con `actor="agente"` o `"operatore"`; `Ledger.verify`
resta valido (criterio 29). Gli override delle soglie si leggono con `permissions.setting` (madre 2.4), mai dal plugin.

## 5. Criteri di accettazione (verificabili)

| # | Criterio | Test |
|---|---|---|
| A1 (madre 7) | 20 domande vere del quaderno (`tests/motore/fixtures/domande_quaderno.json`, dati finti o già pubblici nel repo) hanno il tipo atteso; incerto = `informazione_mancante` | `tests/motore/test_triage.py::test_triage_insieme_fisso` |
| A2 | Una domanda tecnica con categoria riservata (es. una dipendenza nuova) va al capo | `test_triage.py::test_categoria_riservata_prima_del_tipo` |
| A3 (madre 8) | Una domanda già decisa nel quaderno non arriva in `OwnerInbox` come domanda aperta; la riga del ledger cita la data | `tests/motore/test_domande.py::test_domanda_gia_decisa_non_si_accoda` |
| A4 | Somiglianza sotto soglia = si chiede | `test_domande.py::test_somiglianza_debole_si_chiede` |
| A5 (madre 9) | Orologio finto: a scadenza la consigliata è scelta, ledger con «deciso, da confermare», le domande di altri rami restano lavorabili | `tests/motore/test_regola_ora.py::test_regola_dell_ora` |
| A6 | Due giri di `applica_scadenze` e un riavvio fra i due: una sola decisione | `test_regola_ora.py::test_scadenza_una_volta_sola` |
| A7 | Risposta del capo prima del giro: la scadenza non fa nulla | `test_regola_ora.py::test_il_capo_vince` |
| A8 (madre 10) | Per ognuna delle 11 categorie riservate la scadenza ferma solo quel ramo (un caso per categoria) | `test_regola_ora.py::test_scadenza_ramo_riservato_si_ferma` |
| A9 | `scade_il` senza `consigliata` è rifiutata | `tests/contracts/test_motore_contratti.py` |
| A10 | La cassetta sopravvive al riavvio (stesso file SQLite, oggetto nuovo); senza archivio si comporta come oggi | `tests/test_owner_inbox_durevole.py` |
| A11 (madre 39) | Ogni domanda smistata scrive un esempio valido contro lo schema; il valore sentinella del vault finto non c'è | `tests/motore/test_esempi.py::test_esempi_raccolti_e_redatti` |
| A12 (madre 40) | `pyproject.toml` senza `alembic`, `sqlalchemy`, `dspy`; le migrazioni nuove vanno avanti, indietro e avanti | `test_esempi.py::test_nessuna_libreria_migrazioni_e_dspy`, `tests/test_migrazioni.py` |
| A13 | Valori vuoti: testo vuoto rifiutato con messaggio italiano; opzioni vuote → `informazioni_senza_opzione`; quaderno vuoto o assente → si chiede | `test_domande.py::test_valori_vuoti` |
| A14 | I due plugin passano il controllo statico (`problemi_plugin` vuoto) e, a flag spento, il registro non li esegue | `tests/motore/test_plugin_domande.py` |
| A15 (madre 29, 30) | Ogni azione nuova lascia una riga e `Ledger.verify` è valido; nessun segreto in ledger, esempi e log | `test_domande.py::test_ledger_verificabile`, `::test_nessun_segreto_in_uscita` |
| A16 | `fase_idea`: un brief con K marcatori dà min(K, N) domande chiuse, nell'ordine del brief; nessun marcatore = nessuna domanda | `tests/motore/test_fase_idea.py` |

Tutti senza rete e senza token; Python 3.10. Ogni test «Test prima» in un commit separato, con il rosso riportato
nella PR (regola del piano).

## 6. Tappe di massima

Il lavoro è più grande di una tappa Sonnet sotto i 120 turni (circa 14 file) e una parte è contratto tra moduli.
Proposta (decisione tecnica, non del capo): due tappe in serie.

| Tappa | Modello | Crea | Tocca | Test prima |
|---|---|---|---|---|
| **MZ1a** contratti, porte, cassetta durevole | Opus (contratti tra moduli) | `tests/test_owner_inbox_durevole.py`, `schemas/contracts/motore-esempio.schema.json` | `contracts/motore.py` (`Domanda`, `Esempio`), `schemas/contracts/motore-domanda.schema.json`, `motore/protocollo.py` (`PORTE`), `migrazioni.py` (2: domande, decisioni, cassetta; 3: `esempi_motore`), `owner_inbox.py`, `store.py` (archivio), `server.py` (una riga), `contract-registry.md`, `tests/contracts/test_motore_contratti.py`, `tests/test_migrazioni.py` | A9, A10, A12, contratti |
| **MZ1b** triage, regola dell'ora, esempi, plugin † | Sonnet | `motore/domande.py`, `motore/esempi.py`, `motore/plugin/__init__.py`, `plugin/triage.py`, `plugin/fase_idea.py`, `schemas/motore/chiarimento.md`, `tests/motore/fixtures/domande_quaderno.json`, `tests/motore/test_triage.py`, `test_domande.py`, `test_regola_ora.py`, `test_esempi.py`, `test_fase_idea.py`, `test_plugin_domande.py` | `motore/registro.py` (`PREDEFINITI`), `feature_flags.py` (`motore_triage`, `motore_fase_idea`), `schemas/motore/soglie.default.json` (`motore.gia_deciso_min_parole`, `motore.domande_per_giro`), `THIRD_PARTY_NOTICES.md` (spec-kit, shep) | A1-A8, A11, A13-A16 |

Note per la regia:
- MZ1b è la tappa † dell'onda O3 (file condivisi dei plugin); MZ4b e MZ4d non toccano i file di MZ1a (verificato sul
  piano: `forge_adattatori/github.py`, `durable_execution.py`, `mission.py`, `long_running_runtime.py`).
- I numeri delle migrazioni si fissano all'unione: se un'altra tappa ne ha già preso uno, si rinumera prima di unire
  (il test del runner lo scopre).
- Deviazioni dal piano da scrivere nelle PR: `protocollo.py`, `contracts/motore.py`, `store.py` e una riga di
  `server.py` in più; schema dell'esempio in `schemas/contracts/` invece di `schemas/motore/`; `contracts/schedule.py`
  non si tocca.

## 7. Fuori scopo

Previsione e profilo (MZ2); domande raccolte in un solo gruppo dal controllo preventivo (MZ3b); esecuzione del ritorno
alla fase spec dopo un cambio (MZ5); domande e pulsanti in plancia, rotte `/api/motore` (MZ9); esportazione degli
esempi e DSPy (MZ13).

## 8. Scelte del capo

Solo scelte di prodotto; i dettagli tecnici sono decisi sopra. Consigliata sempre per prima.

**Scelta 1 — Chi riconosce il tipo di una domanda in MZ1**
1. **Solo regole scritte da noi, zero costi; un caso incerto arriva a te come «informazione mancante».** All'inizio ti
   arriva qualche domanda in più; gli esempi raccolti servono poi a DSPy (MZ13) per migliorare con una misura.
   (consigliata: costo zero, prudente, e già previsto dalla tua decisione 4 sulle librerie)
2. Regole più un modello economico a pagamento sui soli casi incerti: meno domande a te, qualche centesimo per
   domanda dentro il tetto di 1 € per tappa, test sempre con modello finto.
3. Regole più un modello locale sui casi incerti: zero costi di API, ma serve un modello installato sul PC e occupa RAM.

**Scelta 2 — Quante domande ti arrivano insieme nella fase idea**
1. **Al massimo 5 per giro, le più importanti prima; le altre al giro dopo** (come spec-kit; soglia
   `motore.domande_per_giro`, cambiabile). (consigliata: non ti sommerge e non ti interrompe a ogni domanda)
2. Tutte insieme in un solo blocco.
3. Una alla volta.

**Scelta 3 — Quando il motore trova che una domanda l'hai già decisa (quaderno, poi profilo)**
1. **Applica la tua decisione passata, cita la data e la segna «deciso, da confermare»:** la vedi e la puoi cambiare,
   ma il lavoro non si ferma; per le categorie riservate (dipendenze, segreti, spesa…) ti chiede comunque, con la
   decisione passata come consigliata. (consigliata: protegge dai falsi «già deciso» senza interromperti)
2. Applica la decisione in silenzio, solo una riga nel registro (lettera della spec madre: meno rumore, ma un errore
   di somiglianza resta invisibile).
3. Te la chiede sempre, mostrando la decisione passata come consigliata.
