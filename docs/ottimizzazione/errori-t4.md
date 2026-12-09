| # | Errore | Gravità | Fase/Task | Regola applicata |
|---|--------|---------|-------|--------|
| 40 | Un controllo «percorso assoluto» con `Path.is_absolute()` lasciava passare `/etc/passwd` su Windows (senza lettera di unità non è assoluto): il test parametrizzato lo ha mostrato | Medio | S06 | I percorsi che devono restare nel progetto si controllano anche per `/`, `\` iniziali e lettera di unità (`_relative_ok`), non solo con `is_absolute()`; il test copre `/x` e `../x` |
