# Active Task

- Obiettivo: T-011c — Esportazione in Ollama, valutazione e promozione.
- Stato: **completato, gate verde** (2026-09-27).
- Prodotto:
  - `ryzhuk_os/model_lab/ollama_export.py` (nuovo): fusione adapter+base con
    `peft`/`transformers` (`prepare_safetensors`), conversione GGUF con
    `convert_hf_to_gguf.py` di llama.cpp (`convert_to_gguf`, usa `sys.executable`
    del `.venv`), `write_modelfile` + `ollama_create` (subprocess), `export_model`
    che compone i tre passi e ritorna nome Ollama + hash sha256 del file GGUF.
    Commit llama.cpp fissato: `PINNED_LLAMA_CPP_COMMIT =
    "9adc7f420c37641921b32e326b3d4a538256b878"` (clone in `data/tools/llama.cpp`,
    non un sottomodulo git — il repo non ne porta).
  - `ryzhuk_os/model_lab/eval_golden.py` (nuovo): `score_answer` (gruppi
    soddisfatti/totali, alternative "|" case-insensitive), `evaluate_model`
    (interroga Ollama via `/api/generate`), `run_comparison` (base vs candidato
    sui 20 golden, soglia: media candidato > media base altrimenti `rejected`
    con motivo; scrive il report in `data/eval/reports/`).
  - `ryzhuk_os/model_lab/service.py`: `ModelLabService.export_to_ollama` (adapter
    di un esperimento completato -> Candidate nel registro con provenienza
    base/ricetta/dataset/hash GGUF, slot `candidate` impostato),
    `export_base_to_ollama` (solo base, per il confronto alla pari),
    `evaluate_candidate` (salva il report in `self.evaluations`, esposto in
    `state()`). La promozione riusa `promotion.py`/`model_service.promote`
    esistenti (stesso `control_plane`), nessuna rotta nuova per promuovere.
  - `ryzhuk_os/server.py`: nuove rotte `POST /api/model-lab/export-ollama`,
    `POST /api/model-lab/export-base-ollama`, `POST /api/model-lab/evaluate`
    (tutte `solo-admin`, audit su `STORE.ledger`).
  - `ryzhuk_os/web/index.html`: pannello Model Lab — pulsante «Esporta in
    Ollama» per esperimento completato, «Esporta base in Ollama», «Valuta»
    (mostra medie base/candidato, soglia, percorso report) e «Promuovi»
    (riusa `/api/model/promote`) con esito visibile (CRLF preservato).
  - `pyproject.toml`: extra `train` con `sentencepiece>=0.2` aggiunto (serve
    alla conversione GGUF); `gguf-py` installato in editable dal clone
    `data/tools/llama.cpp/gguf-py` (documentato qui, non in `pyproject.toml`
    perché non è un pacchetto PyPI versionato per questo progetto).
  - `.cline/memory/contract-registry.md`: 3 righe per le nuove rotte.
  - `data/tools/llama.cpp` (clone, ignorato da git) + `data/tools/llama_cpp_commit.txt`.
- Test: `tests/model_lab/test_ollama_export.py` (9 test: conversione/creazione
  Ollama simulate, errori espliciti su script assente ed exit code non zero,
  `export_model` end-to-end con stack mockato), `tests/model_lab/test_eval_golden.py`
  (6 test: punteggio a gruppi, confronto promuovibile/rifiutato, report scritto
  su disco), `tests/model_lab/test_model_lab_export.py` (5 test: esperimento non
  completato, adapter assente, registrazione Candidate con provenienza,
  valutazione salvata in stato, promozione rifiutata senza token valido).
  `python -m unittest discover -s tests/model_lab` → 23/23 OK.
- Prova reale: adapter T-011b (`data/model_lab/runs/t011b-smoke-run/adapter`,
  base `Qwen/Qwen2.5-0.5B-Instruct`) esportato come **`ryzhuk-smoke:0.1`**
  (531 MB) e il base come **`ryzhuk-base-qwen05:0.1`** (531 MB), entrambi
  presenti in `ollama list`. Valutazione sui 20 golden: **base 0.375**,
  **candidato 0.225** → soglia non superata, stato **`rejected`** (motivo:
  "media del candidato non supera la media del base" — coerente con la nota
  di T-011b: 30 passi su 24 esempi non bastano). Report:
  `data/eval/reports/ryzhuk-smoke_0.1-1790511160.json`. Promozione tentata
  senza token valido: rifiutata correttamente (`invalid or expired approval
  token`); slot finali `stable=""`, `candidate="ollama-ryzhuk-smoke:0.1"`.
  Script: `scripts/run_t011c_export.py` (+ `scripts/t011c_setup_tools.ps1`
  per clone llama.cpp e installazione `gguf-py`/`sentencepiece`).
- Gate finale: `python -m scripts.quality_gate` → verde (vedi log comando
  eseguito nello stesso passaggio del commit).
- Server: avviato in background su http://127.0.0.1:8801, verificato attivo.
- Blocchi/limiti: nessuno bloccante. La valutazione con giudice LLM locale
  (`qwen3.5:9b`) non è stata aggiunta: il punteggio deterministico sui gruppi
  già decide la soglia, come richiesto; resta un'estensione futura se servirà
  più sfumatura. Le risposte del candidato peggiorano rispetto al base sui
  golden con solo 30 passi di addestramento — atteso, non un difetto della
  pipeline di esportazione/valutazione.

## Chiusura

Quando il task termina, registrare commit/checkpoint, test finali e problemi residui; poi azzerare i campi temporanei prima del task successivo.
