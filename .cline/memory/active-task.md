# Active Task

- Obiettivo: T-011b — Addestramento reale nel Model Lab (LoRA/QLoRA su GPU locale).
- Stato: **completato, gate verde** (2026-09-27).
- Prodotto:
  - `ryzhuk_os/model_lab/contracts.py`: `TrainingRecipe.executor` (`fixture|local_gpu`,
    default `fixture`, MINOR 1.1) + `TrainingRecipe.from_dict`.
  - `ryzhuk_os/model_lab/local_executor.py` (nuovo): `LocalGpuExecutor` orchestra il
    processo figlio (avvio, lettura JSON di avanzamento via thread+queue, kill switch
    con terminazione ≤5s, verifica checkpoint, `on_progress` per lo stato live).
  - `ryzhuk_os/model_lab/train_lora.py` (nuovo): processo figlio reale — QLoRA 4 bit
    se `bitsandbytes` importabile, altrimenti LoRA bf16; checkpoint periodici con
    ripresa automatica; righe JSON (passo, loss, VRAM) su stdout e `progress.jsonl`.
  - `ryzhuk_os/model_lab/service.py`: `ModelLabService(control_service=..., local_executor=...,
    runs_dir=..., max_duration_seconds=...)`; `run()` instrada su `_run_fixture` (invariato)
    o `_run_local_gpu` (lease governato via `ControlService.ensure_lease`, budget 0,
    stato live in `self.experiments` durante l'esecuzione). Stack assente -> errore
    esplicito, mai fixture silenziosa.
  - `ryzhuk_os/real_training.py`: `cuda_available()`, `bitsandbytes_available()`.
  - `ryzhuk_os/server.py`: `COMPUTE_CONTROL` costruito prima di `MODEL_LAB` e iniettato;
    nuove rotte `POST /api/model-lab/recipe`, `POST /api/model-lab/dataset`,
    `POST /api/model-lab/run` (avvio in thread separato per `local_gpu`, conferma
    esplicita richiesta).
  - `ryzhuk_os/web/index.html`: pannello Model Lab con pulsante "avvia" per ricetta
    (conferma esplicita per `local_gpu`), barra di avanzamento passo/loss/VRAM con
    polling ogni 2s finché un esperimento è `running` (CRLF preservato, verificato).
  - `pyproject.toml`: nuovo extra `train = [bitsandbytes, accelerate]` (non runtime).
  - `.cline/memory/contract-registry.md`: 3 righe per le nuove rotte.
  - `data/datasets/ryzhuk_smoke.jsonl` (24 esempi, formato messaggi, fatti RYZHUK).
  - `scripts/run_t011b_smoke.py` (+`.ps1`): prova reale via `ModelLabService`.
- Test: nuovo `tests/model_lab/test_local_gpu_executor.py` (6 test, processo figlio
  simulato: avvio/avanzamento, kill switch ≤5s con checkpoint valido, ripresa,
  idempotenza, stack assente -> errore esplicito). `tests/model_lab/test_model_lab.py`
  invariato (4/4 verificati anche con pytest, dato che `unittest discover` non
  raccoglie funzioni pytest sciolte — comportamento preesistente, non toccato).
- Prova reale: `Qwen/Qwen2.5-0.5B-Instruct`, QLoRA 4 bit, 30 passi su
  `ryzhuk_smoke.jsonl` — loss 4.3708 -> 1.6373 (non monotona ma in discesa, come lo
  spike), picco VRAM 1.019 GB, adapter in
  `data/model_lab/runs/t011b-smoke-run/adapter`, checkpoint valido.
- Gate finale: `python -m scripts.quality_gate` → ruff ok, format ok, mypy ok
  (196 file), registry ok (36/36, 195/195 rotte), unittest **1707 test OK** in 112s,
  exit 0.
- Server: non era in esecuzione (porta 8801 libera) — nessun riavvio necessario.
- Blocchi/limiti: nessuno. `/api/model-lab/run` per `local_gpu` gira in un thread
  del processo server (non un vero job asincrono con coda); accettabile per un
  addestramento avviato manualmente dal proprietario, ma un'eventuale coda/serializzazione
  dei job resta un miglioramento futuro se si vorranno esperimenti concorrenti.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi residui; poi azzerare i campi temporanei prima del task successivo.
