# Errori della tappa PV3

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Il primo commit con `scripts/commit.sh` è uscito senza `Co-Authored-By` del modello: lo script mette un solo trailer, quello della sessione, se `RYZHUK_TRAILER` non è impostato | Banale | PV3 | Il commit dell'esecutore passa `RYZHUK_TRAILER="Co-Authored-By: Claude <modello> <noreply@anthropic.com>"`; il trailer si controlla con `git log -1` prima del push |
| 2 | `ruff format --check` e una tabella di misura stampati interi hanno riempito il contesto; e `python -I` rediretto su file in Windows scriveva cp1252 (le lettere accentate rompevano la lettura) | Banale | PV3 | Si lancia `ruff format <file> \| tail -1` invece di `--check` col diff; l'output dei comandi resta sotto 40 righe (regola in `esecutore-tappa.md`); gli script che stampano testo per file riconfigurano `sys.stdout` in utf-8 (`scripts/misura_tappe.py`) |
| 3 | Rosso mypy in CI su `scripts/misura_tappe.py`: `msg.get("content") if isinstance(msg.get("content"), list) else []` non restringe il tipo (due chiamate a `get`); mypy controlla anche `scripts/`, non solo `ryzhuk_os/` | Banale | PV3 | Il valore si mette in una variabile prima di `isinstance` e la lista risultante si annota; nel codice nuovo di `scripts/` valgono gli stessi tipi espliciti di `ryzhuk_os/` (regola in `esecutore-tappa.md`) |
| 4 | Le regole del registro che chiedevano mypy o cartelle di test in locale costavano turni e attese a ogni tappa (misura in `processo-veloce.md`) e contrastavano con il controllo nuovo di `bash_guard.py` | Medio | PV3 | Supera le voci 24, 70, 77 e 93: mypy e cartelle di test solo in CI, esito con `scripts/rossi-ci.sh`; in locale solo i file di test toccati (al massimo 3) e ruff; `bash_guard.py` ferma il resto |
