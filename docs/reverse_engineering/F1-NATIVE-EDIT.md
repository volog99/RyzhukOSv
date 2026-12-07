# F0 → F1 — Native transactional editor for Ryzhuk OS

**Data:** 2026-11-08. **Stato:** implementazione iniziale su branch, non integrata in master.
**Nessun connettore o SDK di OpenHands/Aider; nessuna nuova dipendenza runtime.**
**GitHub Actions:** non invocate; i commit contengono [skip ci]. Non aprire PR con CI automatica senza consenso.

## Sorgenti analizzati

- [OpenHands SDK file editor definition](https://github.com/OpenHands/software-agent-sdk/blob/main/openhands-tools/openhands/tools/file_editor/definition.py), blob SHA 58abf6fc67874be135a59e2b012fb081580c341b, MIT. Contratti dei comandi editing; non importare SDK/Pydantic/Rich.
- [Aider EditBlockCoder](https://github.com/Aider-AI/aider/blob/main/aider/coders/editblock_coder.py), blob SHA 37d40d97c7077fe050670532de48c2a24febcf8a, Apache-2.0. Blocchi search/replace; non importare coder completo.
- Registro dei riferimenti: [F1-sources.json](F1-sources.json). Nessun sorgente esterno copiato; implementazione indipendente delle capacità documentate.

## Cosa è stato implementato

- **ryzhuk_os/native_edit.py**: NativeEditor.propose_replace, propose_write, apply, rollback, recover.
- Proposte con agente, WorkOrder, SHA-256 atteso, diff e identificatore workspace.
- Compare-and-swap e lock **tra processi dello stesso workspace** (fcntl POSIX / msvcrt Windows); solo un agente può aggiornare la stessa revisione.
- Backup privato e journal in **.ryzhuk-native-edits/**; file temporaneo nello stesso volume e os.replace atomico per un singolo file.
- Journal a due fasi prepared -> committed; recover riconcilia transazioni incomplete senza replicare la scrittura.
- Rollback autorizzato solo se l'hash attuale coincide con l'hash della modifica: niente ripristino sopra il lavoro successivo di altri agenti.
- Confinamento root; rifiuto di path non canonici, cartelle riservate, symlink, binari, testo non UTF-8 e file oltre 2 MB.
- La cartella di journal è esclusa dai browser dei file in **files.py** e dalle operazioni self-edit in **selfedit.py**.
- **AgentWorkspace.propose_native_edit / apply_native_edit** richiedono WorkOrder assegnato e attivo; apply richiede callback autorizzativa esterna del sistema e registra l'approvazione prima della mutazione.

## Sicurezza e limiti

- Il nuovo editor non concede permessi né approva modifiche: l'applicazione deve passare una funzione authorize che verifichi capability, perimetro e autorizzazione del proprietario. Non bloccare in attesa di UI mentre il lock è detenuto.
- Protegge solo agenti che usano questa API. Processi esterni che modificano i file fuori dal sistema possono creare conflitti e race. Hardening anti-TOCTOU con dirfd/descriptors ancora da realizzare.
- Il journal contiene copie dei file, quindi potrebbe contenere segreti. Usa directory privata 0700 su POSIX e backup 0600. Evitare sincronizzazione cloud e Git. Proteggere anche contro processi dello stesso utente OS è lavoro successivo.
- Atomicità per singolo file, **non batch multi-file**. Gestione degli orfani, retention backup e crash testing a livello OS ancora da chiudere.
- **Migrazione eseguita su questo branch:** `files.write` (salvataggio dell'operatore dal pannello) ora condivide lock, compare-and-swap e journal; `mission.scrivi_file` passa direttamente da NativeEditor, richiede lo SHA-256 letto prima e il permesso `codice=on`. Nuovi file solo con `nuovo: true`; livello `ask` blocca la missione in attesa di consenso.
- Il salvataggio dall'interfaccia operatore mantiene la compatibilità degli argomenti SHA/mtime e del risultato `size, mtime, sha256`; per file in nuove sottocartelle il percorso padre deve già esistere (comportamento più restrittivo).
- La nuova API dell'operatore non aggiunge un controllo permessi autonomo: dipende dalla protezione della rotta HTTP e non deve essere invocata direttamente da agenti. `selfedit.Editor.apply/apply_hunks/rollback` **sono ora migrati nel branch** al percorso `files.write -> NativeEditor`, mantenendo i gate di approvazione e test preesistenti nel chiamante.
- Rollback self-edit ora limitato a un singolo file e con controllo SHA: eliminato il pericoloso `git checkout <checkpoint> -- .` che poteva ripristinare l'intero albero. Se i test falliscono ma un altro processo modifica il file prima del rollback, la proposta va in stato `conflitto` e mantiene il backup; non sovrascrive il lavoro nuovo.
- **Limite ancora aperto:** self-edit non congela il contenuto della proposta al momento della sua creazione nel database; la protezione SHA controlla la revisione immediatamente precedente all'applicazione. Testare le regressioni del flusso completo prima del merge.
- Una Mission legacy senza WorkOrder usa un ID tracciato `mission:<id>`, ma **non costituisce una verifica WorkOrder**. Il pieno gate con ordini attivi e permessi per task è già previsto in `AgentWorkspace`; resta da unificare le due vie.
- **Non ancora testati:** Windows reale; AgentWorkspace end-to-end con ContractRepository reale; quality gate completo del repository. Restano errori preesistenti di sintassi/compatibilità Python 3.10.

## Test locali eseguiti, non simulati

Comando su copia isolata dei nuovi file:

    python -m scripts.native_gate

**Esito: 15 test superati e zero import esterni nei nuovi file.** Prove: proposta senza scrittura, conflitto SHA fra agenti, due thread, due processi OS distinti, modifica fuori banda, rifiuto permessi, backup, rollback, journal prepared, creazione/rimozione, symlink, percorsi riservati, file binari, oversized e permessi di cartella privata.

Questo attesta soltanto il **core isolato**, non l'intera distribuzione.

## Prossimi task per completare F1

1. Lanciare il gate offline su un clone reale del repo con Python 3.10–3.13, conservare i log. Il controllo mirato dei percorsi è `python -m unittest discover -s tests -p test_native_edit_routes.py -v`.
2. Eseguire la nuova suite self-edit `tests/test_selfedit_native_collision.py` e la suite storica `TestSelfEdit`; correggere eventuali regressioni senza disabilitare i gate.
3. Integrare con WorkOrder, capability lease, audit e pannello; testare permessi negati.
4. Testare kill/crash del processo e scenari di recovery; poi batch multi-file e atomicità cooperativa.
5. Definire retention, gestione journal segreti e pulizia dei file temporanei.
6. Revisione e merge su master solo dopo test di regressione locali/VPS. **Mai usare GitHub Actions.**

## Utilizzo (solo esempio; niente autorizzazione automatica)

    from ryzhuk_os.native_edit import NativeEditor
    editor = NativeEditor("/percorso/workspace")
    patch = editor.propose_replace(
        work_order_id="wo-123", agent_id="agent-A",
        path="example.py", search="old_value", replace="new_value")
    print(patch.diff)
    receipt = editor.apply(patch, authorize=your_real_policy_callback)

## Aggiornamento F1.1 — 2026-11-08

Nuovi test pubblicati in `tests/test_native_edit_routes.py` per controllo SHA e permessi dell'agente, creazione dichiarata, concorrenza operatore/agente e salvataggio senza modifiche. **Non sono ancora stati eseguiti nel clone reale del repository.**

È stato eseguito un set locale isolato usando copie dei metodi aggiornati, non il runtime completo: **26 test superati su Python 3.13** (15 editor nativo + 5 percorso operatore + 6 Mission estratta), senza invocare GitHub Actions. Non confondere questa prova limitata con un quality gate end-to-end.

## Aggiornamento F1.2 — 2026-11-08

Nel branch sono ora presenti i seguenti cambiamenti aggiuntivi:

- `selfedit.Editor.apply` e `apply_hunks`: scrittura con SHA e lock per processo via `files.write`; rollback automatico sicuro, senza sovrascrivere modifiche concorrenti.
- `selfedit.Editor.rollback`: ripristino del solo file originale dopo verifica della versione applicata, non più `git checkout` su tutto il repository. Supporta ricostruzione degli hunk conservati nel backup precedente.
- `tests/test_selfedit_native_collision.py`: regressioni per applicazione/rollback, suite fallita, modifiche contemporanee, hunk scelti e conservazione dei file non correlati.
- `scripts/native_f1_gate.py`: esegue **solo in locale** 5 gruppi di controlli, inclusi `test_files_sha_conflict.py` e `TestSelfEdit` della suite storica.

**IMPORTANTE:** Le prove locali eseguite fino ad ora (26 test verdi) precedono il cambiamento di `selfedit`; **non coprono ancora l'integrazione self-edit e la suite completa.** Questi gruppi sono committati come test ma restano **non eseguiti** sul checkout reale. Nessuna PR, GitHub Actions o merge.
