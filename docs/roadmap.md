# Roadmap

Stato e prossimi passi. Lo stato verificato del codice è in `docs/STATO-SVILUPPO.md` (7 dicembre 2026); le
decisioni e le domande aperte in `docs/idee/quaderno.md`.

## Adesso
Traguardo (08/12/2026, uso personale): nucleo con modello vero, agenti di codice esterni, più agenti, modelli
locali. Dettagli nel quaderno.
1. **Allineamento del repo:** chiuso (09/12/2026): `master` cancellato dopo l'analisi, PR #1 chiusa, si porta il buono
   per tappa.
2. **Piano delle tappe verso il traguardo:** prima missione vera con un modello via API (tetto 10 € al mese), nucleo
   + Synapse/Weave insieme; uffici siti e sportello clienti da eliminare con l'ok del capo sui file.
3. **Spec «Plancia della squadra» approvato dal capo (08/12/2026)** (`docs/superpowers/specs/2026-12-08-plancia-squadra-design.md`).
4. **Piano «Plancia della squadra» approvato dal capo (08/12/2026)** (`docs/superpowers/plans/2026-12-08-plancia-squadra.md`,
   30 tappe S01–S25, una PR ciascuna, registro nel piano). S01 (PR #10), S04 (PR #9), S02 (PR #13), S03 (PR #12), S05 (PR #16), S11 (PR #15), S06 (PR #18), S12 (PR #19), S07 (PR #24), S13 (PR #25), S08 (PR #27), S14a (PR #28), la tappa extra I13 (PR #20) e PG0a «Recinto» (PR #31) fatte il 09/12/2026: T1, T2, T3, T4, T5, T6 e T6bis chiusi. Potatura P (PR #22): 26 moduli tolti; lo studio del secondo giro, `docs/riuso/potatura-giro-2.md`, aspetta la decisione del capo. T7 chiuso il 10/12/2026: S09 fusione semantica, livelli 1–2 (PR #33; #40 corregge un finto nei test, ma il test rafforzato dell’annidamento è ancora solo sul branch `s09-fix`, commit `264e66b`: da portare su `main`) e S14b server del pannello (PR #35; il pulsante «Approva piano» aspetta la nuova interfaccia). Guardie contro le regie ferme: PR #39. PG0b «Filtro d'uscita» chiusa il 10/12/2026 (PR #44, #45, #47). PG0c fatta il 10/12/2026: login SSO con Google (PR #53) e hash interi con la redazione dei dati personali (PR #54). Prossimo passo: **S14c** e poi i debiti T5. I debiti T5 (D1, D2 nel registro del piano) restano da fare prima di S22.

5. **Spec «Progetti» approvata dal capo (09/12/2026)** (`docs/superpowers/specs/2026-12-09-progetti-design.md`, risposte
   consigliate alle 4 domande). **PG0a «Recinto» unita (PR #31):** agenti `terminal` e terminale degli agenti non leggono più `data/` (Docker o sì del capo, gate `fuori_recinto`); file riservati esclusi dai modelli; limiti nel quaderno. PG0b è fatta (filtro d'uscita `egress.outbound` su tutte le uscite, gate degli argomenti dei connettori); PG1–PG10 dopo S19 (piano, sez. 2ter). Spec in scrittura: nuova plancia.
   Più squadre in parallelo: spec congelata come bozza di direzione, non approvata (09/12/2026), da riverificare a S19
   (`docs/superpowers/specs/2026-12-09-piu-squadre-bozza.md`).
6. **Prototipo v7 della plancia approvato dal capo (10/12/2026)** (`docs/plancia/prototipo-v7.html`, requisiti per S14b in `docs/plancia/requisiti-dal-prototipo.md`).
7. **Piano «Motore del progetto» (11/12/2026)** (`docs/superpowers/plans/2026-12-11-motore-progetto.md`, tappe da MZ0a,
   registro nel piano): MZ0a fa contratti, registro dei plugin e dati del motore, dietro il flag `motore_progetto` spento.
8. **Piano «Ambienti di lavoro e sessioni degli agenti» (11/12/2026)**
   (`docs/superpowers/plans/2026-12-11-ambienti-sessioni.md`, tappe AS, registro nel piano).
9. **Blocco «Fondamenta motore e ambienti» chiuso (11/12/2026):** MZ0a (PR #68), AS0 (PR #69), AS-T1 (PR #71) e
   MZ0b (PR #70); retrospettiva in `docs/ottimizzazione/fondamenta.md`. Prossimi passi:
   - motore: MZ1, MZ2 e MZ3 aspettano lo spec figlio; le tappe seguenti vanno nell'ordine del piano;
   - ambienti: AS1 (aspetta PG2), poi AS2 e seguenti; AS-T2 dopo AS1, AS3b e AS4b;
   - ~~prima di AS1 e AS4a: la domanda sulle transizioni mancanti~~ chiusa con la decisione 19.1 (PR #76).

## Rischi della prima CI
- Controlli attesi: 4 controlli `quality` di un run `pull_request` (uno per versione di Python; `push` solo su
  `main`), un solo workflow. Se la matrice cambia, si cambia `CONTROLLI_ATTESI`.
- `ruff format --check` con il ruff più recente segnala 8 script esistenti già su `main` (`backup_locale`,
  `benchmark_baseline`, `quality_gate`, `run_browser_suite`, `run_t011b_smoke`, `run_t011c_export`,
  `verify_compute_control`, `weave_real_provider_smoke`). Ruff non ha versione fissata in `[dev]`.
- `STATO-SVILUPPO.md` segnala espressioni che richiedono Python 3.12, mentre la CI prova anche 3.10 e 3.11.

## Poi: ordine di ripresa (da `STATO-SVILUPPO.md`)
Ogni punto passa dalle sei fasi del flusso (idea, riuso, spec, piano, esecuzione, fine).
1. Recupero di una missione interrotta (`test_long_running_runtime`, `test_recovery_controller`).
2. Ricerca dei file, allegati, notifiche e prova del terminale.
3. Prove di simulazione e punteggio, poi verifica completa.
4. Percorso dalla plancia con un modello configurato, provato sul PC.
5. Due agenti sul lavoro condiviso.

## Fatto
- 10/12/2026: G1, ganci in uscita tolti (domanda 12.1): `events.py`, rotte `/api/events/hooks`, metodi dello Store; la tabella resta nei DB vecchi, non letta.
- 08/12/2026: metodo di lavoro di Carlo unito (PR #2); CI attiva e verde (PR #3); branch già uniti cancellati.

## Debiti noti
- Weave §12.5 (S07): `IbctBook.verify` non sa chi ha eseguito i test, quindi un agente potrebbe attestare i propri. Da chiudere in S10b (S08 ha l'esecutore dei controlli): `verify` accetta solo prove di `CausalFeed.record_test_run(executor=...)` con esecutore diverso dall'autore. §12.6: in S08 i controlli girano in cartella temporanea e ambiente ripulito, ma la rete non è isolata dal sistema operativo (S16a).
- Motore, scansione dei plugin (#68): `from re import compile` è rifiutato (falso positivo di `NOMI_VIETATI`);
  `datetime.datetime.now()` passa (va usata la porta `clock`); la scansione non è una sandbox (isolamento in MZ12).
- Motore, contratti e test (#68): `Esito` non è hashable e ha `uscite` modificabili; il test del criterio 6 usa un
  elenco di file scritto a mano.
- Ambienti e sessioni (#69): `authorize` non redige il dettaglio (tocca a chi chiama, AS4a); la ripresa col freno
  tirato va bloccata dal servizio delle sessioni con `Gate.may_start` (AS4a); il «chiedi sempre» di `fuori_recinto`
  vale solo per chi passa da `authorize` (`enclosure.prepare` è invariato).
- S19, coda degli ok (`OwnerInbox`): sta in memoria e si perde al riavvio della plancia; da chiudere presto (vista in PG1, non toccata dai contratti di Progetti).
- Test instabile (visto in #69): `TestCodeHttp::test_completion_is_available_over_http` può dare errore al teardown
  per una connessione bloccata; da solo passa.
- Motore, flussi (#70): `ok-capo` è una stringa nelle evidenze, non legata a un'approvazione di `gate.py`
  (MZ1/MZ5); `query_only` sul database più nuovo si mette dopo la creazione di schema e semi (`store.py`);
  `waiting_dependency` non ha l'uscita `cancelled`, quindi il riavvolgimento non ferma una figlia in quello stato;
  l'esito da `waiting_input` è in due passi non atomici; un secondo `waiting` dà `PolicyError` e la seconda domanda
  non finisce nelle reviews.
- Shell (#71): con git installato da scoop (`apps\git\current\cmd`) Git Bash non viene trovata (AS-T2);
  `terminal_sessions._PROFILES` non è allineato a `shells.catalog`.
