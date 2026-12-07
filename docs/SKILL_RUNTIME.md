# Scelta delle capacità, degli strumenti e dei modelli

Il percorso di esecuzione usa `SkillToolPolicy` come unica autorità per la scelta delle skill attive, degli strumenti già concessi al ruolo e dell’alias di modello. Il PromptArchitect e l’ExecutionEngine riportano il piano risolto. Il Model Gateway e `route()` applicano disponibilità dei provider, costo, privacy e limiti di budget.

Il modulo `skill_runtime.py`, recuperato dal backup, espone anche `resolve_runtime`: una funzione separata che restringe gli strumenti all’intersezione tra i suggerimenti delle skill e gli strumenti dell’AgentSpec. È disponibile e testata, ma non sostituisce la policy del percorso di esecuzione già esistente. Nessuno dei due percorsi concede nuovi permessi di sistema.

I trigger delle skill sono delimitati per parola: “UI” può attivare la skill grafica, mentre la sottostringa dentro “build” non deve attivarla.

Gli alias indicano capacità richieste, non impongono un provider specifico. Se nessun modello configurato soddisfa la richiesta, il router rifiuta l’esecuzione anziché inventare un risultato.
