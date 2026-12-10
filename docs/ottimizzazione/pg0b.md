# Retrospettiva PG0b «Filtro d'uscita» (10/12/2026)

PR: #44 (PG0b-2a), #45 (PG0b-1), #47 (PG0b-2b). PG0b-2 è stata divisa in 2a (gate, sso, terminale) e 2b (cuciture)
per tenere le PR piccole e rivedibili.

## Consumo per tappa (token dei subagent, approssimato)
| Tappa | Esecutore | Revisione |
|---|---|---|
| PG0b-1 | ~90k a giro, più giri di correzione | ~80k |
| PG0b-2a | un giro di correzioni | due giri |
| PG0b-2b | 53k + 33k + 60k | 79k e 54k |

## Sprechi
- `redact` scelto dallo spec senza guardare cosa toccava: rompeva lo sha256 di `leggi_file`, date, SHA di git, email.
- Due giri di revisione in più su #47 e #45 (padding base64).

## Ottimizzazioni applicate subito
- Prima di scrivere uno spec che riusa un filtro esistente si elencano i pattern che quel filtro tocca
  (`processo-di-lavoro.md`, fase Spec).
- Il brief del revisore chiede sempre l'effetto sui dati legittimi (`regia.md`).
