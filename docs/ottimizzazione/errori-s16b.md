# Errori della tappa S16b

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | `Gate.answer` scriveva la risposta del capo nel registro dopo aver sbloccato `check`: l'ordine delle righe dipendeva dai thread e `test_a_person_can_say_yes_just_for_this_once` leggeva a volte la risposta al posto dell'esito | Medio | S16b | Ciò che un'attesa deve trovare scritto si scrive prima di sbloccarla (`event.set()` nel `finally`, dopo la scrittura) |
| 2 | Il primo disegno del driver passava ogni riga di Codex e Gemini al lettore stream-json di Claude: il JSON degli altri diventava traccia e la risposta spariva | Medio | S16b | Un formato di uscita si legge solo per la CLI che lo produce; per le altre le righe passano intatte (`StreamReader` solo per Claude Code) |
| 3 | La CLI si cercava solo rispetto alla copia di lavoro: un eseguibile piantato nel progetto originale passava, perché la copia non era ancora fatta | Grave | S16b | L'eseguibile si risolve escludendo sia il progetto sia la cartella dell'agente, prima del permesso e della copia (`external_agent_env.executable` due volte) |
