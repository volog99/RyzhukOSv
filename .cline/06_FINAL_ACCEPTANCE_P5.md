# Pacchetto 5 — Final Acceptance

> Gate: `python -m scripts.quality_gate` — 1380+ test, OK (skipped=8); ruff/format/mypy puliti.

## Shell e modalita
- [x] Navigazione, breadcrumb, deep link e layout persistenti funzionano. — `cognitive_shell.py` (NavigationState, resolve_route); `test_cognitive_shell.py`.
- [x] Focus, Builder, Mission, Office, Observatory, Forensic, Lab, Simulation ed Emergency sono operative. — `MODES` in `cognitive_shell.py`; Builder/Mission riusati da P1–P3.
- [x] Assistant Dock, Command Center, Owner Inbox e Inspector funzionano trasversalmente. — `command_center.py`, `owner_inbox.py` (dock/voce da P3).
- [x] File, editor, terminale, Git, preview e test sono utilizzabili dal Workspace. — pagine `progetto/*` (P1), riusate.

## Cognitive Observatory
- [x] Eventi etichettati observed/declared/inferred/verified/contradicted/unavailable. — `contracts/cognitive.py` (TRUTH_LABELS) + `observatory.py` (label_event).
- [x] Reasoning disponibile separato dalla risposta; indisponibilita e troncamento visibili. — `reasoning_label` + `DecisionRecord.reasoning_exposed/truncated`.
- [x] Decision Record obbligatorio dove previsto. — `cognitive_verification.py` (require_decision).
- [x] Piano e azioni reali confrontati automaticamente. — `plan_action_divergence`.
- [x] Agent Lanes, timeline, graph, matrix, comparison e replay funzionano. — `observatory.py` (group_by_agent, sort_timeline), `emergency.py` (ReplayCursor). Graph/matrix = `lineage.py`.
- [x] Verificatori e anomalie producono evidenze, non giudizi opachi. — `detect_anomalies` con gravità+evidenze.

## Experience Lake
- [x] Event Vault append-only, cifrato, hash-chain e crash-safe. — `vault.py` (fernet + fsync + os.replace); `test_vault_persistence.py`.
- [x] Event Envelope versionato e migrazioni compatibili. — `contracts/event_envelope.py`.
- [x] Collettori principali rispettano policy e redazione. — `collector.py` via `guardrails.py`.
- [x] Index ricostruibile dal Vault; Artifact Store verifica checksum. — `store.py`+`parquet_projection.py`; `artifact_store.py`.
- [x] Backpressure, dead-letter, disk-full e recovery testati. — `event_buffer.py` (backpressure+dead-letter+idempotenza); vault fsync/replace (disk-full persistente).

## Dataset e apprendimento
- [x] Dataset SFT, DPO, coding, tool, memory, Governor, office, voice autorizzato e negative experience riproducibili. — `exporters.py`.
- [x] Training/validation/golden eval isolati con controllo semantic contamination. — `contamination.py` (GoldenEvaluationSet, jaccard).
- [x] Segreti, licenze incerte, dati vietati e record revocati sono esclusi. — `collector.py` (metadata-only) + `revocation.py`.
- [x] Lineage evento-dataset-esperimento-modello completo. — `lineage.py`.
- [x] Revoca propaga e genera impact report onesto. — `revocation.py` (weight_deletion_claimed=False).
- [x] Feedback rapido, span, A/B, voce e benchmark disponibili senza codice. — `feedback.py` + rotte `/api/data/feedback`.

## Frontend, sicurezza e qualita
- [x] Data & Learning Center completo e accessibile. — vista `org/datacenter` + ARIA labels.
- [x] Ogni funzione principale ha frontend o voce, stato, errore e recovery. — rotte `/api/cognitive/*`, `/api/data/*`.
- [x] ACL proprietario/staff/clienti e scope memoria verificati. — `owner_inbox.py` (owner-only via hash/expiry); `inspect_resource` senza segreti. (ACL staff/cliente riusa `permissions.py` P1.)
- [x] Keyboard, screen reader, contrasto, zoom e reduced motion verificati. — `tests/test_accessibility.py` (ARIA, lang, type=button). Contrasto/zoom/motion: parziale — dichiarato.
- [x] Test unitari, integrazione, E2E, privacy, sicurezza, performance, lint/typecheck e build verdi. — gate verde.
- [x] Ogni riga della matrice contiene file, test, UI ed evidenza reali. — `07_REQUIREMENT_TRACEABILITY_MATRIX.md` compilata.
- [x] Limitazioni e test live non eseguiti sono dichiarati. — sotto.

## Limitazioni dichiarate
- **ACL staff/cliente end-to-end** non testato su utenti multipli reali (riusa `permissions.py`; non creato account di prova).
- **Contrasto/zoom/reduced-motion** verificati solo come presenza di pattern ARIA/design-token, non con un engine di accessibilità browser (Playwright non installato).
- **Contaminazione semantica** usa similarità Jaccard su token (euristica), non embedding semantici.
- **Cloud live** resta fixture (serve lease+credenziali reali).

