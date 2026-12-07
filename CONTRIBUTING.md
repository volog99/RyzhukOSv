# Contribuire a RyzhukOS

Prima di scegliere un incarico, consulta lo [stato dello sviluppo](docs/STATO-SVILUPPO.md). Per riprodurre le verifiche usa Python 3.12 e installa le dipendenze con `python -m pip install -e ".[dev]"`.

## Flusso di lavoro

1. Lavora su un branch dedicato, partendo da `main`.
2. Scrivi prima un test rosso che dimostri il problema.
3. Implementa il minimo necessario a farlo passare.
4. Esegui quality gate e benchmark:

   python -m scripts.quality_gate
   python -m scripts.benchmark_baseline --iterations 25

5. Un task = un commit atomico.
6. Apri una PR descrivendo rischio, migrazione e rollback.

## Regole

- Nessun segreto nel codice, nei log, nei contratti, nei prompt o nelle fixture.
- Nessun file data/ nel repository.
- Nessuna dipendenza nuova senza necessita.
- Per una verifica offline blocca le connessioni esterne e lascia disponibili quelle locali. La suite contiene percorsi che tentano chiamate ai servizi.