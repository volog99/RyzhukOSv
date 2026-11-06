# Contratti di interscambio v0.3

Ogni nuova SPEC ha un **envelope JSON Schema 2020-12** e un esempio minimo. Gli schemi controllano solo la struttura, **non** la verità delle evidenze, l’autorità dell'approvazione, la presenza della sandbox o il calcolo costi. Queste regole sono definite nelle SPEC e richiedono test runtime indipendenti.

`python contracts/validate_contracts.py` (richiede `jsonschema`) valida i 9 schemi, i 9 esempi e 9 esempi invalidati deliberatamente.

Sono contratti **proposti** e possono cambiare dopo l'audit del repository: non sono endpoint già deployati.