# Punto 11 - Memory Index

## Obiettivo
Rendere interrogabile la Code Memory già presente in RyzhukOS senza copiare il
codice nei risultati e senza introdurre un nuovo database.

## Regole
- ricerca solo sui metadati del CodePiece;
- nessun contenuto sorgente o segreto viene restituito;
- preferenza per elementi tested/approved;
- riferimenti stabili memory://...;
- filtro per project scope tramite ContractRepository;
- vista derivata e ricostruibile.

## Integrazione
Code Memory -> MemoryIndex -> ContextBroker -> Context Slice -> Agent

## Costi
- Una tantum infrastruttura: EUR 0
- Ricorrente infrastruttura: EUR 0/mese
- AI aggiuntiva: EUR 0
- Database aggiuntivo: EUR 0
