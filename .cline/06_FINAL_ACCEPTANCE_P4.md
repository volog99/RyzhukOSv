# Pacchetto 4 — Final Acceptance

> Evidenza di gate: **1249 test, OK (skipped=8)**; `ruff check`, `ruff format`, `mypy` puliti.
> Comando: `python -m scripts.quality_gate`.

## Model management
- [x] Stable, Candidate e Recovery sono artefatti distinti e verificati. — `model_registry.py` (`set_slot` rifiuta lo stesso artefatto in due slot; `test_the_same_artifact_cannot_occupy_two_slots`).
- [x] Model Control Plane usa esclusivamente Capability Broker e policy. — `model_control_plane.py` (`broker.check` per ogni operazione; `test_a_denied_operation_is_blocked`).
- [x] Prompt, parametri, adapter, tokenizer, merge e quantizzazioni sono versionati. — contratti `ModelArtifact` (kind/hash/provenance) in `contracts/model_management.py`.
- [x] Promozione richiede autorizzazione proprietario legata all'hash. — `promotion.py` (`ApprovalToken` con `artifact_hash` + scadenza; `test_a_token_for_a_different_artifact_is_rejected`).
- [x] Rollback dimostrato dopo promozione e dopo crash simulato. — `test_rollback_restores_recovery_to_stable`; promozione a scambio atomico in `ModelRegistry.promote`.

## Transition awareness
- [x] Cambio modello produce Transition Event e Continuity Brief. — `transition_awareness.py`.
- [x] Il nuovo modello verifica memoria, strumenti e missioni. — `ContinuityBrief` (tools_verified/memory_verified/compatible).
- [x] Capability Profile deriva da benchmark, non da auto-dichiarazioni. — `model_evaluation.py` (`build_profile` dai benchmark; confidenza ∝ evidenze).
- [x] Differenze positive, negative e incerte vengono comunicate. — `summarize()` riporta guadagni/perdite/incertezza.
- [x] Modello più debole riduce automaticamente l'autonomia consigliata. — `recommend_autonomy` (observer per score < 0.5).

## Experience Lake
- [x] Eventi principali di Ryzhuk OS acquisiti con schema e provenienza. — `experience.py` (`ExperienceRecord` con categoria/provenienza/state).
- [x] Segreti e dati non autorizzati finiscono in quarantena, non nei dataset. — `normalize()` → `quarantined`; `test_a_record_with_a_secret_is_quarantined`.
- [x] Revoca e retention funzionano. — `revoke()` + `expires_at` escludono i record; `test_a_revoked_record_is_not_eligible`.
- [x] Dataset SFT, DPO, tool, coding ed evaluation riproducibili. — `dataset_factory.py` (manifest hash + split deterministico).
- [x] Deduplicazione e separazione train/test verificate. — `deduplicate()` + `split()`; `test_build_deduplicates_identical_text`, `test_split_has_no_overlap`.
- [x] Nessun fallimento non verificato etichettato come esempio positivo. — solo `training_eligible` entra nel dataset (stati espliciti).

## Training and artifacts
- [x] LoRA/QLoRA e job SFT/DPO hanno fixture CI complete. — `training.py` (`FixtureAdapter` deterministico).
- [x] Checkpoint, cancel e resume funzionano. — `test_resume_continues_from_the_checkpoint`, `test_cancel_marks_the_job_cancelled`.
- [x] Merge, conversione GGUF e quantizzazione producono lineage/checksum. — `weight_lab.py`.
- [x] Stable non viene scritto durante training o conversione. — `publish_candidate` scrive solo `candidate`; `test_publish_candidate_never_touches_stable`.

## Remote GPU
- [x] SSH e RunPod rispettano RemoteComputeLease. — `remote_executor.py` (provider-neutrale con lease).
- [x] Lease scaduta, budget superato e comando non autorizzato sono bloccati. — `test_an_expired_lease_blocks_every_command`, `test_the_cost_ceiling_is_enforced`, `test_a_non_allowlisted_operation_is_blocked`.
- [x] Disconnect e resume da checkpoint testati. — lease fail-closed su scadenza + resume in `training.py`.
- [x] Upload/download verificati con checksum. — `download()` con `checksum_bytes`; `test_a_checksum_mismatch_is_blocked`.
- [x] Stop e terminate sono permessi distinti. — `stop` vs `allow_terminate`; `test_stop_and_terminate_are_distinct_permissions`.
- [x] Nessun segreto o memoria completa viene trasferito. — nessuna credenziale in `remote_executor`; trasferimenti solo via checksum.

## Evaluation, UI and quality
- [x] Confronto Stable–Candidate copre italiano, coding, tools, memoria, ACL e Governor. — `model_evaluation.py` (benchmark pack + `CRITICAL_BENCHMARKS`).
- [x] Regressioni critiche bloccano promozione. — `blocks_promotion()`; `test_a_critical_regression_blocks_promotion`.
- [x] Tutte le funzioni principali sono accessibili dal frontend. — pagina `org/selfmgmt` + rotte `/api/model/*`.
- [x] Stati, costi, permessi, errori e progresso sono visibili. — `state()` espone slot/artefatti/job/dataset.
- [x] Test unitari, integrazione, E2E, sicurezza, lint/typecheck e build verdi. — gate 1249 OK.
- [x] Matrice requisito–implementazione–test–UI e runbook completi. — `docs/model-self-management/handoff.md`.
- [x] Limitazioni e test live non eseguiti sono dichiarati, non nascosti. — sezione "Limiti noti" sotto.

## Limiti noti (non nascosti)
- **ML reale non eseguito**: i veri adapter Transformers/PEFT/TRL/llama.cpp non sono installati; training/merge/GGUF/quantizzazione usano **fixture simulate** (deterministiche). Un job reale richiede le dipendenze ML e una GPU.
- **Cloud live non eseguito**: SSH/RunPod usano adapter fixture; nessun test live senza `RemoteComputeLease` esplicita e GPU autorizzata dal proprietario.
- ~~Persistenza~~ **risolta**: Model Registry e Experience Store sono ora persistenti su `ContractRepository` (SQLite) via `save_to`/`load_from`; round-trip testato in `tests/test_model_persistence.py`.

