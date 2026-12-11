# Errori della tappa S10a

Stesse colonne di `errori.md`; si riuniscono a fine blocco con `scripts/riunisci_errori.py`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
| 101 | Il primo giro di test verde copriva solo i casi dello spec: passavano una firma cambiata dal mediatore con un chiamante, un `conftest.py` nuovo senza revisione, un `staticmethod` con un argomento in più, una costante tolta e ancora usata, una composizione senza requisiti | Medio | S10a (autorevisione, prima del push) | Un controllo di fusione si prova anche sul candidato finale e non solo sulle proposte; casi in `tests/test_weave_fusion_intent.py` (sezione «Buchi trovati nell'autorevisione») |
| 102 | La revisione indipendente ha trovato 5 buchi MED: il gate si fidava del solo codice di uscita (`os._exit(0)` nel candidato dava VERIFIED senza test), i test riconosciuti solo con `test_*`, le righe fuori dai simboli (import, `register(...)`) non controllate dall'intento, falso blocco su `dict.get` contro `Registry.get`, `verify` che si fidava dei campi della `Composition` | Grave | S10a (revisione indipendente della PR #80) | Una prova vale solo se il gate la legge da sé: report junit fuori dalla vista e letto dal gate, `_untrusted` ricontrolla il candidato; casi d'attacco reali in `tests/test_weave_fusion_correzioni.py` |
