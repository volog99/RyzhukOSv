# Errori della progettazione (bozza)

Bozza per tappa, stessa forma di `errori.md`; si riunisce con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | 3 critiche solo sul delta della #59, nessuna lettura completa: sono sfuggiti 1 HIGH (`cost_ledger` vuoto) e 6 MED | Medio | Progettazione (Carlo) | Il primo critico legge tutta la spec con la checklist (`docs/ottimizzazione/checklist-spec.md`, PR #62) |
| 2 | `scripts/commit.sh -h` per leggere l'uso: lo script ha preso `-h` come messaggio, ha committato e pushato (f847c98) | Banale | Progettazione (Carlo) | `commit.sh` rifiuta un messaggio vuoto o che inizia con `-` (exit 2) |
