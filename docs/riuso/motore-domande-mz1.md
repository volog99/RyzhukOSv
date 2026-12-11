# Riuso per MZ1 (domande, triage, regola dell'ora, esempi), 11/12/2026

**Nessun progetto fa la cosa intera** (ricerca web, non esaustiva): scadenza con consigliata di default esiste (shep, agent-deck, vocion); non ho trovato triage preferenza/tecnica/informazione con categorie che non scadono e risposta presa da profilo e quaderno.

| Cosa | Dove | Licenza | Come si riusa |
|---|---|---|---|
| `Domanda`, `TipoDomanda`, `CategoriaDomanda`, `scade` | `ryzhuk_os/contracts/motore.py:28-370` | nostro | già fatto: rifiuta scadenza sulle categorie riservate e consigliata fuori opzioni; non rifarlo |
| Cassetta del capo | `ryzhuk_os/owner_inbox.py:39` | nostro | estendere: SQLite, `scade_il`, `consigliata`; `INBOX_KINDS` non ha le domande, `now` è fisso (serve orologio iniettato) |
| Porte del plugin | `ryzhuk_os/motore/protocollo.py:15` (`PORTE`: `inbox`, `clock`, `ledger`, `gate`) | nostro | **manca `registra_esempio`** (spec 3.9): va aggiunta a `PORTE`, file fuori dall'elenco «Tocca» di MZ1 |
| Migrazioni | `ryzhuk_os/migrazioni.py:93` `migra` | nostro | una `Migrazione` per `esempi_motore` e inbox durevole |
| Redazione | `ryzhuk_os/guardrails.py:49` `redact` (credenziali e dati personali), `:128` `scrub` | nostro | input di `esempi.py`; `password=`/`api key=` stanno nella blocklist, quindi usare anche `scrub` per il test sentinella |
| Parole chiave per «già deciso» | `ryzhuk_os/memory.py:79` `keywords`; formato datato di `docs/idee/quaderno.md` | nostro | confronto per parole chiave; sotto soglia si chiede (mai risposta presa per somiglianza debole) |
| Brief della fase idea | `ryzhuk_os/intake.py:54` `intake_from_request` | nostro | base di `plugin/fase_idea.py` |
| Regola «mai decisa da sola», Wilson | `~/.claude/skills/carlo/previsioni.py:27-124` | strumento del capo | serve a MZ2; in MZ1 basta lasciare il punto di aggancio |
| Clarify: massimo 5 domande, scelta per impatto e incertezza, «Recommended» con perché, salta le già risposte e le tecniche | https://github.com/github/spec-kit `templates/commands/clarify.md` | MIT | copiare tassonomia e formato nel prompt di `fase_idea.py`; niente CLI |
| Scadenza e default | https://github.com/shep-ai/shep/pull/924 `packages/core/src/domain/shared/decision-deadline.ts` (e `question-scope.ts`) | MIT | riscrivere in Python (circa 160 righe TS); evento distinto «default applicato», la risposta del capo allo scadere vince |
| Timer sulle attese | https://github.com/asheshgoplani/agent-deck/pull/2914 `internal/session/wait_timer.go` | MIT | solo casi di test (`wait_timer_test.go`): spento se il capo è presente, ogni scelta automatica registrata |
| Default solo se sicuro, scadenze in tabella | https://github.com/vocion/vocion-core/pull/1238 `packages/core/src/libs/needsYou/deadlines.ts`, `migrations/0184_decision_deadline.sql` | MPL-2.0 | idea per schema e funzione di scadenza |
| Default applicato una volta sola anche dopo riavvio | https://github.com/Luke-Bradford/mission-control/pull/857 | nessuna licenza | idea: aggiornamento condizionato `WHERE stato='pending'`; aggiungere il test di doppio tick |
| Azioni irreversibili senza default | https://github.com/MokuTeam/herdr-agent-board/issues/487 | nessuna licenza | conferma il criterio 10; nulla da copiare |
| Interfaccia inbox (accetta, modifica, rispondi, ignora) | https://github.com/langchain-ai/agent-inbox `src/` | MIT | per MZ9, non per MZ1 |
| Server MCP «ask_human» | https://github.com/Masony817/ask-human-mcp | MIT | scartato: solo canale domanda/risposta, l'inbox c'è già |

## Consiglio
1. Estendere i moduli nostri (contratto, inbox, migrazioni, redazione); nessuna dipendenza, `sqlite3` basta.
2. Dall'esterno: formato domande da spec-kit e comportamento della scadenza da shep, con i test «una volta sola» e «il capo vince».
3. Triage a regole da scrivere noi (categoria riservata prima del tipo, incerto = informazione mancante); decidere nella spec figlia la porta `registra_esempio`.

Verificato: licenze da API GitHub, percorsi dei PR dall'elenco file; corpo di shep, agent-deck e vocion non letto.
