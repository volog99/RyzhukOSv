# Contesto e token

1. Cerca prima con indice, simboli, nomi di file e ricerca testuale; leggi solo ciò che serve.
2. Non leggere l'intero repository né file grandi senza una ragione specifica.
3. Non ristampare richieste, specifiche, file o log già disponibili. Riporta diff, risultato e righe rilevanti.
4. Riutilizza `.cline/memory/` per stato, decisioni, comandi verificati e punto di ripresa.
5. Prima di ripetere un'analisi, verifica che input o stato siano cambiati.
6. Riassumi output lunghi conservando comando, exit code, errore e prova utile.
7. Carica soltanto documentazione pertinente al task corrente.
8. Dividi lavori grandi in task con un proprio test e gate; non creare micro-task privi di valore verificabile.
9. Evita dipendenze, astrazioni, refactoring e documenti non necessari al requisito.
10. Interrompi loop improduttivi: massimo due tentativi equivalenti sullo stesso errore; poi esegui diagnosi causale.
