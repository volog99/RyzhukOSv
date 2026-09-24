# Model Self-Management — Handoff (Pacchetto 4)

## Scopo
Implementato il Pacchetto 4 (Model Self-Management, GPU remota, Experience Lake)
sul componente `agenthub/` esistente, senza creare il package duplicato
`ryzhuk_os/` né modificare ryzhukai.net.

## Gate
- **1249 test, OK (skipped=8)** — `python -m scripts.quality_gate`.
- `ruff check`, `ruff format`, `mypy` puliti.
- Commit: `a62778f`…`bf49116` (Task 1–12, un commit atomico per task).

## Matrice requisito → implementazione → test → UI

| Requisito | Implementazione | Test | UI/voce |
|---|---|---|---|
| Contratti versionati (artifact, slot, lease, transition, profile) | `contracts/model_management.py` | `tests/contracts/test_model_management.py` | — |
| Registry Stable/Candidate/Recovery, lineage, promozione atomica | `model_registry.py` | `tests/test_model_registry.py` | pagina `org/selfmgmt` |
| Control Plane via broker, promozione/rollback solo-proprietario | `model_control_plane.py` | `tests/test_model_control_plane.py` | rotte `/api/model/*` |
| Experience Lake (append-only, quarantena, revoca, retention) | `experience.py` | `tests/test_experience.py` | `state()` |
| Dataset Factory (dedup, split, manifest) | `dataset_factory.py` | `tests/test_dataset_factory.py` | `state()` (datasets) |
| Training (fixture LoRA/SFT/DPO, checkpoint/resume/cancel) | `training.py` | `tests/test_training.py` | `state()` (jobs) |
| Weight Lab (merge/GGUF/quant, checksum, NaN) | `weight_lab.py` | `tests/test_weight_lab.py` | — |
| Remote Executor (lease, allowlist, cost, stop≠terminate, checksum) | `remote_executor.py` | `tests/test_remote_executor.py` | — |
| Evaluation/CapabilityProfile (blocco regressione critica) | `model_evaluation.py` | `tests/test_model_evaluation.py` | — |
| Transition Awareness (ContinuityBrief + event) | `transition_awareness.py` | `tests/test_transition_awareness.py` | — |
| Promotion/rollback (token proprietario, canary) | `promotion.py` | `tests/test_promotion.py` | pagina + rotte |
| Facciata unica + rotte + pagina + voice intents | `model_management.py`, `server.py`, `web/index.html` | `tests/test_model_management.py` | pagina `org/selfmgmt`, `voice_intents()` |

## Limiti noti
- **ML reale non eseguito**: Transformers/PEFT/TRL/llama.cpp non sono nello stack;
  training/merge/GGUF/quantizzazione usano fixture deterministiche.
- **Cloud live non eseguito**: SSH/RunPod sono adapter fixture; nessun test live
  senza `RemoteComputeLease` e GPU autorizzata dal proprietario.
- ~~Persistenza~~ **risolta**: `ModelRegistry` e `ExperienceStore` sono persistenti
  su `ContractRepository` (SQLite) via `save_to`/`load_from`; round-trip testato in
  `tests/test_model_persistence.py`.

## Modifiche utente preservate
- File di pacchetto in `.cline/00-06`, regole `.clinerules/`, e `docs/` non sono
  stati committati dal Pacchetto 4 (solo i sorgenti `agenthub/` e `tests/`).
