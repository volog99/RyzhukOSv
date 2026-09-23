# Efficienza token senza perdita di qualità

- Un task Cline corrisponde a un solo piano numerato e a un solo obiettivo.
- Usa ricerca mirata prima di aprire file grandi; leggi soltanto i range e i file necessari.
- Raggruppa letture indipendenti quando riduce round trip, senza produrre output enorme.
- Non rileggere contenuto già disponibile e non ristampare specifiche, file o log completi.
- Escludi dipendenze, build, cache, database, modelli e vendor secondo .clineignore.
- Modifica porzioni minime e univoche; non rigenerare file interi per piccoli cambiamenti.
- Durante TDD esegui test mirati; suite completa soltanto ai gate definiti dal piano.
- Risposte concise nel formato richiesto da .clinerules/00-ryzhukos-core.md.
- Non sacrificare test, sicurezza, frontend, documentazione o verifica del diff per risparmiare token.
- Non modificare automaticamente queste regole. Ogni cambiamento alle regole richiede un task esplicito.
