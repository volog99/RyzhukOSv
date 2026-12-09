# Turno T6bis (PG0a «Recinto»): retrospettiva

Chiuso il 09/12/2026. PG0a = PR #31 (merge `163a31b`). Errori nel registro unico: righe 59-73 (15 voci).

**Errori ripetuti: 3 su 15, tutti della stessa famiglia (obiettivo 0).** «Un eseguibile o una cartella scrivibile dal
modello viene eseguita dall'host»: riga 61 (cartella dentro la plancia), 64 (`cmd /c` cerca prima nella cartella),
68 (terminale degli agenti senza `host_env`). Ogni giro ha chiuso un vettore e ne ha lasciato un altro.

**Quale controllo automatico la prende?** Oggi nessuno: i test coprono i vettori già visti. Proposta: un test di
contratto in `tests/test_recinto.py` che elenca ogni punto dove `ryzhuk_os/` crea un processo (`subprocess`,
`PtyProcess.spawn`, `Popen`) e fallisce se non passa da `enclosure.host_env()` o `enclosure.resolve_executable`
(test AST, come `test_egress_choke.py` di PG0b). Da fare in PG0b.

| Giro | Gravi | Medi | Banali | Esito |
|---|---|---|---|---|
| 1 | 3 | molti | alcuni | corretti |
| 2 | 2 | 1 | 1 | corretti |
| 3 | 1 | 1 | 1 | corretti |
| 4 | 0 | 4 | 1 | corretti, più mypy e un test solo Windows rossi in CI |

- **Costo:** 4 giri di revisione Opus più 2 push per CI rossa (mypy, test solo Windows). Tempo e token non misurati.
- **Spreco:** un giro intero (4) è servito a correggere ciò che l'esecutore poteva provare in locale: `python -m
  scripts.mypy_baseline` e i test simulati senza `skipif` su Windows (righe 70-71, 73).
- **Da anticipare la prossima volta:** il brief del revisore deve contenere l'elenco dei vettori Windows: `cmd` (`/c`,
  virgolette), `PATHEXT`, cartella corrente nella ricerca, flussi `::$DATA` (ADS), nomi 8.3, percorsi UNC e `\?\`,
  punti e spazi finali. Il brief dell'esecutore: ogni regola di Windows passa da una funzione simulabile (test su ogni
  sistema) e `mypy_baseline` prima del push.
- **Limite aperto:** progetto montato in scrittura in Docker (quaderno, decisione per il capo).
