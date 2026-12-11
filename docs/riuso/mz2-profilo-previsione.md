# Riuso MZ2: profilo preferenze e previsione (11/12/2026)
**Nessun prodotto trovato fa la cosa intera** (preferenze datate + previsione della risposta + decisione solo sopra Wilson; ricerca non esaustiva). Il cuore è già in casa (`previsioni.py`).

| Pezzo | Fonte (URL, percorso) | Licenza | Uso | Cosa fa risparmiare | Adattamento | Rischi |
|---|---|---|---|---|---|---|
| Soglia, Wilson, Brier | `~/.claude/skills/carlo/previsioni.py` `wilson_lower`, `resolved`, `bucket`, `cmd_stats`, `cmd_can_decide` | strumento del capo | copia | tutta la regola F5 | funzioni pure, soglie da `motore.previsione_*`, SQLite al posto di JSONL, via CLI e percorso fisso | non calcola `p` (la riceve) |
| `match` dello stesso file | idem `:49` | idem | non copiare | niente | confronto esatto sull'opzione scelta | basta la prima parola uguale: «Una alla volta» = «Una sola», colpo falso |
| Contratti `Preferenza`, `DecisioneAutomatica`, soglie | `ryzhuk_os/contracts/motore.py:365,390`; `schemas/motore/soglie.default.json` | proprio | riuso | già fatti, le 3 soglie comprese | date ISO (il confronto è tra stringhe) | `Preferenza` non ha `id`: `sostituita_da` non ha bersaglio chiaro |
| `FonteDecisioni.cerca` e lettore del quaderno | spec MZ1 §3, §4 (branch `origin/spec-mz1-bozza`, non unita) | proprio | riuso | secondo parser, aggancio al triage | il profilo implementa la stessa interfaccia | la spec può cambiare |
| Chiusura del fatto vecchio | https://github.com/getzep/graphiti `graphiti_core/utils/maintenance/edge_operations.py` `resolve_edge_contradictions` (73499b8) | Apache-2.0 | (b) | casi limite delle date | `valido_fino` = `valido_da` del nuovo, chiude solo il più vecchio, in una transazione; ricerca «valido alla data» in SQL | un fatto retrodatato non deve chiudere uno più recente |
| Replay prima di allargare l'autonomia | https://github.com/thaneeshshanand/agent-approval-gateway (README, 3b2e63e) | nessuna | (b) | idea di prova | mai automatiche le irreversibili; rigiocare la soglia sullo storico | conta solo approvazioni, senza calibrazione |
| Stima di `p` dallo storico | nessun pezzo da copiare: scriverlo (frequenza per `chiave` con lisciatura (k+1)/(n+2)) | proprio | nuovo | zero token | `p` limitata a 0,5-0,99; senza storico si chiede | con la lisciatura servono almeno 4 scelte uguali di fila per 0,8 |
| Preferenze apprese dalle correzioni | https://github.com/gao-g/prelude `src/` (85c3061) | MIT | rinvio | niente in MZ2 | semmai dal `nuova_scelta`, con modello | token; fermo dal 2024 |
| mem0, LangMem | https://github.com/mem0ai/mem0 (50d6f44), https://github.com/langchain-ai/langmem | Apache-2.0, MIT | scartati | niente | - | dipendenze e modello; mem0 accumula senza chiudere i fatti |

## Mancano rispetto a «Tocca» del piano
- **Porte** (`motore/protocollo.py:16`, `motore/controllo.py`): `plugin/profilo.py` può importare solo contratti e protocollo; servono porte per leggere preferenze, registrare previsione ed esito. `controllo.py` solo se importa un modulo nuovo.
- **`motore/domande.py`** (MZ1): riempire l'aggancio del punto 7 e registrare l'esito dentro `rispondi` (anche conferma e cambio).
- **`migrazioni.py`**: tabelle `preferenze` e `previsioni` (numero dopo quella di MZ1).
- **`contracts/motore.py`**, schema, `tests/contracts/`, `contract-registry.md`: contratto `Previsione` nuovo e identità di `Preferenza`.
- **`hierarchical_memory.py` non va bene come archivio:** `expires_at` vale solo per `temporary` e `purge_expired` cancella (`:255`, `:546`); i fatti chiusi si perderebbero. Tabella propria, la memoria al più in lettura.

## Punti da decidere nella spec figlia
- Chi propone opzione e `p`: storico (consigliato) o modello (confidenza dichiarata, da registrare con `fonte` distinta).
- Previsione in ombra su ogni domanda di preferenza, prima di chiederla: altrimenti le 10 risolte non arrivano mai.
- Una decisione «da confermare» senza risposta non è un colpo. Lo script usa tutto lo storico: per «se il tasso cala torna a chiedere» serve una finestra (es. ultime 30).
- Soglia reale: 10/10 passa (0,72), 9/10 no (0,60), 18/20 no (0,699), 19/20 sì.
- Importazione del quaderno: voci in prosa, con più scelte per riga e date GG/MM/AAAA; senza `chiave` certa non devono alimentare le previsioni.

## Consiglio
Copiare le funzioni pure di `previsioni.py` ma sostituire `match`; tabella SQLite propria con la chiusura dei fatti alla Graphiti, riscritta.
`p` dallo storico, in ombra e con finestra: zero token e zero dipendenze.
Prima del piano aggiungere a «Tocca» porte, `domande.py`, migrazione e contratto, e approvare MZ1.

## Correzione della spec figlia (11/12/2026)
Con la lisciatura (k+1)/(n+2) bastano **3** scelte uguali di fila per p = 0,8 (4/5), non 4. La stima per `chiave` da sola si alimenta poco (una chiave decisa diventa un fatto e la domanda non torna): la spec aggiunge un secondo stimatore, «quanto spesso accetti la consigliata» (sez. 3.3 della spec MZ2).

## Seconda correzione (critica indipendente, 11/12/2026)
La spec tiene `p` ≤ 0,99 senza minimo (la lisciatura dà già 0,5 a storico vuoto) e **nessuna porta nuova**: il nucleo legge e scrive, il plugin riceve tutto con `ingresso` (sez. 3.4 della spec). Lo storico per stimare `p` sono le risolte di ogni `p`, non la finestra della fascia alta (altrimenti stallo all'avvio).
