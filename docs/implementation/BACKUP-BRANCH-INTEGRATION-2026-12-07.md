# Integrazione dei rami del backup — 7 dicembre 2026

Repository: volog99/RyzhukOSv. Base main: `550db4f794eba1a812faf196940cb02845faf279`.

## Obiettivo e conservazione

Integrare il lavoro utile prima di eliminare i 13 rami residui. I loro SHA originali sono genitori del commit finale pubblicato: la cronologia e il contenuto originale restano raggiungibili da main anche dopo la cancellazione dei nomi dei rami. Le modifiche incompatibili non sono applicate alla cieca.

I sei rami precedentemente eliminati erano già antenati di main e non avevano commit esclusivi.

## Decisioni per ramo

| Ramo | SHA originale | Decisione |
| --- | --- | --- |
| `cline/bgf17qm6` | `d386f3feb36d8d2ef1bf3777f3a5e66179f4bf77` | Rapporto storico sui limiti di integrazione dei segreti; note operative successive mantenute. |
| `cline/tmgckfvy` | `29d85ecb468a9f28ed8803b9492ec447810a0a2a` | Migrazione agenthub → ryzhuk_os, contratti, motore ordini e correzioni dei test. |
| `codex/token-quality-control-complementary-20261006` | `f67ac8ab6fec230c0ae53e63403f3295327308c3` | Policy di qualità e validazione JSON attuali mantenute; retry/cache e test complementari integrati senza ripristinare API obsolete. |
| `feat/autonomous-development-cycle` | `137443e2747fd7f6f65cd284e6e34fa6097432de` | Ciclo con revisione indipendente attuale mantenuto; corretto retry senza dipendenza dal lavoro fallito. Documento del ramo conservato come storico. |
| `feat/native-transactional-edit-20261108` | `fb24465006d088b7ed5d08759568b3e09fe9ab90` | Editor transazionale, controllo revisioni, lock, backup, rollback e collegamenti a operatore/missioni/selfedit. |
| `feat/skill-tool-model-routing` | `b43cee1a99252191b48ff9d4ccf677f3c8d6a1da` | Catalogo e resolver integrati; il percorso di esecuzione mantiene SkillToolPolicy come autorità unica. |
| `feat/unified-oss-engine-adapters-20261106` | `21d83f5d16a2c5484396ddb4b35b5d665bb827e7` | Contratti per backend opzionali e test; nessun SDK esterno installato o eseguito. |
| `feature/agent-operating-core-contracts` | `2595c7a51a84bda78ea21990a92af722428e075e` | Contratti control-plane e osservabilità spostati nel namespace canonico. |
| `feature/capability-secret-broker` | `88846d30c50fd93eeadfebad9d06e8232d363550` | CapabilityManager e SecretBroker locale; conservato separatamente StoreSecretBroker per il percorso Store. |
| `integration/claude-session-metadata-20261106` | `7d6aecf68ddbcfcd1913951bb49391761083fbc0` | Lettore incrementale dei metadati sessione, senza restituzione di prompt o contenuti delle risposte. |
| `research/reuse-catalog-20261106` | `11484b92a83250b13b581f397dd5eac01430782c` | Validazione input terminale prima dell’allowlist esistente, catalogo di ricerca e test. |
| `research/upstream-components-20261106` | `e8bf5f79afe5a12ebc14cf2180df42b250c4347e` | Audit storico di componenti upstream; non costituisce una verifica aggiornata di disponibilità o licenze. |
| `task/lead-dispatch-20261106` | `c9bd70034ef0092707707a6193e086c5ece2c10d` | Unificata assegnazione Lead con controlli missione/agente/budget e dipendenze; rimossi metodi duplicati. |

## Correzioni necessarie durante l’integrazione

- Importazioni residue agenthub corrette senza creare un secondo namespace di contratti.
- Aggiunta deserializzazione ai sei contratti control-plane per consentire il round-trip del codec.
- Gestione SQLite con row_factory predefinita e indicizzazione dello stato degli ordini corretta.
- Il Director assegna inizialmente solo gli ordini privi di dipendenze, come richiesto dal comportamento già coperto dai test; le dipendenze restano bloccanti.
- I test con esecutori simulati usano configurazione di provider fittizia, senza chiamate API o acquisti.
- Il trigger UI non viene attivato dalla sottostringa di “build”.
- Il SecretBroker locale rifiuta handle revocati, consumati o contraffatti e verifica il grant originale prima di emetterli.
- Creazione di nuove sottocartelle ripristinata nel percorso di modifica nativo, dopo autorizzazione.
- Test legacy di scrittura aggiornato per concedere esplicitamente il permesso codice e dichiarare la creazione di un file nuovo. I test negativi verificano che senza permesso o revisione la scrittura venga rifiutata.
- Il gate F1 esegue con pytest i test basati su funzioni: unittest non li raccoglieva.
- Registro contratti/API riallineato al codice, senza presentarlo come prova di operatività end-to-end.

## Verifiche e limiti

Ambiente: Python 3.12. Esecutori simulati; nessuna prova con chiavi reali.

| Controllo | Esito |
| --- | --- |
| main originale `550db4f` | La raccolta della suite si interrompeva con 23 errori di importazione. |
| Baseline di confronto `28f489a` (main + sola migrazione cline/tmgckfvy necessaria a raccogliere i test) | 2.827 passati, 31 falliti, 16 saltati, 1 errore di preparazione; 220 subtest passati. |
| Integrazione offline finale | 2.913 passati, 15 falliti, 16 saltati, 1 errore di preparazione; 244 subtest passati. |
| Differenza degli identificativi dei fallimenti | Nessun nuovo fallimento; 16 precedenti fallimenti risolti. |
| Test mirati dell’integrazione | 253 passati; 36 subtest passati. |
| Gate nativo F1 | Tutti i 5 gruppi passati, inclusi percorsi operatore/missione, collisioni selfedit e compatibilità UI SHA. |
| Gate core nativo | Passato, dipendenze esterne nuove assenti. |
| Registro contratti/API | 63/63 contratti e 303/303 rotte inventariate. |
| Compilazione e git diff --check | Passati. |
| Lint dei 64 file Python modificati, target 3.12 | Passato, inclusa formattazione. |
| Lint globale, target 3.12 | Da 95 a 62 segnalazioni; nessun nuovo tipo di segnalazione per file. |
| Mypy globale | 41 errori in 18 file sia nella baseline sia nell’integrazione; nessun nuovo messaggio di errore. |

Le prime esecuzioni generali sono state interrotte: la revisione automatica ha rilevato tentativi di chiamata a provider esterni. Il confronto finale usa un audit hook Python non rimovibile che rifiuta DNS/connessioni esterne e permette soltanto loopback/IPC locale; il blocco è stato verificato prima della suite. La suite del browser non è stata eseguita.

Il fallimento `test_safe_http::test_rejects_private_literal_address`, presente in entrambi i confronti finali, dipende dal guard DNS offline. Gli altri problemi residui riguardano simulazione, scoring, recupero, checkpoint, executor, eventi, allegati e indicizzazione. Restano anche una fixture mancante in `test_context_broker` e i limiti di compatibilità Python del backup.

### Fallimenti residui del confronto offline

- `tests.test_context_broker::test_repository_index_source`
- `tests.test_evaluation_score::test_score_rewards_quality_and_reliability`
- `tests.test_local_simulation_runtime::test_local_runtime_consumes_derived_dataset_and_records_events`
- `tests.test_local_simulation_world::test_bounded_world_records_observation_and_action_events`
- `tests.test_local_simulation_world::test_event_sequence_is_deterministic`
- `tests.test_local_simulation_world::test_policy_rejects_unapproved_actions`
- `tests.test_long_running_runtime::test_resume_uses_compact_checkpoint_not_transcript`
- `tests.test_provider_executor::test_authorized_terminal_loop_is_bounded_and_feeds_results`
- `tests.test_recovery_controller::test_recovery_controller_escalates_after_one_insufficient_reuse`
- `tests.test_recovery_controller::test_recovery_controller_reuses_before_escalation`
- `tests.test_ryzhuk_os.TestA2a::test_send_message_posts_json_rpc`
- `tests.test_ryzhuk_os.TestEvents::test_dispatch_posts_to_matching_hooks_only`
- `tests.test_ryzhuk_os.TestEventsHttp::test_emit_runs_the_bus`
- `tests.test_ryzhuk_os.TestMapFixesPage::test_room_messages_carry_the_attachments`
- `tests.test_safe_http::test_rejects_private_literal_address`
- `tests.test_workspace_index::test_workspace_index_scopes_and_ranks`


L’integrazione non dichiara che tutti gli adapter siano collegati alla UI o pronti per produzione. In particolare i broker di segreti e i backend OSS opzionali conservano i limiti documentati nei rispettivi rapporti; non è stata eseguita una prova con provider reali, browser Playwright o installazioni Windows.

I controlli completi restano fallibili per problemi del backup già esistenti: non vengono disabilitati o aggirati per rendere verde la CI. Python 3.10/3.11 non è stato eseguito; nel backup esistono f-string multilinea che richiedono Python 3.12 nonostante requires-python >=3.10. La verifica lint delle modifiche usa esplicitamente il target 3.12.
