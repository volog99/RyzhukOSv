# Errori della tappa S10a

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 101 | Il primo giro di test verde copriva solo i casi dello spec: passavano una firma cambiata dal mediatore con un chiamante, un `conftest.py` nuovo senza revisione, un `staticmethod` con un argomento in più, una costante tolta e ancora usata, una composizione senza requisiti | Medio | S10a (autorevisione, prima del push) | Un controllo di fusione si prova anche sul candidato finale e non solo sulle proposte; casi in `tests/test_weave_fusion_intent.py` (sezione «Buchi trovati nell'autorevisione») |
