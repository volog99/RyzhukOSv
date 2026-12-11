# Errori della tappa PV3

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il primo commit con `scripts/commit.sh` è uscito senza `Co-Authored-By` del modello: lo script mette un solo trailer, quello della sessione, se `RYZHUK_TRAILER` non è impostato | Banale | PV3 | Il commit dell'esecutore passa `RYZHUK_TRAILER="Co-Authored-By: Claude <modello> <noreply@anthropic.com>"`; il trailer si controlla con `git log -1` prima del push |
| 2 | `ruff format --check` e una tabella di misura stampati interi hanno riempito il contesto; e `python -I` rediretto su file in Windows scriveva cp1252 (le lettere accentate rompevano la lettura) | Banale | PV3 | Si lancia `ruff format <file> \| tail -1` invece di `--check` col diff; l'output dei comandi resta sotto 40 righe (regola in `esecutore-tappa.md`); gli script che stampano testo per file riconfigurano `sys.stdout` in utf-8 (`scripts/misura_tappe.py`) |
