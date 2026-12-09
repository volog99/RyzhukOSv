# Scelta delle capacità, degli strumenti e dei modelli

Il percorso di esecuzione usa `SkillToolPolicy` come unica autorità per la scelta delle skill attive, degli strumenti già concessi al ruolo e dell’alias di modello. Il PromptArchitect e l’ExecutionEngine riportano il piano risolto. Il Model Gateway e `route()` applicano disponibilità dei provider, costo, privacy e limiti di budget.

Il modulo `skill_runtime.py` (con `resolve_runtime`) è stato cancellato dalla potatura del 09/12/2026: era un doppione non collegato. Vale solo la policy sopra.

I trigger delle skill sono delimitati per parola: “UI” può attivare la skill grafica, mentre la sottostringa dentro “build” non deve attivarla.

Gli alias indicano capacità richieste, non impongono un provider specifico. Se nessun modello configurato soddisfa la richiesta, il router rifiuta l’esecuzione anziché inventare un risultato.
