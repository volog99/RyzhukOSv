# Retrospettiva PG0c «Hash e SSO Google» (10/12/2026)

PR: #53 (PG0c-2, SSO Google) e #54 (PG0c-1, hash e dati personali), più la chiusura. Unite con 8/8 controlli verdi,
revisioni senza difetti gravi. Esecutori Opus. 4 revisioni: una per #53, tre per #54.

## Consumo (token dei subagent, approssimato)
| Voce | Token |
|---|---|
| Esecutori | 98k e 51k |
| Revisioni | 55k, 35k, 33k, 41k |

## Spreco
- Il brief della #54 diceva «escludere gli esadecimali lunghi», troppo largo: la prima versione lasciava uscire
  anche le chiavi e ha richiesto altri giri di revisione.

## Ottimizzazione
- Il brief di un'eccezione a un filtro di sicurezza descrive la lista permessa (etichetta, separatore, lunghezza),
  non l'elenco di ciò che si blocca.

## Errori ripetuti
0.

Limiti aperti: nel quaderno (voci del 10/12/2026 su hash e Google SSO).
