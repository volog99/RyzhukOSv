# Blocco «Fondamenta motore e ambienti»: retrospettiva

Tappe: MZ0a (PR #68, d50223f), AS0 (PR #69, 46331c8), AS-T1 (PR #71, 7d9a7ce), MZ0b (PR #70, 6385a59). Inizio 01:22,
ultima unione 03:25 dell'11/12/2026: 2 ore e 3 minuti, contro una fine stimata alle 05:20.
Errori riuniti nel registro unico alla chiusura: 10 voci (6 del motore, 3 delle tappe AS e dei tipi, 1 di processo).

## Consumo per subagent
Per ogni giro: token / minuti. Il token è il valore `subagent_tokens` della notifica di fine giro. Non è verificato
che i giri si sommino senza contare due volte il contesto: i totali servono a confrontare le tappe, non sono la spesa.
I minuti sono tempo degli agenti, non di orologio (le tappe giravano anche in parallelo).

| Tappa | Esecutore (Opus) | Revisore (Opus) | Unione (Haiku) | Totale |
|---|---|---|---|---|
| MZ0a #68 | 56246/23,5; 113378/9,6; 86199/10,4 | 90803/4,9; 103369/0,7; 114549/0,6 | 14198/0,2; 16344/1,2 | 595086/51,1 |
| AS0 #69 | 35665/27,7; 86919/7,1; 93997/1,7 | 76025/4,5; 83211/0,7 | 15746/1,4 | 391563/43,1 |
| MZ0b #70 | 59394/46,2; 53708/10,4; 78078/4,2 | 84081/5,9; 96628/0,9; 100701/0,3 | 17069/1,4 | 489659/69,3 |
| AS-T1 #71 | 76193/10,2; 109370/6,6 | 38796/2,0; 52552/0,4 | 16446/1,3 | 293357/20,5 |
| **Totale** | 849147/157,6 | 840715/20,9 | 79803/5,5 | 1769665/184,0 |

AS-T1: il piano diceva Sonnet, il brief del blocco ha scelto Opus.

## Sprechi
- Più giri di revisione per tappa: #68 3, #69 3, #70 3, #71 2. I revisori pesano quasi quanto gli esecutori.
- CI rossa in MZ0a (mypy ed egress_choke); in AS-T1 push partito prima della fine di mypy.

## Ottimizzazioni
- Fatta: riga «prima del push: mypy_baseline ed egress_choke» in `.claude/agents/esecutore-tappa.md`.
- Non nell'hook pre-push: `python -m scripts.mypy_baseline` misurato in un worktree nuovo (cache vuota) 214 s; con
  la cache 8,0 s e 4,9 s senza modifiche. La soglia era 30 s e ogni tappa parte da un worktree nuovo. Inoltre l'hook
  usa `py -3` quando `python3` manca, e su questo PC è un Python 3.14 senza mypy.
- Da valutare: cache di mypy condivisa tra i worktree (`MYPY_CACHE_DIR` in una cartella comune). Se il primo giro
  scende sotto i 30 s, il controllo entra nell'hook. Non misurata.
- Nel primo incarico degli esecutori si chiedono subito i casi che i revisori hanno trovato: varchi per la cartella
  corrente (ricerca degli eseguibili), freno e pausa su ogni azione nuova, dati salvati prima della modifica.
