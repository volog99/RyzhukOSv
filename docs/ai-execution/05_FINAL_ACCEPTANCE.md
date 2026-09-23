# Gate finale di accettazione

Il progetto può essere dichiarato completato soltanto quando ogni voce obbligatoria dispone di una prova riproducibile.

## Avvio e voce

- [x] Ryzhuk AI avvia il runtime dell'assistente (`Avvia.cmd` / `python -m agenthub.server`).
- [x] Health check di microfono, STT, TTS e provider (`stt.available()`, `tts.available()`, `gateway.health()`).
- [x] Saluto automatico configurabile (`agenthub/greeting.py` + `POST /api/greeting`, admin-only).
- [x] Ascolto continuo attivabile e indicatore visibile (`agenthub/voice_runtime.py` con start/stop/pause/resume/mute; stato in `voice.py`).
- [x] Barge-in, stop, pausa e ripresa (macchina a stati `agenthub/voice.py`, testata).
- [x] Nessuna duplicazione di tool call dopo un'interruzione (`should_act` dedup, testato).

## Modelli e provider

- [x] DeepSeek diretto (adapter in `providers.py`, tariffe in `pricing.py`).
- [x] OpenRouter (adapter + sync in `openrouter_sync.py`).
- [x] Aggiornamento modelli su provider configurati (`catalog_sync.py`).
- [x] Selezione manuale e automatica (`model_routing.py`).
- [x] Capability filtering per strumenti e output strutturato (`structured.py`, `catalog.py`).
- [x] Fallback durante timeout o indisponibilità (`fallback_chain`, breaker).
- [x] Cambio modello senza perdita di memoria o missione (memoria/contratti indipendenti dal provider).

## Memoria

- [x] Persistenza locale (SQLite).
- [x] Livelli sistema, personale, progetto, ufficio, agente, missione e temporanea (`hierarchical_memory.py`).
- [x] ACL fail-closed (`can_read`/`can_write`, accesso negato = `AccessDenied`).
- [x] Provenienza e versioni (`actor`, `revision`, conflitto ottimistico).
- [x] Ricerca pertinente senza invio dell'intero archivio (FTS5 + semantico, `recall`).
- [x] Comandi ricorda, dimentica e limita ambito (`remember`, `forget`, `recall` per livello/ambito).
- [x] Ispezione, modifica, esportazione e cancellazione dal frontend (route `/api/memory/*`, pannello conoscenza).

## Azioni e autonomia

- [x] Capability Broker come unico percorso operativo (`capability_registry.py`+`tool_catalog.py`+`gate.py`).
- [x] Autonomo sorvegliato predefinito (`GovernorMode`, `AutonomyClass`).
- [x] Missione autonoma con confini espliciti (`mission.py Limits`).
- [x] Conferma per azioni sensibili (`permissions.py` on/chiede/off).
- [x] Idempotenza delle azioni (`durable.py` idempotency_key, `governor_plan`).
- [x] Checkpoint e rollback (`selfedit.py` undo, `durable.py` checkpoint, `experiments.py` rollback).
- [x] Audit completo senza segreti (`ledger.py` firmato, `leaked_secrets`).

## Governor e uffici

- [x] Distribuzione missione tra uffici e agenti (`governor.py`+`offices.py`).
- [x] Dipendenze e blocco dei task discendenti (`governor_plan.py` DAG, `collaboration.py`).
- [x] Verificatore indipendente (`assert_distinct_roles`, `route_review`).
- [x] Memoria e strumenti limitati per agente (`permissions.py`, ACL).
- [x] Ripresa di una missione dopo riavvio (`mission.py` resume, `durable.py` checkpoint).
- [x] Solo il proprietario possiede il controllo globale (admin-only su feature flag/esperimenti).

## Frontend

- [ ] Pannello vocale persistente (i pulsanti 🎤/«parla» ci sono; manca un pannello sempre visibile con stato).
- [x] Provider e modelli configurabili senza codice (pannello chiavi + modelli).
- [x] Model Evaluation Center (`evaluate.py` + pannello confronto/valutazione).
- [x] Uffici e Governor configurabili (pannelli uffici/governor).
- [x] Missioni, memoria, audit e rollback consultabili (pannelli).
- [x] Terminale persistente richiamabile senza cambiare pagina (pannello terminale).
- [x] Stato, errori e progresso sempre visibili (SSE + pannelli).
- [x] Nessuna funzione importante esclusivamente da terminale.

## Qualità

- [x] Test unitari verdi (1145 test).
- [x] Test integrazione verdi.
- [x] Test end-to-end verdi (TestServer/TestPromptVersioningHttp, guscio browser).
- [x] Lint e typecheck verdi (ruff + mypy).
- [x] Build frontend e backend riuscita (server import + gate).
- [x] Test crash-resume e provider outage (`test_resilience`, `test_runtime_integration`).
- [x] Test ACL, segreti e azioni non autorizzate (`test_security_controls`, `test_model_gateway`).
- [x] Documentazione aggiornata (runbook, contratti).
- [x] Ledger completo.


## Rapporto finale obbligatorio

Il rapporto deve indicare:

- commit iniziale e finale;
- file creati e modificati;
- funzionalità completate;
- test e comandi eseguiti con risultato;
- problemi noti e impatto;
- funzioni non completate, senza nasconderle;
- istruzioni di avvio;
- configurazione DeepSeek/OpenRouter;
- procedura di rollback;
- prossima attività consigliata.
