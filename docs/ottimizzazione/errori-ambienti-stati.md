# Errori della tappa ambienti-stati

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Lanciato `scripts/commit.sh --help` per leggerne l'uso: lo script ha preso `--help` come messaggio, ha committato i test rossi con quel titolo e li ha spinti (commit `07ba060`, finisce solo nella storia del branch, l'unione è con squash) | Banale | ambienti-stati (esecutore) | L'uso di uno script si legge dalle prime righe del file (`sed -n 1,10p`), mai lanciandolo con `--help`; i commit intermedi si fanno con `NO_PUSH=1 scripts/commit.sh "titolo"` |
