# Punto 8 - Repository Index

## Obiettivo

Fornire al Context Broker una vista interrogabile del repository senza inviare
l'intero codice agli agenti e senza introdurre un secondo database.

## Funzioni

- scansione deterministica della workspace;
- elenco file con dimensione, linguaggio e righe;
- ricerca testuale per termini;
- risultati con file, riga e punteggio;
- esclusione delle directory tecniche più pesanti;
- ricostruzione completa quando la workspace cambia.

## Integrazione

Repository -> RepoIndex -> ContextBroker -> Context Slice -> Agent

Il componente è volutamente locale e dependency-free. La persistenza resta
quella già esistente di Ryzhuk OS; l'indice è una vista ricostruibile, non una
nuova fonte di verità.

## Costi

- Infrastruttura una tantum: EUR 0
- Ricorrente infrastruttura: EUR 0/mese
- AI aggiuntiva: EUR 0
- Database aggiuntivo: EUR 0
