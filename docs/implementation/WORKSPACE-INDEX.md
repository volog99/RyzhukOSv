# Punto 9 - Workspace Index

## Obiettivo
Rendere interrogabile il lavoro già assegnato a un agente senza rileggere la chat
e senza creare una seconda fonte di verità.

## Funzioni
- vista derivata dall'AgentWorkspace esistente;
- isolamento obbligatorio per agente e progetto;
- ricerca su task, decisioni e altri campi presenti nello snapshot;
- riferimenti workspace://...;
- ranking deterministico;
- nessuna persistenza aggiuntiva.

## Integrazione
AgentWorkspace -> WorkspaceIndex -> ContextBroker -> Context Slice -> Agent

## Costi
- Una tantum infrastruttura: EUR 0
- Ricorrente infrastruttura: EUR 0/mese
- AI aggiuntiva: EUR 0
- Database aggiuntivo: EUR 0
