# Processo veloce: misura prima e dopo (PV3)

Obiettivo: -40% di token di cache riletti per tappa (costo = turni × contesto). Gli esecutori sono circa il 67% del
costo, le revisioni circa il 13%. Qui solo numeri e nomi di tappa, nessun contenuto delle sessioni.

## Metodo (ripetibile)
- Misura: `python -I scripts/misura_tappe.py --tipo esecutore-tappa --da <data> --min-turni 20` (e
  `--tipo revisore-pr` senza soglia). Legge i transcript dei subagent di Claude Code
  (`~/.claude/projects/<repo>/…/subagents/agent-*.jsonl`), raggruppa per tappa (branch creato o descrizione
  dell'incarico) e conta: turni (risposte del modello), contesto medio e massimo, token di cache riletti, KB entrati
  per tipo (Read, Bash, CI, altro) e quota di turni con una sola chiamata.
- Confronto: dopo l'unione di PV3, le prossime **3 tappe chiuse** si misurano con `--da <data di unione>` e si
  scrivono qui sotto in «Dopo», con le mediane accanto a quelle di «Prima». Si scrivono anche se peggiorano.
- Riuscita: mediana della cache riletta per tappa da 5,93 M a 3,56 M o meno (-40%).

## Prima (dal 2026-12-09 al 2026-12-11)
| Misura | Esecutori (41 tappe, almeno 20 turni) | Revisori (66 revisioni) |
|---|---|---|
| Turni, mediana / media | 75 / 110 | 12 / 16,3 |
| Contesto medio, mediana | 70k | 33k |
| Cache riletta per tappa, mediana / media | 5,93 M / 7,81 M | 0,36 M / 0,72 M |
| Cache riletta, totale | 320 M | 47 M |
| KB entrati: Read / Bash / CI / altro | 1567 / 6105 / 287 / 342 | 1149 / 2601 / 876 / 24 |
| Turni con una sola chiamata (pesata sui turni) | 84,5% | 97,1% |

Analisi una tantum degli ingressi degli esecutori (stesso periodo):
- letture di file via Bash (`cat`, `sed`, `head`, `grep`, `ls`, `find`): 52% dei KB; Read con limit 12%, Read
  senza limit 6%, git 5%, pytest 4%, gh e CI 4%, mypy 0% (circa 130 chiamate, pochi KB);
- risultati sopra 30 KB: rari (3 Read); sopra 10 KB: 73 letture via Bash;
- contesto al primo turno circa 17k, al 5° circa 35k, al 10° circa 47k: le letture iniziali (circa 30k) si
  rileggono a ogni turno dopo; il massimo si ferma a 116-117k (compattazione automatica).

Cosa dicono i dati contro le ipotesi:
- il grosso dell'ingresso è l'output di Bash, non Read né CI: le guardie sui 30 KB pesano poco sul costo, la leva
  è output corto e letture a righe;
- mypy in locale costava turni (attese, riletture), non KB;
- 84% di turni con una sola chiamata: raggruppare le chiamate indipendenti taglia turni, cioè riletture.

Tagli applicati (testi degli agenti e hook):
1. chiamate indipendenti nello stesso turno, e l'incarico della regia porta file:riga e simboli;
2. niente letture iniziali intere: `AGENTS.md` arriva già con `CLAUDE.md`, `errori.md` diventa
   `regole-errori.md` (15 KB contro 42 KB), il registro dei contratti si cerca con `grep`;
3. output dei comandi al massimo 40 righe, file a righe; limite 120 turni o 100k e poi un agente nuovo.

### Tappe (esecutori)
Le mediane sopra contano anche il primo esecutore di PV3 (75 turni, 4,55 M), qui tolto perché ancora aperto.
| Tappa | Agente | Inizio | Turni | Contesto medio (k) | Max (k) | Cache riletta (M) | KB Read | KB Bash | KB CI | KB altro | Turni con 1 chiamata |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Esecutore S14b server plancia | esecutore-tappa | 2026-12-09 | 119 | 77 | 115 | 8.96 | 2 | 246 | 0 | 1 | 96% |
| PR di chiusura blocco T1 | esecutore-tappa | 2026-12-09 | 29 | 39 | 54 | 1.09 | 0 | 41 | 0 | 2 | 72% |
| S02 buchi del tetto | esecutore-tappa | 2026-12-09 | 315 | 73 | 116 | 22.52 | 293 | 364 | 9 | 67 | 81% |
| S03 Uffici a Squadre contratti | esecutore-tappa | 2026-12-09 | 106 | 69 | 116 | 7.19 | 4 | 155 | 1 | 7 | 78% |
| S05 ponti e Weave | esecutore-tappa | 2026-12-09 | 207 | 72 | 116 | 14.69 | 51 | 214 | 18 | 9 | 86% |
| S08 correzioni da revisione | esecutore-tappa | 2026-12-09 | 67 | 70 | 115 | 4.57 | 88 | 86 | 13 | 11 | 78% |
| S12 canali e privacy | esecutore-tappa | 2026-12-09 | 110 | 71 | 116 | 7.72 | 25 | 125 | 10 | 8 | 75% |
| S14a capo-squadra backend | esecutore-tappa | 2026-12-09 | 152 | 72 | 116 | 10.74 | 77 | 231 | 1 | 21 | 86% |
| Tappa S01 porta unica costi | esecutore-tappa | 2026-12-09 | 257 | 75 | 116 | 18.92 | 97 | 422 | 6 | 19 | 82% |
| chiusura-t4 | esecutore-tappa | 2026-12-09 | 24 | 37 | 51 | 0.86 | 2 | 29 | 0 | 0 | 87% |
| chiusura-t6 | esecutore-tappa | 2026-12-09 | 22 | 51 | 64 | 1.07 | 0 | 25 | 41 | 1 | 82% |
| i13-guardia-rete | esecutore-tappa | 2026-12-09 | 69 | 52 | 78 | 3.55 | 0 | 36 | 16 | 1 | 96% |
| pg0a-recinto | esecutore-tappa | 2026-12-09 | 237 | 67 | 117 | 15.66 | 15 | 360 | 18 | 4 | 91% |
| potatura-p1 | esecutore-tappa | 2026-12-09 | 45 | 52 | 74 | 2.32 | 27 | 55 | 1 | 0 | 98% |
| s04-edit-windows | esecutore-tappa | 2026-12-09 | 39 | 43 | 64 | 1.62 | 0 | 66 | 0 | 0 | 97% |
| s06-ibct-claim | esecutore-tappa | 2026-12-09 | 40 | 69 | 101 | 2.7 | 10 | 65 | 0 | 1 | 92% |
| s07-weave-stesso-file | esecutore-tappa | 2026-12-09 | 84 | 107 | 163 | 8.83 | 0 | 110 | 0 | 0 | 99% |
| s08-live-workspace | esecutore-tappa | 2026-12-09 | 60 | 115 | 171 | 6.79 | 0 | 106 | 7 | 5 | 83% |
| s09-weave-fusion | esecutore-tappa | 2026-12-09 | 69 | 87 | 136 | 5.93 | 19 | 55 | 4 | 3 | 77% |
| s11-riuso-h-i | esecutore-tappa | 2026-12-09 | 64 | 101 | 160 | 6.34 | 0 | 199 | 1 | 1 | 83% |
| s13-eventi-squadra | esecutore-tappa | 2026-12-09 | 75 | 67 | 106 | 4.98 | 3 | 81 | 0 | 0 | 93% |
| PG0b-1 egress e test AST | esecutore-tappa | 2026-12-10 | 126 | 74 | 115 | 9.07 | 47 | 158 | 0 | 10 | 75% |
| PG0b-2a gate, sso e terminale | esecutore-tappa | 2026-12-10 | 79 | 66 | 115 | 5.09 | 13 | 86 | 1 | 3 | 80% |
| PG0b-2b cuciture egress | esecutore-tappa | 2026-12-10 | 214 | 77 | 116 | 16.17 | 7 | 343 | 2 | 13 | 82% |
| PG0c-1 hash e PII | esecutore-tappa | 2026-12-10 | 64 | 67 | 97 | 4.25 | 4 | 54 | 1 | 2 | 78% |
| Tappa: togliere i ganci in usc | esecutore-tappa | 2026-12-10 | 36 | 51 | 68 | 1.77 | 0 | 66 | 0 | 0 | 94% |
| g1b-evento-riprogrammazione | esecutore-tappa | 2026-12-10 | 20 | 32 | 41 | 0.62 | 0 | 30 | 0 | 0 | 100% |
| CI più veloce e controllo unio | esecutore-tappa | 2026-12-11 | 37 | 67 | 103 | 2.39 | 1 | 52 | 12 | 2 | 86% |
| Esegue S19 progetto completo | esecutore-tappa | 2026-12-11 | 137 | 70 | 116 | 9.38 | 49 | 201 | 16 | 8 | 91% |
| Esegui tappa AS-T1 | esecutore-tappa | 2026-12-11 | 72 | 73 | 108 | 5.16 | 0 | 73 | 0 | 1 | 86% |
| Esegui tappa MZ0a | esecutore-tappa | 2026-12-11 | 189 | 70 | 116 | 12.91 | 48 | 229 | 6 | 12 | 85% |
| Esegui tappa MZ0b | esecutore-tappa | 2026-12-11 | 194 | 67 | 116 | 12.63 | 65 | 268 | 7 | 22 | 80% |
| Esegui tappa S16a recinto | esecutore-tappa | 2026-12-11 | 290 | 71 | 117 | 20.07 | 179 | 276 | 24 | 48 | 77% |
| Esegui tappa ambienti-stati | esecutore-tappa | 2026-12-11 | 42 | 53 | 74 | 2.19 | 0 | 64 | 2 | 0 | 95% |
| Esegui tappa segreti-ganci | esecutore-tappa | 2026-12-11 | 72 | 69 | 109 | 4.93 | 2 | 59 | 1 | 5 | 87% |
| Piani chat rapida e mappa | esecutore-tappa | 2026-12-11 | 26 | 118 | 154 | 2.92 | 83 | 103 | 26 | 0 | 65% |
| S10b cablaggio e API Weave | esecutore-tappa | 2026-12-11 | 72 | 65 | 114 | 4.6 | 0 | 129 | 4 | 5 | 94% |
| S20 ripresa senza rifare chiam | esecutore-tappa | 2026-12-11 | 97 | 70 | 116 | 6.63 | 103 | 114 | 21 | 1 | 91% |
| s10a-fusione-intento | esecutore-tappa | 2026-12-11 | 23 | 85 | 124 | 1.84 | 0 | 84 | 0 | 1 | 57% |
| s16b-riscritto | esecutore-tappa | 2026-12-11 | 421 | 79 | 116 | 32.38 | 261 | 547 | 23 | 48 | 86% |
| tappa-mz4d-ripresa | esecutore-tappa | 2026-12-11 | 182 | 77 | 117 | 13.82 | 34 | 278 | 0 | 7 | 90% |
| tappa/as0 | esecutore-tappa | 2026-12-11 | 146 | 72 | 116 | 10.34 | 48 | 235 | 0 | 7 | 76% |

## Dopo
Da scrivere: le 3 tappe chiuse dopo l'unione di PV3, con le mediane e il confronto con «Prima».
