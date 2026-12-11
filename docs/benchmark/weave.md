# Banco di Weave

Generato da `python -m scripts.banco_weave` (tappa S10b). Numeri di una sola corsa su
questo PC (Windows 10, Python 3.11.9, git 2.56.1.windows.2); picco RAM del processo del banco: None MB (sottoprocessi esclusi).

Scenario: un file `m.py` con una funzione per agente; ogni agente cambia solo la sua.
Tutti partono dalla stessa revisione. Ogni ramo usa lo stesso controllo (`python -c`).
- **weave**: proposte nel Live Workspace; a ogni giro tutte si ricostruiscono sulla testa,
  si verificano e si approvano, poi una sola vince il CAS e le altre ricevono HEAD_MOVED.
- **worktree+git**: un worktree per agente con controllo e commit, poi merge su `main` uno
  alla volta con un controllo sul risultato.
- **seriale**: un solo agente fa le modifiche in fila, controllo e commit per ciascuna.

## Misure

| ramo | agenti | integrate | conflitti | perse | controlli | HEAD_MOVED | tempo ms | ms per modifica | isolamento ms per agente | spazio byte |
|---|---|---|---|---|---|---|---|---|---|---|
| weave | 2 | 2 | 0 | 0 | 3 | 1 | 353.8 | 176.9 | 0.0 | 407954 |
| worktree+git | 2 | 2 | 0 | 0 | 4 | 0 | 2032.9 | 1016.5 | 144.6 | 31869 |
| seriale | 2 | 2 | 0 | 0 | 2 | 0 | 560.8 | 280.4 | 0.0 | 29106 |
| weave | 4 | 4 | 0 | 0 | 10 | 6 | 1386.4 | 346.6 | 0.0 | 746728 |
| worktree+git | 4 | 4 | 0 | 0 | 8 | 0 | 2814.7 | 703.7 | 121.5 | 36370 |
| seriale | 4 | 4 | 0 | 0 | 4 | 0 | 2064.5 | 516.1 | 0.0 | 30310 |
| weave | 8 | 8 | 0 | 0 | 36 | 28 | 4036.0 | 504.5 | 0.0 | 1849196 |
| worktree+git | 8 | 8 | 0 | 0 | 16 | 0 | 4701.6 | 587.7 | 130.2 | 46220 |
| seriale | 8 | 8 | 0 | 0 | 8 | 0 | 1433.3 | 179.2 | 0.0 | 32850 |

- 2 agenti: Weave 353.8 ms, worktree + git 2032.9 ms (Weave x0.17), seriale 560.8 ms (Weave x0.63), controlli in piu' per la contesa: 1 su 3.
- 4 agenti: Weave 1386.4 ms, worktree + git 2814.7 ms (Weave x0.49), seriale 2064.5 ms (Weave x0.67), controlli in piu' per la contesa: 6 su 10.
- 8 agenti: Weave 4036.0 ms, worktree + git 4701.6 ms (Weave x0.86), seriale 1433.3 ms (Weave x2.82), controlli in piu' per la contesa: 28 su 36.

## Metriche (SPEC 002 §14)

| Metrica | Esito | Fonte |
|---|---|---|
| Lost updates | 0 in Weave | banco |
| Same-file non-overlap | 14/14 integrate in Weave | banco |
| Same-symbol collision | Weave: rilevata; git: rilevata | banco |
| Stale test rejection | 35 promozioni su verifiche vecchie, tutte bloccate | banco |
| Crash recovery | casi campionati | `tests/test_weave_live_crash.py` |
| Evidence linking | prove legate a candidato e testa | `tests/test_weave_live.py` |
| Manual agent override | scelta del proprietario conservata | `tests/test_weave_api.py`, `tests/test_weave_assign.py` |
| Cost visibility | 0 token: agenti finti, nessun modello | banco |

## Domande da misurare (SPEC 003 §12)

- Candidate ricostruite dopo HEAD_MOVED: 2 agenti 1, 4 agenti 6, 8 agenti 28. Con contesa piena crescono come n(n-1)/2.
- Tempo medio di promozione: 2 agenti 176.9 ms, 4 agenti 346.6 ms, 8 agenti 504.5 ms.
- Collisioni sullo stesso simbolo rese compatibili dalla mediazione: non misurato qui (la fusione di S10a si collega dopo #80).
- Spazio storico (blob, ricevute, log, database): colonna «spazio byte» del ramo weave.
- Costo di isolamento: worktree git = colonna «isolamento ms per agente»; Weave non crea
  copie di lavoro, le viste temporanee esistono solo durante i controlli.

## Dove Weave perde

- Ogni promozione persa rifà ricostruzione, controlli e approvazione: con contesa piena i
  controlli sono n(n+1)/2 contro 2n di worktree + git. Sui controlli lenti pesa molto.
- Ogni modifica passa da permessi, registro, blob e transazioni SQLite: su modifiche
  piccole il ramo seriale e git possono essere piu' veloci (vedi rapporti sopra).
- Spazio: database SQLite in WAL, blob di ogni candidata e log delle prove occupano
  piu' di un repository git con gli stessi file (colonna «spazio byte»); `gc` toglie
  solo i blob non referenziati.

## Cosa non e' misurato

- Token in/out e tempo di revisione umana: agenti finti, approvazione automatica.
- CPU e RAM dei sottoprocessi (git, controlli); isolamento sui VPS.
- Regressioni semantiche: il controllo e' un comando che passa sempre.
- Confronto non alla pari sui tempi: Weave gira nel processo del banco, i rami git
  pagano l'avvio di un processo `git` a ogni comando; parte del vantaggio viene da li'.
- Banco ridotto apposta (file piccolo, 2-4-8 agenti) per non pesare sul PC.
