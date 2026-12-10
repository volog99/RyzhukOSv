# Errori del blocco processo (bozza)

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
| 1 | Il brief di Carlo per l'agente di unione della #64 chiedeva `git checkout main` e non richiedeva la revisione dichiarata; trovato dal revisore della #65 | Medio | Progettazione (Carlo) | L'agente `unione-pr` si ferma senza revisione dichiarata e non sposta il checkout principale |
