# Governed Model Pipeline

Il Model Lab ora dispone di un ponte unico fra compute, Candidate e release.

## Flusso

1. La ricetta espone i requisiti vramGb e ramGb.
2. ComputeRouter decide local/remote in modo deterministico.
3. Un target remote richiede una RemoteComputeLease valida; senza lease il flusso si blocca.
4. L'artefatto prodotto entra esclusivamente nello slot Candidate.
5. La release richiede review indipendente approvata, evidenze e approvazione esplicita del proprietario.
6. Solo dopo il Release Gate il Registry esegue Candidate -> Stable e conserva il precedente Stable come Recovery.

## API

- POST /api/model-lab/compute-plan
- POST /api/model-lab/release-candidate

Queste API non eseguono automaticamente compute remoto né bypassano i gate.

Costo aggiuntivo infrastrutturale: €0. I costi GPU/API restano variabili e dipendono dall'uso effettivo.
