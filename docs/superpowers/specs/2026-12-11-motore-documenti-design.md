# MZ3 — Fasi di documento: riuso, spec, piano: spec figlia di design (11/12/2026)

Stato: **bozza, in attesa del capo** (fase 3 del flusso, solo documenti). Spec madre:
`docs/superpowers/specs/2026-12-10-motore-progetto-design.md` (sez. 2.1, 2.6, 3.10 riga L5; righe F7, F8, F9; criteri
11, 14, 15; tappa MZ3 della sez. 6). Sorelle: MZ1 `2026-12-11-motore-domande-design.md` (approvata) e MZ2
`2026-12-11-motore-preferenze-design.md` (bozza, PR #92). Piano: `docs/superpowers/plans/2026-12-11-motore-progetto.md`,
sezione «MZ3». Codice letto a `main` = `aeaf8eb`; ogni `file:riga` qui sotto è stato cercato con grep su quel commit.

**Temi riservati (regola del capo, MZ1 sez. 3.2).** Nessun pezzo di MZ3 decide da solo su un tema riservato. La spec
la approva sempre il capo (categoria `spec`); una dipendenza nuova dichiarata nel piano è una domanda di categoria
`dipendenze`; un cambio di principi o di sezioni obbligatorie è una domanda di categoria `regole`. Nessuna di queste
scade. Le scelte della sez. 8 che toccano temi riservati restano domande al capo.

## 1. Scopo e se vale la pena

Oggi le fasi riuso, spec e piano le fa la regia a mano: scrive i documenti, li controlla rileggendoli e se ne accorge
tardi quando manca una sezione, un criterio non ha un test o due tappe in parallelo toccano lo stesso file (l'errore
che i piani di Ryzhuk OS evitano con la regola «agenti in parallelo solo su file disgiunti»). MZ3 rende questi controlli
parte del motore:
- **riuso (F7):** la mappa `docs/riuso/<nome>.md` diventa un'uscita tipizzata (`RigaRiuso`) controllata dalle stesse
  regole di `scripts/verifica_riuso.py`, senza una seconda copia;
- **spec (F8):** uno scheletro generato con `templates.render` e un controllo che rifiuta la spec senza una sezione
  obbligatoria, con un criterio senza test o con un criterio fuori dalla forma «quando X, il sistema Y» (principio
  `criteri_verificabili` di `schemas/motore/principi.json`);
- **piano (F9):** il `Piano` tipizzato (esiste già, MZ0a) si legge dal file del piano, si controlla (ciclo di
  dipendenze, tappe parallele sullo stesso file, coerenza con i criteri della spec) e il **registro di avanzamento si
  genera** dal `Piano` invece di scriverlo a mano;
- **ritorno dopo un cambio (criterio 11):** quando il capo cambia una decisione, MZ3 dà l'elenco delle tappe toccate
  e riporta il run alla fase spec con `WorkflowEngine.riavvolgi` (esiste, MZ0b).

**Vale la pena per uso personale? Sì, con un limite da dire.** Il guadagno è sui rossi evitati: una tappa che parte con
un file in conflitto o un criterio senza test costa un giro di CI e di revisione (decine di migliaia di token); i
controlli di MZ3 sono testo puro, costo zero e senza modelli. Il limite: come MZ1, MZ3 consegna funzioni e plugin
provati nei test; chi li chiama nel giro del progetto è MZ5. Fino ad allora il guadagno si ha solo se la regia usa a
mano lo script di controllo (scelta 2). Prerequisito di MZ3b (controllo preventivo: legge `risorse_esterne` e
`dipendenze_nuove` del `Piano`).

Esiste già? In parte, e si riusa (sez. 2): il controllo del riuso c'è (`scripts/verifica_riuso.py`), il tipo `Piano` c'è,
il riavvolgimento c'è. Fuori: spec-kit (MIT) fa la stessa catena spec → piano → task con un comando di analisi della
coerenza (`templates/commands/analyze.md`), ma è un insieme di prompt per un agente, non un controllo deterministico:
se ne prendono le regole di coerenza (requisiti senza task, task senza requisito, criteri non verificabili), non il
codice.

## 2. Cosa c'è già (verificato) e cosa manca

| Pezzo | Dove | Stato |
|---|---|---|
| Fasi riuso, spec, piano con plugin `fase.riuso`, `fase.spec`, `fase.piano` e uscita obbligatoria | `schemas/motore/fasi.json` (righe delle fasi `riuso`, `spec`, `piano`) | c'è; i plugin **mancano** (`ryzhuk_os/motore/plugin/` non esiste) |
| `Tappa` (id, titolo, dipendenze, file_toccati, stato, branch, pr, spec, modello) | `ryzhuk_os/contracts/motore.py:255` | c'è; rifiuta solo la dipendenza da sé stessa (`:274-275`) |
| `Piano` (tappe, `risorse_esterne`, `dipendenze_nuove`) | `contracts/motore.py:284` | c'è; rifiuta id ripetuti e dipendenze verso tappe assenti (`:302-309`); **non** rifiuta cicli né tappe parallele sullo stesso file |
| Principi fissi | `schemas/motore/principi.json` (9 principi, fra cui `criteri_verificabili`), `motore/dati.py:38` `carica_principi` | c'è |
| Generatore di testo | `ryzhuk_os/templates.py:37` `render(text, context)` | c'è; accetta variabili nuove nel contesto: **non serve cambiarlo** |
| Controllo delle mappe di riuso | `scripts/verifica_riuso.py:52` `problemi(testo)`, test in `tests/test_verifica_riuso.py` | c'è; solo `re`, nessun accesso a file dentro `problemi` |
| Riavvolgimento | `ryzhuk_os/durable.py:177` `RIAVVOLGIMENTI`, `:1570` `WorkflowEngine.riavvolgi(order, a_stato, motivo, attore)` | c'è (MZ0b): evento `rewound`, passi invalidati, riga nel ledger, ripartenza con l'ok del capo |
| Porte del plugin | `motore/protocollo.py:16` `PORTE` | **manca** `ingresso(nome)`, prevista da MZ1 (sez. 4) e usata da MZ2 |
| Controllo statico dei plugin | `motore/controllo.py:48` `NOMI_PER_MODULO` | un plugin importa solo `contracts.motore`, `protocollo` e moduli di calcolo (`re`, `json`, `string`…): non `templates`, non `scripts`, non `graphlib`, niente `open` |
| Registro e flag | `motore/registro.py:32` `PREDEFINITI` (vuoto); `feature_flags.py:27` `motore_progetto` | si aggiunge una riga per plugin |
| Dati del motore | `motore/dati.py:17` `CARTELLA`, `:21` `_leggi` | c'è; si aggiunge un lettore per un file nuovo |
| Agente del riuso | `.claude/agents/ricercatore-riuso.md` | c'è; lo lancia MZ5, non MZ3 |
| `DependencyScheduler` | `ryzhuk_os/scheduler.py:40` | **non si usa in MZ3**: lavora su `work_orders.WorkOrder` in stato `ready`/`assigned` (`:85-88`), non su un `Piano`, e non cerca cicli; servirà a MZ5 quando le tappe diventano ordini figli |
| `ProjectIntelligenceService` | `ryzhuk_os/project_intelligence/service.py:22` | **non si usa in MZ3**: è il grafo di conoscenza dei progetti (Progetti); la ricerca di riuso la fa l'agente in MZ5 |
| `DynamicWorkflow` | `ryzhuk_os/dynamic_workflow.py:48` | **non si usa in MZ3**: segnali di un flusso in corso, non validazione di un piano |

Da fuori (licenze lette l'11/12/2026; github/spec-kit, MIT, commit `b10918f`):
- `templates/commands/analyze.md`: i controlli di coerenza (requisito senza task, task senza requisito, criterio non
  verificabile, segnaposto rimasti) → riscritti come regole in `fase_spec` e `fase_piano` (idea, modo (b));
- `templates/tasks-template.md`: `[P]` = «file diversi, nessuna dipendenza» → è la stessa regola del criterio 15;
- `templates/spec-template.md`: sezioni obbligatorie e criteri numerati → spunto per lo scheletro; la nostra forma
  resta quella di MZ1 (scelta 1). Niente CLI, niente dipendenza.

Correzioni e deviazioni rispetto al piano, scritte qui perché le ha trovate la verifica (il piano non si modifica):
- **`templates.py` non si tocca** (il piano lo mette in «Tocca»): `render` accetta già variabili nuove; i modelli sono
  dati in `schemas/motore/modelli/`.
- **`principi.json` esiste già** (MZ0a): MZ3 non lo crea.
- **La porta `ingresso`** è di MZ1a nel piano, ma MZ3 è nell'onda O2 e MZ1 nella O3: senza `ingresso` un plugin non
  riceve il testo da controllare (`open` è vietato dal controllo statico). MZ3 la aggiunge con la firma di MZ1 sez. 4;
  MZ1a aggiunge solo `registra_esempio`. Decisione tecnica, da scrivere nella PR.
- **Contratti e schemi** (`contracts/motore.py`, `schemas/contracts/motore-*.schema.json`, `contract-registry.md`,
  `protocollo.py`, `scripts/verifica_riuso.py`) non sono nei file del piano: servono, sez. 6.

## 3. Disegno

### 3.1 Moduli e responsabilità

| File | Ruolo | Note |
|---|---|---|
| `ryzhuk_os/motore/plugin/__init__.py` (nuovo) | pacchetto dei plugin | MZ1 lo prevede; lo crea chi arriva prima |
| `ryzhuk_os/motore/plugin/fase_riuso.py` (nuovo) | **plugin** `fase.riuso`: dall'ingresso `documento` dà le `RigaRiuso` e i problemi | contiene le regole oggi in `verifica_riuso.py` (spostate, non copiate) |
| `ryzhuk_os/motore/plugin/fase_spec.py` (nuovo) | **plugin** `fase.spec`: dagli ingressi `spec` e `sezioni` dà i `Criterio` e i problemi | solo `re` |
| `ryzhuk_os/motore/plugin/fase_piano.py` (nuovo) | **plugin** `fase.piano`: dagli ingressi `piano` e `criteri` dà i problemi | usa `Piano.problemi()` del contratto |
| `ryzhuk_os/motore/piano.py` (nuovo) | **nucleo**: `leggi(testo) -> Piano` dal blocco del file del piano, `registro(piano) -> str`, `tappe_toccate(piano, decisione_id)`, `riapri_per_cambio(...)` | può usare `templates.render`, `durable` |
| `ryzhuk_os/motore/documenti.py` (nuovo) | **nucleo**: `scheletro_spec(...)`, `scheletro_piano(...)` con `templates.render` | non scrive file: restituisce testo; chi scrive è l'agente (MZ5) |
| `schemas/motore/documenti.json` (nuovo) | sezioni obbligatorie di spec e piano, forma dei criteri | dato, non codice (madre 2.1); letto da `dati.carica_documenti()` |
| `schemas/motore/modelli/spec.md`, `piano.md` (nuovi) | modelli con segnaposto `{{…}}` | struttura di MZ1 (questa famiglia di spec) |
| `scripts/verifica_riuso.py` | diventa un involucro: importa `problemi` da `fase_riuso` | `tests/test_verifica_riuso.py` resta invariato e verde |

Perché i controlli del piano stanno nel contratto: il plugin non può importare `motore/piano.py` (controllo statico) e i
due invarianti (niente cicli, niente parallele sullo stesso file) sono proprietà del tipo. `Piano.problemi()` restituisce
l'elenco invece di alzare un errore nel costruttore: un piano sbagliato si può ancora leggere e mostrare al capo con i
messaggi; e un `Piano` già salvato non diventa illeggibile (regola di compatibilità, madre 2.3).

### 3.2 Fase riuso (`fase.riuso`)

- Ingresso `documento`: il testo di `docs/riuso/<nome>.md` (lo legge il nucleo, MZ5).
- Regole: quelle di `verifica_riuso.problemi` oggi (riga `Commit:`, colonne `Id | Modulo | Modo | Sorgente | Licenza |
  Nostro | Note`, modi C/R/P/V/E/N, `file:riga` in Sorgente, licenza nelle righe C, motivo nelle righe N). La licenza si
  **annota**, non blocca nulla (AGENTS.md, «Riuso»).
- Uscite: `{"righe": [RigaRiuso.to_dict(), …], "problemi": [...]}`; stato `fatto` senza problemi, `fallito` con almeno uno.
- Documento vuoto o senza tabella = `fallito` con «manca la tabella del riuso» (una mappa con la sola riga N è valida:
  «nessun pezzo utile» è un esito ammesso).

### 3.3 Fase spec (`fase.spec`)

- Ingressi `spec` (testo) e `sezioni` (da `documenti.json`, chiave `sezioni_spec`).
- Regole, ognuna con un messaggio italiano:
  1. ogni sezione obbligatoria c'è come titolo `## n. <nome>` (confronto senza maiuscole e accenti);
  2. la sezione dei criteri ha una tabella `| # | Criterio | Test |` con almeno una riga;
  3. ogni criterio ha un test che nomina un file `test_*.py` o una funzione `test_*` (le forme abbreviate di MZ1,
     come `test_piano.py::test_…`, valgono);
  4. ogni criterio ha la forma «quando X, il sistema Y» (espressione in `documenti.json`, chiave `forma_criterio`:
     comincia con «Quando» e dopo la prima virgola c'è altro testo; il resto lo giudica la revisione, non una regola);
     niente segnaposto rimasti (`{{…}}`, `[DA CHIARIRE: …]`, `TODO`);
  5. id dei criteri unici.
- Uscite: `{"criteri": [Criterio.to_dict(), …], "problemi": [...]}`.
- **La spec non si approva da sola:** un esito `fatto` vuol dire «controlli passati»; il passaggio da `risk_assessed` lo
  dà solo il capo (madre sez. 4, «Approvare idea, spec, prodotto: solo capo»), con una `Domanda` di categoria `spec` che
  non scade. La crea il giro del motore (MZ5) con `domande.smista` di MZ1.

### 3.4 Fase piano (`fase.piano`) e modulo `piano.py`

- **Formato:** il file del piano resta markdown per chi legge; il `Piano` sta in un solo blocco di codice con
  l'etichetta `json piano`, nello stesso file (una sola fonte). `piano.leggi(testo)` estrae il blocco e chiama `Piano.from_dict`; nessun blocco o
  due blocchi = errore italiano.
- **`Piano.problemi()`** (contratto), ogni voce un messaggio:
  - ciclo di dipendenze (DFS sul grafo delle tappe; `graphlib` non serve), con le tappe del ciclo;
  - due tappe **parallele** (nessuna delle due raggiunge l'altra seguendo le dipendenze) con un file in comune in
    `file_toccati` (confronto sui percorsi normalizzati, `./` e `\` tolti);
  - una tappa con `dipendenze_nuove` non elencate anche in `Piano.dipendenze_nuove` (L5: ok del capo una sola volta, al
    piano).
- **Coerenza spec-piano** (nel plugin, ingresso `criteri` dalla fase spec): ogni criterio della spec è coperto da almeno
  una tappa (`Tappa.criteri`); ogni id in `Tappa.criteri` esiste nella spec; ogni `Tappa.spec` non vuoto coincide con
  `Piano.spec`. Le stesse regole di copertura di spec-kit `analyze` (requisito senza task, task senza requisito).
- **Registro generato:** `piano.registro(piano)` dà la tabella `| Tappa | PR | Stato |` nell'ordine delle dipendenze, con
  la PR (`#n` o vuoto) e lo stato della `Tappa`; testo identico a ogni chiamata con lo stesso `Piano` (niente date).
  Token e durata delle tappe restano scritti a mano dalla regia: non sono nel `Piano`.
- **Dipendenze nuove (L5, parte di MZ3):** `Piano.dipendenze_nuove` non vuoto vuol dire una sola domanda al capo,
  categoria `dipendenze`, al piano. MZ3 dà il dato; la domanda unica e il raggruppamento sono di MZ3b.
- **Approvazione del piano:** chi muove `planned → approved` è la scelta 3. Qualunque opzione si scelga, il piano non
  passa ad `approved` con problemi aperti.

### 3.5 Ritorno dopo un cambio di decisione (criterio 11)

- `Tappa.decisioni`: id delle domande o decisioni su cui la tappa si regge (campo nuovo, facoltativo).
- `piano.tappe_toccate(piano, decisione_id) -> tuple[str, ...]`: le tappe che citano la decisione più tutte quelle che
  ne dipendono, anche indirettamente, nell'ordine del piano. Una decisione che nessuna tappa cita = elenco vuoto.
- `piano.riapri_per_cambio(engine, order, piano, decisione_id)`: se l'elenco non è vuoto chiama
  `engine.riavvolgi(order, "risk_assessed", motivo, attore="capo")` con `motivo` fatto di soli id
  («cambio della decisione <id>: tappe <id>, …»), mai il testo della risposta; restituisce l'elenco. Il riavvolgimento
  scrive già il ledger e chiede l'ok del capo prima di ripartire (`durable.py:1570`). Con l'elenco vuoto non riavvolge.
  Da uno stato fuori da `RIAVVOLGIMENTI` (per esempio `human_approval` in poi) l'errore di `riavvolgi` arriva al
  chiamante così com'è: MZ3 non lo aggira.
- Chi la chiama: `domande.cambia` di MZ1 («restituisce le tappe toccate», MZ1 sez. 3.3) usa `tappe_toccate`; la
  chiamata a `riapri_per_cambio` dentro il giro è di MZ5.

### 3.6 Scheletri (`documenti.py`)

- `scheletro_spec(sigla, titolo, data, madre)` e `scheletro_piano(titolo, data, spec)` rendono i modelli di
  `schemas/motore/modelli/` con `templates.render`; le sezioni vengono da `documenti.json`, così modello e controllo
  non si separano (test: lo scheletro passa la regola 1 della sez. 3.3).
- Lo scheletro ha i segnaposto `[DA CHIARIRE: …]` dove serve una decisione: la regola 4 lo rifiuta finché restano,
  e MZ1 (`fase_idea`) sa già trasformarli in domande.

### 3.7 Dati nuovi: percorsi e controllo

MZ3 non crea tabelle, non scrive file e non apre rotte: i plugin e `piano.py` lavorano su testo dato dal nucleo e
restituiscono testo o contratti.

| Dato | Dove passa in MZ3 | Chi lo legge | Controllo |
|---|---|---|---|
| testo di spec, piano e mappa di riuso | ingresso del plugin, in memoria | nessuna rotta, nessun `egress` | i documenti li scrive l'agente in MZ5; vanno nel repo del progetto e su GitHub solo con MZ4 (`egress.outbound`) |
| riga del ledger del riavvolgimento | `durable.py:1570` → `ledger.write` | `GET /api/ledger`, **solo admin** (`server.py:2005`) | `motivo` con soli id, mai testo di risposte o decisioni |

## 4. Contratti tra i moduli

Tutti con `schema_version`, riga in `.cline/memory/contract-registry.md`, schema in `schemas/contracts/`, test in
`tests/contracts/test_motore_contratti.py`. Solo campi aggiunti e facoltativi sui tipi esistenti (madre 2.3).

| Contratto | Cambio | Dettaglio |
|---|---|---|
| `Tappa` (`motore-tappa`) | **aggiunta** di `criteri`, `decisioni`, `dipendenze_nuove` (tuple di testi, vuote di base) | lettori vecchi li ignorano (`_Contratto.from_dict`); aggiornati sia `motore-tappa.schema.json` sia `$defs/tappa` di `motore-piano.schema.json` (`additionalProperties: false`) |
| `Piano` (`motore-piano`) | **aggiunta** del metodo `problemi() -> tuple[str, ...]` | nessun campo nuovo; il costruttore non cambia |
| `Criterio` (`motore-criterio`, **nuovo**) | `id`, `testo`, `test` | `test` non vuoto; il resto lo controlla il plugin |
| `RigaRiuso` (`motore-riga-riuso`, **nuovo**) | `id`, `modulo`, `modo` (C, R, P, V, E, N), `sorgente`, `licenza`, `nostro`, `note` | `modo` in un `Enum`; `licenza` facoltativa (annotazione) |
| `PORTE` (`protocollo.py:16`) | **aggiunta** `ingresso(nome) -> Any` | dà al plugin i dati dichiarati in `Dichiarazione.ingressi`; firma di MZ1 sez. 4 |
| Uscite dei plugin | `fase.riuso`: `righe`, `problemi`; `fase.spec`: `criteri`, `problemi`; `fase.piano`: `problemi` | `problemi` è sempre una lista di testi italiani; vuota = `fatto` |
| `piano.leggi`, `registro`, `tappe_toccate`, `riapri_per_cambio` | nuove, nucleo | interfaccia per MZ1 (`cambia`), MZ3b (preflight), MZ5 (giro) |
| `dati.carica_documenti()` | nuova | legge `documenti.json` come le altre funzioni di `dati.py` |

Permessi e audit: nessuna azione verso l'esterno. L'unica azione che cambia stato è il riavvolgimento, che passa già
dal ledger (`Ledger.verify` valido, criterio 29). I plugin non scrivono nel ledger e non usano `egress`,
`run_program`, `inbox`, `chiedi_segreto`.

## 5. Criteri di accettazione (verificabili)

Nella forma che MZ3 stesso controlla.

| # | Criterio | Test |
|---|---|---|
| B1 (madre 14) | Quando una spec manca di una sezione obbligatoria, il plugin `fase.spec` dà `fallito` con il nome della sezione | `tests/motore/test_fase_spec.py::test_spec_sezioni_obbligatorie` |
| B2 (madre 14) | Quando un criterio non ha test o il test non nomina un `test_*.py` né un `test_*`, il plugin dà `fallito` con l'id del criterio | `test_fase_spec.py::test_criterio_senza_test_rifiutato` |
| B3 | Quando un criterio non ha la forma «quando X, il sistema Y» o restano segnaposto, il plugin dà `fallito` | `test_fase_spec.py::test_forma_dei_criteri_e_segnaposto` |
| B4 | Quando lo scheletro generato da `scheletro_spec` si controlla, il plugin segnala solo segnaposto, mai sezioni mancanti | `tests/motore/test_documenti.py::test_scheletro_coerente_con_le_sezioni` |
| B5 (madre 15) | Quando due tappe parallele toccano lo stesso file, `Piano.problemi()` le nomina; quando una dipende dall'altra, anche indirettamente, nessun problema | `tests/motore/test_piano.py::test_piano_file_disgiunti_e_aciclico` |
| B6 (madre 15) | Quando le dipendenze formano un ciclo, `Piano.problemi()` nomina le tappe del ciclo | `test_piano.py::test_piano_file_disgiunti_e_aciclico` |
| B7 | Quando un criterio della spec non è coperto da una tappa o una tappa cita un criterio inesistente, `fase.piano` dà `fallito` | `tests/motore/test_fase_piano.py::test_coerenza_spec_piano` |
| B8 | Quando una tappa ha una dipendenza nuova assente da `Piano.dipendenze_nuove`, `Piano.problemi()` la nomina | `test_piano.py::test_dipendenze_nuove_dichiarate_al_piano` |
| B9 | Quando lo stesso `Piano` si passa due volte a `registro`, il testo è identico e segue l'ordine delle dipendenze | `test_piano.py::test_registro_generato` |
| B10 | Quando il file del piano ha zero o due blocchi `json piano`, `leggi` alza un errore italiano; con uno dà il `Piano` | `test_piano.py::test_leggi_un_solo_blocco` |
| B11 (madre 11) | Quando il capo cambia una decisione citata da una tappa, `riapri_per_cambio` riavvolge il run a `risk_assessed`, restituisce la tappa e le sue dipendenti, scrive il ledger con soli id e la ripartenza chiede l'ok del capo; con una decisione non citata non riavvolge | `tests/motore/test_piano.py::test_conferma_che_cambia_riapre_i_dipendenti` |
| B12 (F7) | Quando la mappa di riuso viola una regola di oggi, `fase.riuso` dà `fallito` con lo stesso messaggio di `verifica_riuso`; una mappa valida dà le `RigaRiuso` | `tests/motore/test_fase_riuso.py` |
| B13 | Quando `scripts/verifica_riuso.py` gira sulle mappe di `docs/riuso/`, l'esito è quello di oggi | `tests/test_verifica_riuso.py` (invariato) |
| B14 | Quando i valori sono vuoti (spec vuota, piano senza blocco, mappa senza tabella, decisione vuota), la risposta è un messaggio italiano e nessuna eccezione non gestita | `test_fase_spec.py::test_valori_vuoti`, `test_fase_riuso.py::test_valori_vuoti`, `test_piano.py::test_valori_vuoti` |
| B15 (madre 3, 6) | Quando i tre plugin si controllano con `problemi_plugin`, l'elenco è vuoto; quando il flag è spento, il registro non li esegue; i loro `nome` coincidono con `fasi.json` | `tests/motore/test_plugin_documenti.py` |
| B16 | Quando un `Piano` o una `Tappa` vecchi (senza i campi nuovi) si leggono, valgono come prima; lo schema rifiuta campi sconosciuti | `tests/contracts/test_motore_contratti.py` |
| B17 (madre 29, 30) | Quando si riavvolge per un cambio, `Ledger.verify` resta valido e il valore sentinella messo nella risposta del capo non compare nel ledger | `test_piano.py::test_riavvolgimento_senza_testi` |

Tutti senza rete e senza token; Python 3.10. Ogni test «Test prima» in un commit separato, con il rosso riportato
nella PR (regola del piano).

## 6. Tappe di massima

Circa 22 file, e una parte è contratto tra moduli: due tappe in serie (decisione tecnica). I nomi evitano «MZ3b», che
nel piano è già il controllo preventivo.

| Tappa | Modello | Crea | Tocca | Test prima |
|---|---|---|---|---|
| **MZ3.1** contratti, porta, `piano.py` | Opus (contratti) | `motore/piano.py`, `schemas/contracts/motore-criterio.schema.json`, `motore-riga-riuso.schema.json`, `tests/motore/test_piano.py` | `contracts/motore.py` (`Tappa`, `Piano.problemi`, `Criterio`, `RigaRiuso`), `schemas/contracts/motore-tappa.schema.json` e `motore-piano.schema.json` (ripete la tappa in `$defs/tappa`), `contract-registry.md` (`CONTRACT_MODULES` ha già `motore`), `motore/protocollo.py` (`ingresso`), `tests/contracts/test_motore_contratti.py` | B5, B6, B8-B11, B16, B17 |
| **MZ3.2** plugin, scheletri, dati † | Sonnet | `motore/plugin/__init__.py`, `plugin/fase_riuso.py`, `fase_spec.py`, `fase_piano.py`, `motore/documenti.py`, `schemas/motore/documenti.json`, `schemas/motore/modelli/spec.md`, `piano.md`, `tests/motore/test_fase_riuso.py`, `test_fase_spec.py`, `test_fase_piano.py`, `test_documenti.py`, `test_plugin_documenti.py` | `scripts/verifica_riuso.py` (involucro), `motore/dati.py` (`carica_documenti`), `motore/registro.py` (`PREDEFINITI`), `feature_flags.py` (`motore_fase_riuso`, `motore_fase_spec`, `motore_fase_piano`), `THIRD_PARTY_NOTICES.md` (spec-kit, idea, se non già presente); con la scelta 2, opzione 1, anche `scripts/verifica_documenti.py` e il suo test | B1-B4, B7, B12-B15 |

Note per la regia:
- MZ3.2 è la tappa † dell'onda O2 (file condivisi dei plugin): MZ4a non deve toccare `registro.py` né
  `feature_flags.py` nella stessa onda.
- `protocollo.py` lo tocca anche MZ1a (`registra_esempio`): MZ3.1 prima, poi MZ1a parte da `main` aggiornato.
- `scripts/verifica_riuso.py` va lanciato a mano dalla radice sulle mappe esistenti prima del push (deve importare
  `ryzhuk_os` anche fuori dai test; se non può, si aggiunge la radice a `sys.path` nello script).
- Nessuna migrazione: MZ3 non crea tabelle.
- «Nessun file toccato fuori dall'elenco» (accettazione di MZ3 nel piano) vale per le due PR: solo i file di «Crea» e
  «Tocca» qui sopra; lo controlla il revisore. Il controllo automatico del diff di una tappa qualunque è fuori scopo.

## 7. Fuori scopo

Lanciare l'agente del riuso, scrivere davvero spec e piano con un modello e muovere gli stati del run (MZ5); domanda
unica per le dipendenze nuove e controllo di segreti e servizi (MZ3b); esempi delle fasi per DSPy (MZ13, con la porta
`registra_esempio` di MZ1); pulsanti in plancia (MZ9); controllo del diff di una tappa contro `file_toccati` (MZ4c/MZ5).
Nessun cambio a `templates.py`, `scheduler.py`, `durable.py`.

## 8. Scelte del capo

Solo scelte di prodotto; i dettagli tecnici sono decisi sopra. Consigliata sempre per prima. Tutte e quattro toccano
temi riservati (regole del flusso, approvazioni): restano aperte finché il capo non risponde, e nessuna ha un
predefinito che si applica da solo.

**Scelta 1 — Quali sezioni deve avere ogni spec del motore** (tema riservato: regole)
1. **Quelle di MZ1:** scopo e se vale la pena, cosa c'è già, disegno, contratti, criteri, tappe, fuori scopo, scelte del
   capo. (consigliata: è il formato che leggi già e che hai approvato con MZ1; cambiarle dopo vuol dire una domanda
   nuova)
2. Le tre di spec-kit (scenari, requisiti, criteri di successo): più corte, ma senza «se vale la pena» e senza riuso.
3. Un formato corto per i progetti piccoli e quello completo per gli altri (come BMAD): due modelli da tenere allineati.

**Scelta 2 — Dove vale il controllo della spec e del piano** (tema riservato: regole)
1. **Sulle spec e sui piani del motore, più uno script a mano per la regia (`scripts/verifica_documenti.py`) che oggi
   non blocca nulla.** (consigliata: le spec di Carlo già scritte non seguono la forma «quando X, il sistema Y» e un
   blocco in CI le farebbe fallire tutte; lo script dà il guadagno subito, senza aspettare MZ5)
2. Solo sulle spec e sui piani del motore, niente script.
3. Anche in CI su tutte le spec e i piani nuovi in `docs/superpowers/`: più sicuro, ma da domani Carlo deve scrivere i
   criteri nella forma nuova.

**Scelta 3 — Chi approva un piano prodotto dal motore** (tema riservato: approvazioni)
Oggi i piani li approva Carlo da solo per tua decisione (AGENTS.md, 08/12 e 10/12/2026); la domanda è se la stessa
delega vale per il motore, che non è Carlo.
1. **Sì, la stessa delega: la regia del motore lo approva da sola solo se i controlli di MZ3 sono tutti verdi; ogni
   dipendenza nuova del piano ti arriva comunque come domanda, che non scade.** (consigliata: estende una regola già
   decisa da te, con un controllo in più)
2. Sempre tu, anche con i controlli verdi: un'interruzione in più per progetto.
3. Tu solo per i piani con dipendenze nuove, risorse esterne o più di N tappe; gli altri la regia.

**Scelta 4 — Fase riuso per i lavori piccoli** (tema riservato: regole del flusso)
1. **Sempre obbligatoria, ma una mappa con una sola riga «N, nessun pezzo utile» e il motivo basta.** (consigliata:
   rispetta il flusso di AGENTS.md e costa poco)
2. Saltabile sotto una soglia (per esempio meno di 3 file toccati), con una riga nel ledger.
