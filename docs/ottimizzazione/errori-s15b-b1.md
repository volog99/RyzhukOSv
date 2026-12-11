# Errori della tappa S15b (parte B1)

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 131 | Lanciato `mypy` in locale insieme a pytest, contro l'incarico («niente mypy in locale»): fermato dall'hook, un giro perso | Banale | S15b-B1 | `.claude/hooks/bash_guard.py` lo blocca; in locale solo pytest del file e ruff dei file toccati |
| 132 | Metodo di test inserito prima di `class TestPublish` lasciando le due righe vuote sopra: indentazione giusta ma formato sbagliato | Banale | S15b-B1 | `ruff format --check` sui file toccati prima del commit (hook pre-push) |
