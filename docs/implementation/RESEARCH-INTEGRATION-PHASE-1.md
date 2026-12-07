# Integrazione della ricerca esterna in Ryzhuk OS

Il materiale di ricerca va usato nel repository `volog99/RyzhukOSv` come
riferimento, non come codice da importare alla cieca. Non sono stati copiati
file di terzi e il progetto non richiede nuove dipendenze.

| Area | Parte da riutilizzare | Cosa fare |
| --- | --- | --- |
| Consegne tra agenti | `ryzhuk_os/agent_orchestrator.py`, `agent_message_bus.py`, `agent_inbox.py` | Riutilizzare la posta interna e l'archivio SQLite; consegnare obiettivo, riepilogo, riferimenti, domande aperte e prossimo passo. |
| Compiti e inattività | `ryzhuk_os/work_orders.py`, `agent_lifecycle.py`, `agent_recovery.py` | Provare presa in carico, attività, blocco e ripresa senza duplicare il lavoro. |
| Ciclo di lavoro | `ryzhuk_os/development_workflow.py` | Collegare pianificazione, esecuzione, prove, revisione e approvazione; evitare tentativi infiniti. |
| Modelli locali e online | `ryzhuk_os/local_model_profile.py` e router esistenti | Riutilizzare i profili già presenti e valutare disponibilità, costo e privacy. Non passare rifiuti di sicurezza a un altro modello per eludere controlli. |
| Pannello | Eventi e ordini già registrati | Far vedere chi ha preso in carico il lavoro, cosa manca e dove si trova la prova. |
| Memoria | Archivio di progetto esistente | Migliorare i riferimenti e rendere visibili fonti, date e conflitti, senza un secondo archivio. |

## Primo incremento

- Il coordinatore accetta una consegna soltanto per un ordine esistente,
  verso un altro agente registrato, con almeno un riferimento e il prossimo
  passo. Usa l'obiettivo dell'ordine e la posta interna esistente.
- La conferma è una ricevuta, non cambia l'assegnazione né concede permessi.
  I riferimenti sono dichiarati dal mittente: non garantiscono da soli che il
  risultato sia corretto o che il destinatario abbia accesso all'artefatto.
- Il punto di ripresa conserva i fatti tipizzati e distingue lavoro terminato
  da prossima azione. Non equivale alla prova di riavvio di una missione intera.
- Da completare: mostrare le consegne nel pannello, rendere atomico l'eventuale
  cambio di assegnazione e provarlo con un riavvio reale. Il budget resta nelle
  regole dell'ordine; una ricevuta non autorizza spese.

Riferimenti di studio: [consegne tra agenti in AutoGen](https://microsoft.github.io/autogen/stable/user-guide/core-user-guide/design-patterns/handoffs.html)
e [salvataggio e ripresa in LangGraph](https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/checkpointers.mdx).

## Rifinitura del pannello già verificata

Se l’invio in chat non raggiunge il server, la bozza e gli allegati non vengono cancellati. Il campo si svuota solo dopo la risposta del server, senza cancellare testo nuovo scritto mentre aspetta. Verificato con Chromium, un agente locale fittizio e una disconnessione simulata: il secondo invio è riuscito con lo stesso testo.
