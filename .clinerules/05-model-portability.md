# Indipendenza dal modello

1. Non dipendere da comportamenti, formati impliciti o capacità esclusive del modello corrente.
2. Usa file, contratti, schemi, test e Memory Bank come fonti di continuità.
3. All'avvio valuta capacità disponibili: context window, tool calling, output strutturato, visione, latenza e limiti. Adatta la strategia senza cambiare i requisiti.
4. Se il modello non gestisce un task grande, suddividilo in unità verificabili e conserva lo stato su file.
5. Non affidare dati essenziali soltanto alla cronologia della conversazione.
6. Usa JSON/schema quando una risposta deve essere letta dal software; valida sempre l'output.
7. Non cambiare standard di qualità in base al modello. Un modello meno capace richiede task più piccoli e verifiche più frequenti.
8. Se cambia modello, rileggi `project-state.md`, `architecture-map.md`, `decisions.md` e `active-task.md` prima di continuare.
9. Registra incompatibilità del modello come limite dell'ambiente, non come requisito completato.
