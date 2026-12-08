# Registro degli errori e regole per non ripeterli

Unico registro degli errori del progetto, anche per la progettazione (Carlo). Le bozze per tappa
`errori-<tappa>.md` si riuniscono qui con `scripts/riunisci_errori.py`.

Da leggere all'inizio di ogni task. Ogni errore commesso va aggiunto con:
- la gravità: Banale, Medio, Grave o Critico;
- la regola applicata, che cita il test, il lint o lo script che la fa rispettare. Se nessun controllo la fa
  rispettare e la gravità è Grave o Critico, la regola va anche in `AGENTS.md` («Regole dagli errori»).

Un «|» nel testo, anche dentro `codice`, si scrive «\|». `scripts/controlla_errori.py` controlla colonne, regola e
gravità di questo file e degli `errori-*.md`; gira nell'hook pre-push e in `scripts/commit.sh`.

| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|---|---|---|---|
