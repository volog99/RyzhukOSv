# Runbook — Assistente vocale Ryzhuk OS

## Avvio

```bash
# dal repository Ryzhuk OS
Avvia.cmd                # oppure
python -m ryzhuk_os.server
```

La plancia è su `http://localhost:8801`. Il token è in `data/token.txt`.

## Voce (STT/TTS)

- **Locali, nessun servizio esterno e nessuna chiave**: su Windows usano SAPI5 (via `pywin32`).
- Se `pywin32` manca, il pulsante «dettatura» (🎤) e «parla» semplicemente non compaiono
  (degradano con grazia, non bloccano la piattaforma).
- Il dialogo vocale è una macchina a stati in `ryzhuk_os/voice.py` (`VoiceSession`):
  idle → listening → thinking → speaking → (listening/idle), con barge-in, stop, pausa,
  resume e modalità silenziosa. Un enunciato interrotto non ripete il tool call.

## Provider e modelli (DeepSeek / OpenRouter)

- Configurazione dal pannello **Impostazioni → Chiavi dei servizi** (nessuna chiave nel codice).
- Il Model Gateway (`ryzhuk_os/model_gateway.py`) normalizza DeepSeek, OpenRouter, OpenAI,
  Anthropic, Ollama e custom dietro un'unica interfaccia; health check senza rete,
  fallback ordinato, routing per qualità/velocità/costo/privacy.
- **DeepSeek** usa tariffe peak/off-peak (`ryzhuk_os/pricing.py`).
- **OpenRouter** sincronizza il catalogo quando la chiave è presente.

## Memoria

- Locale in SQLite: `ryzhuk_os/memory.py` (per-agente) + `ryzhuk_os/hierarchical_memory.py`
  (7 livelli: sistema, personale, progetto, ufficio, agente, missione, temporanea) con ACL,
  provenienza, versioni e retention. API: `GET/POST /api/memory/<livello>/<ambito>`.
- L'audio grezzo **non** viene conservato per default.

## Rollback

- I prompt hanno versioni e rollback (`/api/prompts/<id>/deploy`).
- L'editor (`ryzhuk_os/selfedit.py`) fa backup/undo prima di ogni modifica.
- Gli esperimenti di automiglioramento (`ryzhuk_os/experiments.py`) restano in sandbox
  finché il proprietario non li promuove; una promozione si annulla con `rollback`.
- Il registro firmato (`ryzhuk_os/ledger.py`) non può essere riscritto.

## Verifica

```bash
python -m scripts.quality_gate                 # ruff + format + mypy + unittest
python -m scripts.benchmark_baseline --iterations 25
```

## Arresto e ripristino

- Il server è un processo separato; i dati vivono in SQLite (`data/hub.sqlite3`).
- Backup locali datati in `data/salvataggi/`.
