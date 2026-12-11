# Errori della tappa PV1

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 1 | Dopo `git checkout` di un branch fermo a prima di PV3, ogni Read falliva: `.claude/settings.json` di sessione chiamava `.claude/hooks/read_guard.py`, che sul branch non c'era ancora | Medio | PV1 / ripresa del branch | Un branch vecchio si allinea a `origin/main` (merge) subito dopo il checkout, prima di ogni lettura; i comandi git non passano dall'hook di Read |
| 2 | L'incarico permetteva la suite completa in locale, ma `bash_guard.py` la ferma sempre: la misura dei tempi si è fatta sui giri veri della CI (API dei job), non in locale | Banale | PV1 / misura | L'incarico non promette ciò che gli hook vietano; i tempi della CI si misurano dai job di GitHub Actions (`gh api .../runs/<id>/jobs`), che sono anche il dato che conta |
| 3 | Rosso mypy in CI su `scripts/controlli_pr.py`: `found = []` in `read_documents` senza tipo (`var-annotated`); la stessa causa degli errori 34, 70, 93, e il commit parziale non era passato da mypy | Medio | PV1 / CI | Nel codice nuovo, anche in `scripts/`, liste e dizionari vuoti annotati; un commit «parziale» si controlla come gli altri prima del push |
