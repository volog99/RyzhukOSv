# Turno P «Potatura»: retrospettiva

Chiuso il 09/12/2026. P1 = PR #22 (26 moduli cancellati, 24 file di test, 3 ridotti: diff −4.4k righe); P2 = studio
rotta per rotta, `docs/riuso/potatura-giro-2.md` (nessuna cancellazione). Errori nuovi: 2 (39 progettazione, 40 P1).

**Errori ripetuti: 0 su 2 (obiettivo 0).** Il 40 è nuovo; il 39 ricorda la regola di T4 sui numeri verificati ma è di tipo diverso.

| Riga | Controllo che lo evita | Stato |
|---|---|---|
| 39 (Medio: misura grezza del 45% data al capo, vera 13%) | Regola scritta; nessun controllo automatico possibile | Regola |
| 40 (Banale: nome di modulo ancora in una lista chiusa) | `test_architecture_costs.py::test_the_lists_are_closed` (già c'era, ha preso l'errore in CI) | Test |

## Cause e consumi
- **40:** la ricerca dei residui era per import. La regola ora dice di cercare anche nome come stringa. Costo: 1 giro di CI e 1 push.
- **Processo:** P1 e P2 in parallelo su file disgiunti, revisore opus appena aperta la PR (1 difetto di cui la CI era già rossa,
  3 banali, tutti corretti nello stesso push). Esecutore 1 unico, ripreso 2 volte con SendMessage (nessun esecutore nuovo).
- **P2:** il guadagno sui moduli è piccolo (6 moduli, 2.065 righe di soli moduli raggiunti da rotte mai chiamate); il taglio
  più grosso è sulle 91 rotte mai chiamate (1.025 righe di gestori). Metodo generoso, non verificato a livello di funzione.
