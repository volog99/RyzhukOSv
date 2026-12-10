# Checklist spec (chi scrive, corregge e critica)

Si usa a ogni giro di spec. Ogni voce è un controllo, non un consiglio. Una voce non rispettata è un difetto.

1. **Dati nuovi:** per ogni dato nuovo la spec dice:
   - dove si scrive;
   - quali rotte o file lo rendono leggibile (`/api/panel`, `/api/audit`, `/api/state`, `/events`, esportazioni);
   - chi lo legge, admin e non admin (stessa tabella «dato → percorsi → controllo», con file:riga).
2. **Citazioni:** ogni `file:riga` e ogni simbolo sono verificati con `grep` prima di scriverli; mai a memoria.
3. **Valori di design** (colori, soglie, limiti, tempi): presi da una fonte citata nel testo. Se la fonte non è
   accessibile lo si scrive e ci si ferma: i valori non si inventano.
4. **Accettazione:** ogni criterio ha una prova rossa, cioè il test che fallisce prima del codice.
5. **Domande chiuse:** nessuna domanda già decisa resta nel testo; le aperte stanno solo in `docs/idee/quaderno.md`.

Giri: massimo 2 (primo critico su tutta la spec con questa lista, secondo solo sul delta). Un terzo giro solo per un
HIGH nuovo. Dettagli in `processo-di-lavoro.md`.
