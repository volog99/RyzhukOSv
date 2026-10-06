# Real Training -> Candidate -> Evaluation -> Release

Il percorso reale del Model Lab è ora governato end-to-end:

1. local_gpu avvia il processo LoRA/QLoRA reale già sorvegliato da LocalGpuExecutor.
2. A fine training viene calcolato SHA-256 deterministico dell'adapter.
3. L'artefatto viene registrato esclusivamente come Candidate.
4. evaluate_and_prepare_release() esegue la golden evaluation e genera evidenza immutabile.
5. Il Release Gate richiede review indipendente + evidenze + approvazione esplicita del proprietario.
6. Solo allora Candidate -> Stable, con precedente Stable conservato in Recovery.

Il percorso fixture usa lo stesso Candidate pipeline, quindi non esistono due regole di promozione.

Nessun nuovo costo infrastrutturale. Il training reale consuma GPU solo quando viene effettivamente eseguito.
