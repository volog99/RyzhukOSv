# Qualità massima del risultato

1. Ottimizza per correttezza, completezza, manutenibilità, affidabilità e qualità dell'esperienza utente; velocità e token sono vincoli secondari.
2. Risparmiare token significa evitare ripetizioni, letture inutili e output verbosi. Non significa ridurre analisi necessarie, test, gestione degli errori, documentazione o frontend.
3. Prima dell'implementazione individua requisiti espliciti, implicazioni tecniche, edge case, dipendenze e criteri di accettazione.
4. Preferisci la soluzione più semplice che soddisfa completamente i requisiti e si integra con l'architettura; evita sia scorciatoie fragili sia complessità ornamentale.
5. La Definition of Done comprende, quando applicabile: comportamento completo, persistenza, autorizzazioni, error handling, accessibilità, osservabilità, test, documentazione, migrazione e rollback.
6. Revisiona il risultato come un verificatore indipendente: cerca omissioni, regressioni, duplicazioni, incoerenze frontend/backend, vulnerabilità e assunzioni non dimostrate.
7. Confronta il risultato con la richiesta originale e con ogni criterio di accettazione prima di chiudere il task.
8. Non accettare test verdi se verificano soltanto import, mock superficiali o percorsi felici; i test devono dimostrare il comportamento utile.
9. Non mascherare limiti. Se una parte non può essere verificata, dichiarala con rischio e prova mancante.
10. Quando esistono più soluzioni valide, scegli quella che massimizza qualità complessiva nel ciclo di vita del prodotto, non quella che produce meno codice nell'immediato.
